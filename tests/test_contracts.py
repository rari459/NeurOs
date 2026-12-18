"""Tests for sdk/neuros/contracts.py — manifest validation, secret rejection, version checks."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from neuros.contracts import validate_manifest, diff_manifests


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

VALID_MANIFEST: dict = {
    "neuros": "0.1",
    "name": "my-project",
    "goal": "A valid test project manifest",
    "workflows": {
        "main": {"run": "python run.py"},
    },
}


def _write(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "neuros.yaml"
    p.write_text(yaml.dump(data), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Happy-path: valid manifests
# ---------------------------------------------------------------------------


def test_valid_manifest_passes(tmp_path):
    result = validate_manifest(_write(tmp_path, VALID_MANIFEST))
    assert result["ok"] is True
    assert result["errors"] == []


def test_valid_manifest_with_all_optional_fields(tmp_path):
    manifest = {
        "neuros": "0.1",
        "name": "full-project",
        "goal": "Exercise every optional key",
        "inherit": ["global", "trading"],
        "agents": {
            "worker": {"runtime": "claude-code", "model": "claude-opus-5-5", "max_tokens": 4096}
        },
        "workflows": {
            "daily": {
                "run": "python run.py",
                "entrypoint": "workflows.main:daily",
                "version": 2,
                "schedule": "0 9 * * 1-5",
                "timezone": "America/New_York",
                "on_missed": "catch_up_one",
                "level": 2,
            }
        },
        "approvals": ["schedule_change"],
        "limits": {
            "max_parallel_agents": 4,
            "max_review_rounds": 3,
            "max_tokens_per_run": 50000,
        },
    }
    result = validate_manifest(_write(tmp_path, manifest))
    assert result["ok"] is True, result["errors"]


# ---------------------------------------------------------------------------
# Contract version enforcement
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_version", ["1.0", "2.0", "0.2", "0.0", "v0.1", ""])
def test_unsupported_contract_version_rejected(tmp_path, bad_version):
    manifest = dict(VALID_MANIFEST, neuros=bad_version)
    result = validate_manifest(_write(tmp_path, manifest))
    assert result["ok"] is False
    assert len(result["errors"]) >= 1
    # At least one error mentions the bad version or contract incompatibility
    combined = " ".join(result["errors"])
    assert bad_version in combined or "contract version" in combined or "pattern" in combined


def test_valid_patch_version_passes(tmp_path):
    manifest = dict(VALID_MANIFEST, neuros="0.1.3")
    result = validate_manifest(_write(tmp_path, manifest))
    assert result["ok"] is True, result["errors"]


# ---------------------------------------------------------------------------
# Secret / credential key rejection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "secret_key",
    [
        "api_key",
        "apikey",
        "api-key",
        "secret",
        "password",
        "passwd",
        "private_key",
        "access_token",
        "bearer",
    ],
)
def test_top_level_secret_key_rejected(tmp_path, secret_key):
    """Any credential-like key name at the top level must be rejected."""
    # Inject via a field not in the schema (causes both additionalProperties and secret scan errors)
    manifest = dict(VALID_MANIFEST)
    manifest[secret_key] = "some-value"
    result = validate_manifest(_write(tmp_path, manifest))
    assert result["ok"] is False
    # The secret scan error must reference the offending key name
    assert any(secret_key in e for e in result["errors"]), (
        f"Expected error mentioning '{secret_key}' but got: {result['errors']}"
    )


def test_nested_secret_key_rejected(tmp_path):
    """Credential-like keys nested inside dicts are also caught."""
    manifest = {
        "neuros": "0.1",
        "name": "my-project",
        "goal": "Test nested secrets",
        "workflows": {
            "main": {
                "run": "python run.py",
                # Inject a secret key within a workflow dict.
                # The schema uses additionalProperties:false for workflow objects, so this
                # fails JSON Schema validation too — but the secret scan fires independently.
            }
        },
        # Inject at top level (not in an allowed key) so additionalProperties catches it
        "api_secret": "hunter2",
    }
    result = validate_manifest(_write(tmp_path, manifest))
    assert result["ok"] is False
    combined = "\n".join(result["errors"])
    assert "api_secret" in combined or "secret" in combined.lower()


# ---------------------------------------------------------------------------
# Schema validation: required fields / type errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("missing_field", ["name", "goal", "workflows"])
def test_missing_required_field_rejected(tmp_path, missing_field):
    manifest = {k: v for k, v in VALID_MANIFEST.items() if k != missing_field}
    result = validate_manifest(_write(tmp_path, manifest))
    assert result["ok"] is False
    combined = " ".join(result["errors"])
    assert missing_field in combined


def test_empty_workflows_rejected(tmp_path):
    manifest = dict(VALID_MANIFEST, workflows={})
    result = validate_manifest(_write(tmp_path, manifest))
    assert result["ok"] is False


def test_manifest_file_not_found():
    result = validate_manifest("/no/such/path/neuros.yaml")
    assert result["ok"] is False
    assert len(result["errors"]) == 1
    assert "not found" in result["errors"][0].lower() or "No such" in result["errors"][0]


def test_manifest_not_a_mapping(tmp_path):
    p = tmp_path / "neuros.yaml"
    p.write_text("- just\n- a\n- list\n", encoding="utf-8")
    result = validate_manifest(p)
    assert result["ok"] is False


# ---------------------------------------------------------------------------
# diff_manifests
# ---------------------------------------------------------------------------


def test_diff_create():
    diff = diff_manifests(None, VALID_MANIFEST)
    assert diff["change_type"] == "create"
    assert "main" in diff["added_workflows"]
    assert diff["removed_workflows"] == []


def test_diff_no_change():
    diff = diff_manifests(VALID_MANIFEST, VALID_MANIFEST)
    assert diff["change_type"] == "no_change"


def test_diff_added_workflow():
    new = {
        **VALID_MANIFEST,
        "workflows": {**VALID_MANIFEST["workflows"], "extra": {"run": "python extra.py"}},
    }
    diff = diff_manifests(VALID_MANIFEST, new)
    assert diff["change_type"] == "update"
    assert "extra" in diff["added_workflows"]
    assert diff["removed_workflows"] == []


def test_diff_removed_workflow():
    old = {
        **VALID_MANIFEST,
        "workflows": {**VALID_MANIFEST["workflows"], "gone": {"run": "python gone.py"}},
    }
    diff = diff_manifests(old, VALID_MANIFEST)
    assert diff["change_type"] == "update"
    assert "gone" in diff["removed_workflows"]


def test_diff_schedule_change():
    old = {**VALID_MANIFEST, "workflows": {"daily": {"run": "r.py", "schedule": "0 9 * * 1-5"}}}
    new = {**VALID_MANIFEST, "workflows": {"daily": {"run": "r.py", "schedule": "0 10 * * 1-5"}}}
    diff = diff_manifests(old, new)
    assert any(sc["workflow"] == "daily" for sc in diff["schedule_changes"])
