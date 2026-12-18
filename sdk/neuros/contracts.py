"""NeurOs contract loading, JSON Schema validation, and manifest diffing."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import jsonschema
import yaml

CONTRACT_VERSION = "0.1"
SUPPORTED_MAJOR_MINOR = ("0", "1")

_FORBIDDEN_SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|secret|password|passwd|private[_-]?key|access[_-]?token|bearer)",
    re.IGNORECASE,
)


def contracts_dir() -> Path:
    """Locate the contracts/ directory in repo or installed package."""
    here = Path(__file__).resolve()
    for parent in (here.parent.parent.parent, here.parent):
        candidate = parent / "contracts"
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("Could not locate NeurOs contracts/ directory")


def load_schema(name: str) -> dict[str, Any]:
    path = contracts_dir() / name
    return json.loads(path.read_text(encoding="utf-8"))


def _scan_forbidden_keys(obj: Any, prefix: str = "") -> list[str]:
    findings: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f"{prefix}.{k}" if prefix else str(k)
            if _FORBIDDEN_SECRET_KEY_RE.search(str(k)):
                findings.append(f"Forbidden credential-like key in manifest: '{full}'")
            findings.extend(_scan_forbidden_keys(v, full))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            findings.extend(_scan_forbidden_keys(item, f"{prefix}[{idx}]"))
    return findings


def load_manifest(path: str | Path = "neuros.yaml") -> dict[str, Any]:
    manifest_path = Path(path)
    if manifest_path.is_dir():
        manifest_path = manifest_path / "neuros.yaml"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Manifest must be a YAML mapping: {manifest_path}")
    return data


def validate_manifest(path: str | Path = "neuros.yaml") -> dict[str, Any]:
    """Validate a neuros.yaml manifest against manifest.schema.json and policy rules.

    Returns a dict with: ok, errors, warnings, manifest, contract_version.
    """
    errors: list[str] = []
    warnings: list[str] = []
    manifest: dict[str, Any] | None = None

    try:
        manifest = load_manifest(path)
    except Exception as exc:
        return {
            "ok": False,
            "errors": [str(exc)],
            "warnings": [],
            "manifest": None,
            "contract_version": CONTRACT_VERSION,
        }

    # Check contract version compatibility explicitly
    declared = str(manifest.get("neuros", ""))
    parts = declared.split(".")
    if len(parts) < 2 or (parts[0], parts[1]) != SUPPORTED_MAJOR_MINOR:
        errors.append(
            f"Incompatible contract version '{declared}': NeurOs runtime supports {CONTRACT_VERSION}.x"
        )

    schema = load_schema("manifest.schema.json")
    validator = jsonschema.Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(manifest), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"{loc}: {err.message}")

    errors.extend(_scan_forbidden_keys(manifest))

    # Warn if Level 2 workflow has no entrypoint
    workflows = manifest.get("workflows") or {}
    if isinstance(workflows, dict):
        for wf_name, wf_cfg in workflows.items():
            if isinstance(wf_cfg, dict) and wf_cfg.get("level", 2) == 2 and not wf_cfg.get("entrypoint"):
                warnings.append(
                    f"workflows.{wf_name}: level 2 workflow has no 'entrypoint' (will execute via 'run' command)"
                )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "manifest": manifest,
        "contract_version": CONTRACT_VERSION,
    }


def validate_handoff(payload: dict[str, Any]) -> list[str]:
    schema = load_schema("handoff.schema.json")
    validator = jsonschema.Draft202012Validator(schema)
    return [
        f"{'.'.join(str(p) for p in e.path) or '<root>'}: {e.message}"
        for e in validator.iter_errors(payload)
    ]


def diff_manifests(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    """Compute a human- and agent-readable diff for `neuros register`."""
    if previous is None:
        return {
            "change_type": "create",
            "added_workflows": sorted((current.get("workflows") or {}).keys()),
            "removed_workflows": [],
            "changed_workflows": [],
            "schedule_changes": [
                {"workflow": k, "before": None, "after": v.get("schedule")}
                for k, v in (current.get("workflows") or {}).items()
                if v.get("schedule")
            ],
        }

    prev_wf = previous.get("workflows") or {}
    curr_wf = current.get("workflows") or {}
    added = sorted(set(curr_wf) - set(prev_wf))
    removed = sorted(set(prev_wf) - set(curr_wf))
    changed = sorted(k for k in set(curr_wf) & set(prev_wf) if curr_wf[k] != prev_wf[k])
    schedule_changes = []
    for k in sorted(set(curr_wf) | set(prev_wf)):
        before = prev_wf.get(k, {}).get("schedule")
        after = curr_wf.get(k, {}).get("schedule")
        if before != after:
            schedule_changes.append({"workflow": k, "before": before, "after": after})

    return {
        "change_type": "update" if (added or removed or changed or previous != current) else "no_change",
        "added_workflows": added,
        "removed_workflows": removed,
        "changed_workflows": changed,
        "schedule_changes": schedule_changes,
    }
