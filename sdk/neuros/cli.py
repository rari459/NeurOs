"""NeurOs CLI — neuros new | validate | run | register | status."""

from __future__ import annotations

import importlib
import json
import os
import shutil
import sys
import textwrap
import uuid
from pathlib import Path
from typing import Any

import yaml

from .contracts import CONTRACT_VERSION, diff_manifests, validate_manifest
from .store import StateStore, stable_digest


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

def _out(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, default=str))
    else:
        _pretty(data)


def _pretty(data: Any, indent: int = 0) -> None:
    pad = "  " * indent
    if isinstance(data, dict):
        for k, v in data.items():
            if isinstance(v, (dict, list)):
                print(f"{pad}{k}:")
                _pretty(v, indent + 1)
            else:
                print(f"{pad}{k}: {v}")
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, (dict, list)):
                _pretty(item, indent)
            else:
                print(f"{pad}- {item}")
    else:
        print(f"{pad}{data}")


def _ok(msg: str) -> None:
    print(f"[ok] {msg}", file=sys.stdout)


def _err(msg: str) -> None:
    print(f"[error] {msg}", file=sys.stderr)


# ---------------------------------------------------------------------------
# neuros new <name>
# ---------------------------------------------------------------------------

def cmd_new(name: str, as_json: bool) -> int:
    """Scaffold a new standalone NeurOs project from the starter template."""
    target = Path(name)
    if target.exists():
        msg = f"Directory '{name}' already exists."
        _out({"ok": False, "error": msg}, as_json)
        _err(msg)
        return 1

    templates_dir = Path(__file__).resolve().parent.parent.parent / "templates" / "starter"
    if not templates_dir.is_dir():
        msg = f"Starter template not found at {templates_dir}"
        _out({"ok": False, "error": msg}, as_json)
        _err(msg)
        return 1

    shutil.copytree(str(templates_dir), str(target))

    # Patch name into neuros.yaml
    manifest_path = target / "neuros.yaml"
    if manifest_path.exists():
        raw = yaml.safe_load(manifest_path.read_text())
        raw["name"] = name
        manifest_path.write_text(yaml.dump(raw, default_flow_style=False, sort_keys=False))

    result = {"ok": True, "project": name, "path": str(target.resolve())}
    if as_json:
        _out(result, as_json)
    else:
        _ok(f"Scaffolded project '{name}' at {target.resolve()}")
        print(f"  Edit {target}/neuros.yaml to describe your project.")
        print(f"  Run:  cd {name} && neuros validate")
    return 0


# ---------------------------------------------------------------------------
# neuros validate
# ---------------------------------------------------------------------------

def cmd_validate(manifest_path: str, as_json: bool) -> int:
    """Validate neuros.yaml against the contract schema."""
    result = validate_manifest(manifest_path)
    if as_json:
        _out(result, as_json)
        return 0 if result["ok"] else 1

    if result["ok"]:
        _ok(f"Manifest valid (contract {result['contract_version']})")
        for w in result.get("warnings", []):
            print(f"  [warn] {w}")
    else:
        print(f"[fail] Manifest invalid")
        for e in result["errors"]:
            _err(e)
        for w in result.get("warnings", []):
            print(f"  [warn] {w}")
    return 0 if result["ok"] else 1


# ---------------------------------------------------------------------------
# neuros run <workflow>
# ---------------------------------------------------------------------------

