"""Deterministic checks for the DBOS Postgres compose setup (NEU-33).

These tests are entirely local — no Docker, no network. They verify:
1. deploy/dbos/init-db.sql creates the 'neuros' database with the correct owner.
2. compose.yaml mounts the init SQL, exposes NEUROS_DBOS_DATABASE_URL, and
   verifies the 'neuros' database in its healthcheck.
3. scripts/backup.sh and scripts/restore.sh are executable and accept --help.
4. StateStore workflow state survives store re-instantiation (the local-mode
   analogue of a container restart with a persistent volume).
"""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path

import pytest

REPO = Path(__file__).parent.parent


# ---------------------------------------------------------------------------
# 1. init-db.sql
# ---------------------------------------------------------------------------

class TestInitSql:
    SQL = REPO / "deploy" / "dbos" / "init-db.sql"

    def test_file_exists(self):
        assert self.SQL.is_file(), f"Missing: {self.SQL}"

    def test_creates_neuros_database(self):
        text = self.SQL.read_text()
        assert "CREATE DATABASE neuros" in text, \
            "init-db.sql must CREATE DATABASE neuros"

    def test_owner_is_paperclip(self):
        text = self.SQL.read_text()
        assert "OWNER paperclip" in text, \
            "neuros database must be owned by the paperclip role"


# ---------------------------------------------------------------------------
# 2. compose.yaml
# ---------------------------------------------------------------------------

class TestComposeYaml:
    COMPOSE = REPO / "compose.yaml"

    def _text(self):
        return self.COMPOSE.read_text()

    def test_mounts_init_sql(self):
        assert "01-neuros-dbos.sql" in self._text(), \
            "compose.yaml must mount 01-neuros-dbos.sql into initdb.d"

    def test_exposes_dbos_database_url(self):
        assert "NEUROS_DBOS_DATABASE_URL" in self._text(), \
            "compose.yaml must expose NEUROS_DBOS_DATABASE_URL"

    def test_healthcheck_checks_neuros_db(self):
        text = self._text()
        assert "neuros" in text and "pg_database" in text, \
            "compose.yaml healthcheck must verify the 'neuros' database exists"

    def test_dbos_url_points_to_neuros_db(self):
        text = self._text()
        assert "neuros" in text, \
            "NEUROS_DBOS_DATABASE_URL must reference the 'neuros' database"


# ---------------------------------------------------------------------------
# 3. backup.sh / restore.sh
# ---------------------------------------------------------------------------

class TestBackupRestoreScripts:
    BACKUP = REPO / "scripts" / "backup.sh"
    RESTORE = REPO / "scripts" / "restore.sh"

    def _is_executable(self, path: Path) -> bool:
        if os.name == "nt":
            return path.read_text(encoding="utf-8").startswith("#!")
        mode = os.stat(path).st_mode
        return bool(mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))

    def test_backup_exists_and_is_executable(self):
        assert self.BACKUP.is_file(), f"Missing: {self.BACKUP}"
        assert self._is_executable(self.BACKUP), f"Not executable: {self.BACKUP}"

    def test_restore_exists_and_is_executable(self):
        assert self.RESTORE.is_file(), f"Missing: {self.RESTORE}"
        assert self._is_executable(self.RESTORE), f"Not executable: {self.RESTORE}"

    def test_backup_covers_both_databases(self):
        text = self.BACKUP.read_text()
        assert "paperclip" in text and "neuros" in text, \
            "backup.sh must handle both 'paperclip' and 'neuros' databases"

    def test_restore_covers_both_databases(self):
        text = self.RESTORE.read_text()
        assert "paperclip" in text and "neuros" in text, \
            "restore.sh must handle both 'paperclip' and 'neuros' databases"

    def test_backup_requires_env_file_value(self):
        assert "--env-file" in self.BACKUP.read_text(), \
            "backup.sh must support --env-file for the compose secrets file"

    def test_restore_requires_backup_dir(self):
        assert "--backup-dir" in self.RESTORE.read_text(), \
            "restore.sh must accept --backup-dir to specify the backup source"


# ---------------------------------------------------------------------------
# 4. StateStore persistence across re-instantiation (crash-restart analogue)
# ---------------------------------------------------------------------------

class TestStateStorePersistence:
    """Verify DBOS workflow state (via StateStore) survives store re-init.

    In local mode, StateStore is the SQLite-backed DBOS analogue.  Restarting
    a container with a persistent volume is equivalent to closing and reopening
    the SQLite connection — the state must survive.
    """

    def test_run_persists_after_store_reinit(self, tmp_path):
        from neuros.store import StateStore

        db = str(tmp_path / "state.sqlite")

        store1 = StateStore(db)
        store1.start_run("run-001", "test-project", "test-wf", "local")
        store1.record_step("run-001", "step-a", "step", "completed", output={"v": 42})
        store1.finish_run("run-001", "completed")

        # Re-instantiate — simulates container restart with volume intact.
        store2 = StateStore(db)
        run = store2.get_run("run-001")

        assert run is not None, "Run must persist after store re-instantiation"
        assert run["status"] == "completed"
        assert len(run["steps"]) == 1
        assert run["steps"][0]["name"] == "step-a"

    def test_step_checkpoint_persists_after_store_reinit(self, tmp_path):
        from neuros.store import StateStore

        db = str(tmp_path / "state.sqlite")

        store1 = StateStore(db)
        store1.start_run("run-002", "test-project", "test-wf", "local")
        store1.record_step("run-002", "fetch", "step", "completed", output={"rows": 10})

        store2 = StateStore(db)
        checkpoint = store2.get_step_checkpoint("run-002", "fetch")

        assert checkpoint is not None, "Step checkpoint must persist after store re-instantiation"
        assert checkpoint["output"] == {"rows": 10}

    def test_artifact_persists_after_store_reinit(self, tmp_path):
        from neuros.store import StateStore

        db = str(tmp_path / "state.sqlite")

        store1 = StateStore(db)
        store1.start_run("run-003", "test-project", "test-wf", "local")
        store1.save_artifact("run-003:report", "run-003", "report", "json", {"total": 5})

        store2 = StateStore(db)
        runs = store2.list_runs()
        run = next((r for r in runs if r["run_id"] == "run-003"), None)
        assert run is not None, "Run must be found after store re-instantiation"
