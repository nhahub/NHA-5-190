"""Restore must preserve the storage root used as a Docker volume mount."""

import argparse
import sqlite3
from pathlib import Path

from app import cli


def test_restore_preserves_storage_mount_root(tmp_path, monkeypatch):
    backup = tmp_path / "backup"
    backup.mkdir()
    with sqlite3.connect(backup / "wardiq_studio.db") as connection:
        connection.execute("CREATE TABLE marker (value TEXT)")
        connection.execute("INSERT INTO marker VALUES ('restored')")
    (backup / "uploads").mkdir()
    (backup / "uploads" / "garment.jpg").write_bytes(b"backup-photo")
    storage = tmp_path / "uploads-mount"
    storage.mkdir()
    (storage / "stale.jpg").write_bytes(b"stale")
    (storage / "old-folder").mkdir()
    (storage / "old-folder" / "old.jpg").write_bytes(b"stale")
    original_rmtree = cli.shutil.rmtree

    def reject_mount_removal(path, *args, **kwargs):
        assert Path(path) != storage, "Cannot remove a Docker volume mount point"
        return original_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(cli.shutil, "rmtree", reject_mount_removal)
    target_db = tmp_path / "runtime" / "studio.db"
    args = argparse.Namespace(
        confirm=True, source=str(backup), db_path=str(target_db), storage_dir=str(storage)
    )
    assert cli.cmd_restore(args) == 0
    assert storage.is_dir()
    assert sorted(child.name for child in storage.iterdir()) == ["garment.jpg"]
    assert (storage / "garment.jpg").read_bytes() == b"backup-photo"
    with sqlite3.connect(target_db) as connection:
        assert connection.execute("SELECT value FROM marker").fetchone() == ("restored",)