def cmd_run(workflow: str, manifest_path: str, as_json: bool) -> int:
    """Run a workflow locally (no service required)."""
    validation = validate_manifest(manifest_path)
    if not validation["ok"]:
        err = {"ok": False, "errors": validation["errors"]}
        _out(err, as_json)
        if not as_json:
            _err("Manifest invalid — run 'neuros validate' for details.")
        return 1

    manifest = validation["manifest"]
    workflows = manifest.get("workflows") or {}
    if workflow not in workflows:
        available = sorted(workflows.keys())
        err = {
            "ok": False,
            "error": f"Workflow '{workflow}' not found in manifest.",
            "available": available,
        }
        _out(err, as_json)
        if not as_json:
            _err(f"Workflow '{workflow}' not found. Available: {', '.join(available) or '(none)'}")
        return 1

    wf_cfg = workflows[workflow]
    run_id = str(uuid.uuid4())
    store = StateStore()
    project = manifest.get("name", "unknown")
    store.start_run(run_id, project, workflow, backend="local")

    if not as_json:
        print(f"[run] {project}/{workflow}  run_id={run_id}")

    level = wf_cfg.get("level", 2)
    entrypoint = wf_cfg.get("entrypoint")
    run_cmd = wf_cfg.get("run")

    result: dict[str, Any] = {
        "run_id": run_id,
        "project": project,
        "workflow": workflow,
        "backend": "local",
    }

    try:
        if level == 2 and entrypoint:
            # Python entrypoint: module:callable
            if ":" not in entrypoint:
                raise ValueError(f"entrypoint must be 'module:callable', got '{entrypoint}'")
            mod_name, func_name = entrypoint.split(":", 1)
            mod = importlib.import_module(mod_name)
            func = getattr(mod, func_name)
            output = func(run_id=run_id, store=store)
            store.finish_run(run_id, "completed")
            result.update({"ok": True, "status": "completed", "output": output})
        elif run_cmd:
            import subprocess

            proc = subprocess.run(run_cmd, shell=True, capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.strip() or f"Command exited {proc.returncode}")
            store.finish_run(run_id, "completed")
            result.update({
                "ok": True,
                "status": "completed",
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
            })
        else:
            raise ValueError(f"Workflow '{workflow}' has neither 'run' command nor 'entrypoint'.")
    except Exception as exc:
        store.finish_run(run_id, "failed", error=str(exc))
        result.update({"ok": False, "status": "failed", "error": str(exc)})
        _out(result, as_json)
        if not as_json:
            _err(str(exc))
        return 1

    _out(result, as_json)
    if not as_json and result.get("ok"):
        _ok(f"Workflow completed  run_id={run_id}")
    return 0


# ---------------------------------------------------------------------------
# neuros register
# ---------------------------------------------------------------------------

def cmd_register(manifest_path: str, approve: bool, as_json: bool) -> int:
    """Diff and register project + schedules (with approval gate)."""
    validation = validate_manifest(manifest_path)
    if not validation["ok"]:
        err = {"ok": False, "errors": validation["errors"]}
        _out(err, as_json)
        if not as_json:
            _err("Manifest invalid — run 'neuros validate' first.")
        return 1

    manifest = validation["manifest"]
    project_name = manifest.get("name", "unknown")
    store = StateStore()

    registered = store.get_registered_project(project_name)
    previous_manifest = registered["manifest"] if registered else None

    diff = diff_manifests(previous_manifest, manifest)

    result: dict[str, Any] = {
        "project": project_name,
        "diff": diff,
    }

    if diff["change_type"] == "no_change":
        result["ok"] = True
        result["registered"] = False
        result["message"] = "No changes detected; registration skipped."
        _out(result, as_json)
        if not as_json:
            _ok("No changes detected; registration skipped.")
        return 0

    # Show diff before gate
    if not as_json:
        print(f"[register] Project: {project_name}  change_type: {diff['change_type']}")
        if diff["added_workflows"]:
            print(f"  + workflows: {', '.join(diff['added_workflows'])}")
        if diff["removed_workflows"]:
            print(f"  - workflows: {', '.join(diff['removed_workflows'])}")
        if diff["changed_workflows"]:
            print(f"  ~ workflows: {', '.join(diff['changed_workflows'])}")
        for sc in diff.get("schedule_changes", []):
            print(f"  schedule {sc['workflow']}: {sc['before']!r} -> {sc['after']!r}")

    # Approval gate
    if not approve:
        result["ok"] = False
        result["registered"] = False
        result["message"] = "Review the diff above, then re-run with --approve to register."
        _out(result, as_json)
        if not as_json:
            print("\n  Re-run with --approve to confirm and register.")
        return 0

    # Perform registration
    repo_path = str(Path(manifest_path).resolve().parent)
    store.register_project(project_name, repo_path, manifest, approved_by="owner")

    result["ok"] = True
    result["registered"] = True
    result["repo_path"] = repo_path
    result["message"] = f"Project '{project_name}' registered."
    _out(result, as_json)
    if not as_json:
        _ok(f"Project '{project_name}' registered at {repo_path}")
    return 0


# ---------------------------------------------------------------------------
# neuros status
# ---------------------------------------------------------------------------

def cmd_status(limit: int, project: str | None, as_json: bool) -> int:
    """Show recent runs and token metrics."""
    store = StateStore()
    runs = store.list_runs(limit=limit, project=project)
    metrics = store.summary_metrics()

    result = {
        "metrics": metrics,
        "runs": runs,
    }
    if as_json:
        _out(result, as_json)
        return 0

    # Human output
    print("=== NeurOs Status ===")
    print(f"  total_runs:           {metrics['total_runs']}")
    print(f"  completed_runs:       {metrics['completed_runs']}")
    print(f"  waiting_approval:     {metrics['waiting_approval']}")
    print(f"  failed_or_blocked:    {metrics['failed_or_blocked']}")
    print(f"  total_tokens:         {metrics['total_tokens']}")
    print(f"  tokens/accepted_run:  {metrics['tokens_per_accepted_result']}")
    zero_pct = round(metrics["zero_token_run_share"] * 100, 1)
    print(f"  zero-token share:     {zero_pct}%")
    print()
    if not runs:
        print("  (no runs recorded)")
    else:
        hdr = f"{'RUN_ID':36}  {'PROJECT':20}  {'WORKFLOW':24}  {'STATUS':18}  TOKENS"
        print(hdr)
        print("-" * len(hdr))
        for r in runs:
            rid = (r["run_id"] or "")[:36]
            proj = (r["project"] or "")[:20]
            wf = (r["workflow"] or "")[:24]
            st = (r["status"] or "")[:18]
            tok = r.get("tokens_used", 0)
            print(f"{rid:36}  {proj:20}  {wf:24}  {st:18}  {tok}")
    return 0


# ---------------------------------------------------------------------------
# Argument parsing and entry point
# ---------------------------------------------------------------------------

def _parse_args(argv: list[str]) -> tuple[str, dict[str, Any]]:
    """Minimal argument parser — no external deps beyond stdlib."""
    args = argv[:]

    # Global flags
    as_json = "--json" in args
    if "--json" in args:
        args.remove("--json")

    if not args:
        return "help", {"as_json": as_json}

    cmd = args.pop(0)

    if cmd == "new":
        if not args:
            return "error", {"message": "Usage: neuros new <name>", "as_json": as_json}
        return "new", {"name": args[0], "as_json": as_json}

    if cmd == "validate":
        manifest = args[0] if args else "neuros.yaml"
        return "validate", {"manifest_path": manifest, "as_json": as_json}

    if cmd == "run":
        if not args:
            return "error", {"message": "Usage: neuros run <workflow>", "as_json": as_json}
        workflow = args.pop(0)
        manifest = args[0] if args else "neuros.yaml"
        return "run", {"workflow": workflow, "manifest_path": manifest, "as_json": as_json}

    if cmd == "register":
        approve = "--approve" in args
        if "--approve" in args:
            args.remove("--approve")
        manifest = args[0] if args else "neuros.yaml"
        return "register", {"manifest_path": manifest, "approve": approve, "as_json": as_json}

    if cmd == "status":
        limit = 25
        project = None
        i = 0
        while i < len(args):
            if args[i] == "--limit" and i + 1 < len(args):
                limit = int(args[i + 1])
                i += 2
            elif args[i] == "--project" and i + 1 < len(args):
                project = args[i + 1]
                i += 2
            else:
                i += 1
        return "status", {"limit": limit, "project": project, "as_json": as_json}

    return "error", {"message": f"Unknown command '{cmd}'. Commands: new, validate, run, register, status", "as_json": as_json}


def main(argv: list[str] | None = None) -> None:
    if argv is None:
        argv = sys.argv[1:]

    cmd, opts = _parse_args(list(argv))
    as_json = opts.get("as_json", False)

    if cmd == "help":
        print(textwrap.dedent(f"""
            NeurOs CLI  (contract {CONTRACT_VERSION})

            Commands:
              neuros new <name>           Scaffold a new project from starter template
              neuros validate [manifest]  Validate neuros.yaml (default: ./neuros.yaml)
              neuros run <workflow>       Run a workflow locally (no service required)
              neuros register [manifest]  Diff and register project (--approve to confirm)
              neuros status               Show recent runs and token metrics

            Global flags:
              --json                      Output structured JSON instead of human text
        """).strip())
        sys.exit(0)

    if cmd == "error":
        msg = opts["message"]
        if as_json:
            print(json.dumps({"ok": False, "error": msg}, indent=2))
        else:
            _err(msg)
        sys.exit(1)

    if cmd == "new":
        sys.exit(cmd_new(opts["name"], as_json))

    if cmd == "validate":
        sys.exit(cmd_validate(opts["manifest_path"], as_json))

    if cmd == "run":
        sys.exit(cmd_run(opts["workflow"], opts["manifest_path"], as_json))

    if cmd == "register":
        sys.exit(cmd_register(opts["manifest_path"], opts["approve"], as_json))

    if cmd == "status":
        sys.exit(cmd_status(opts["limit"], opts["project"], as_json))


if __name__ == "__main__":
    main()
