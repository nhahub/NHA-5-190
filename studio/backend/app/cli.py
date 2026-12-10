"""Administrative and operational CLI for WARDIQ Studio.

Usage (from backend/):
  python -m app.cli migrate
  python -m app.cli create-admin --email admin@example.com --name "Project Admin"
  python -m app.cli reset-password --email user@example.com
  python -m app.cli cleanup-demos
  python -m app.cli backup --output ../backups/manual-backup
  python -m app.cli restore --source ../backups/manual-backup --confirm
"""

from __future__ import annotations

import argparse
import getpass
import json
import shutil
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4

from app.config import DB_PATH, STORAGE_BACKEND, STORAGE_DIR, load_security_settings
from app.db import StudioDatabase
from app.migrations import get_schema_version, run_migrations
from app.security import hash_password, normalize_email, utc_now_iso, validate_password_policy
from app.seed_data import cleanup_expired_demo_sessions
from app.storage import create_photo_storage


def _prompt_password(prompt_label: str = "Password") -> str:
    settings = load_security_settings()
    pw1 = getpass.getpass(
        f"{prompt_label} (min {settings.min_password_length} chars, passphrases welcome): "
    )
    pw2 = getpass.getpass(f"Confirm {prompt_label.lower()}: ")
    if pw1 != pw2:
        raise ValueError("Passwords do not match.")
    validate_password_policy(pw1, settings)
    return pw1


def cmd_migrate(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path).resolve()
    before = get_schema_version(db_path)
    applied = run_migrations(db_path)
    after = get_schema_version(db_path)
    if applied:
        for item in applied:
            print(f"Applied migration {item['version']:03d} ({item['name']}): {item['details']}")
    else:
        print(f"Database already up to date at schema version {after}.")
    print(f"Database path: {db_path} (v{before} -> v{after})")
    return 0


def cmd_create_admin(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path).resolve()
    db = StudioDatabase(db_path=db_path, auto_migrate=True)
    email_norm, email_display = normalize_email(args.email)
    existing = db.get_user_by_email(email_norm)

    if existing:
        if not args.promote:
            print(
                f"Account '{email_display}' already exists (role={existing['role']}, "
                f"status={existing['status']}). "
                "Pass --promote to grant administrator privileges to an existing registered "
                "account.",
                file=sys.stderr,
            )
            return 2
        if existing["account_kind"] != "registered":
            print("Only registered user accounts can be promoted to admin.", file=sys.stderr)
            return 2
        db.promote_user_to_admin(existing["id"])
        print(f"Promoted '{email_display}' ({existing['id']}) to administrator.")
        return 0

    name = (args.name or "").strip()
    if not name:
        name = input("Admin display name: ").strip()
    if not name:
        print("Admin name is required.", file=sys.stderr)
        return 2

    password = _prompt_password("Admin password")
    pw_hash = hash_password(password)
    user_id = f"usr_{uuid4().hex[:14]}"
    created = db.create_user(
        user_id=user_id,
        name=name,
        email_normalized=email_norm,
        email_display=email_display,
        password_hash=pw_hash,
        role="admin",
        account_kind="registered",
    )
    print(f"Created administrator account '{created['email']}' (id={created['id']}).")
    return 0


def cmd_reset_password(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path).resolve()
    db = StudioDatabase(db_path=db_path, auto_migrate=True)
    email_norm, email_display = normalize_email(args.email)
    user = db.get_user_by_email(email_norm)
    if user is None or user["account_kind"] != "registered":
        print(f"Registered account '{email_display}' was not found.", file=sys.stderr)
        return 2

    new_password = _prompt_password("New password")
    pw_hash = hash_password(new_password)
    db.update_user_password(user["id"], pw_hash)
    revoked = db.revoke_all_user_sessions(user["id"], reason="admin_cli_password_reset")
    print(
        f"Password updated for '{user['email']}' (id={user['id']}). "
        f"Revoked {revoked} active session(s)."
    )
    return 0


def cmd_cleanup_demos(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path).resolve()
    storage_dir = Path(args.storage_dir).resolve()
    db = StudioDatabase(db_path=db_path, auto_migrate=True)
    storage = create_photo_storage(STORAGE_BACKEND, storage_dir)
    result = cleanup_expired_demo_sessions(db, storage)
    print(json.dumps(result, indent=2))
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    db_path = Path(args.db_path).resolve()
    storage_dir = Path(args.storage_dir).resolve()
    out_dir = Path(args.output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not db_path.is_file():
        print(f"Database file does not exist: {db_path}", file=sys.stderr)
        return 2

    dst_db = out_dir / "wardiq_studio.db"
    src_conn = sqlite3.connect(db_path, timeout=20.0)
    try:
        dst_conn = sqlite3.connect(dst_db)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()

    dst_uploads = out_dir / "uploads"
    if dst_uploads.exists():
        shutil.rmtree(dst_uploads)
    if storage_dir.exists():
        shutil.copytree(storage_dir, dst_uploads)
    else:
        dst_uploads.mkdir(parents=True, exist_ok=True)

    file_count = sum(1 for p in dst_uploads.rglob("*") if p.is_file())
    manifest = {
        "created_at": utc_now_iso(),
        "schema_version": get_schema_version(dst_db),
        "source_db": str(db_path),
        "source_storage_dir": str(storage_dir),
        "photo_files": file_count,
    }
    (out_dir / "backup_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"Backup complete: {out_dir} (schema v{manifest['schema_version']}, {file_count} photo "
        "files)"
    )
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    if not args.confirm:
        print("Refusing to overwrite local data without --confirm.", file=sys.stderr)
        return 2

    src_dir = Path(args.source).resolve()
    src_db = src_dir / "wardiq_studio.db"
    src_uploads = src_dir / "uploads"
    if not src_db.is_file():
        print(f"Backup database not found at: {src_db}", file=sys.stderr)
        return 2

    db_path = Path(args.db_path).resolve()
    storage_dir = Path(args.storage_dir).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Use SQLite online backup API to restore cleanly
    src_conn = sqlite3.connect(src_db)
    try:
        dst_conn = sqlite3.connect(db_path)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()

    # Keep the storage root: Docker volumes cannot have their mount point removed.
    storage_dir.mkdir(parents=True, exist_ok=True)
    for child in storage_dir.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    if src_uploads.exists():
        shutil.copytree(src_uploads, storage_dir, dirs_exist_ok=True)

    file_count = sum(1 for p in storage_dir.rglob("*") if p.is_file())
    print(f"Restored database to {db_path} and {file_count} photo files to {storage_dir}.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli", description="WARDIQ Studio Admin CLI"
    )
    parser.add_argument("--db-path", default=str(DB_PATH), help="Path to SQLite database file")
    parser.add_argument(
        "--storage-dir", default=str(STORAGE_DIR), help="Path to local photo storage directory"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_mig = sub.add_parser("migrate", help="Apply pending SQLite schema migrations")
    p_mig.set_defaults(func=cmd_migrate)

    p_adm = sub.add_parser(
        "create-admin", help="Create the first admin or promote an existing user"
    )
    p_adm.add_argument("--email", required=True, help="Admin email address")
    p_adm.add_argument("--name", default="", help="Admin display name")
    p_adm.add_argument(
        "--promote", action="store_true", help="Promote an existing registered user to admin"
    )
    p_adm.set_defaults(func=cmd_create_admin)

    p_rst = sub.add_parser(
        "reset-password", help="Locally reset a registered user's password and revoke sessions"
    )
    p_rst.add_argument("--email", required=True, help="User email address")
    p_rst.set_defaults(func=cmd_reset_password)

    p_cln = sub.add_parser(
        "cleanup-demos", help="Delete expired temporary demo sessions and uploaded demo files"
    )
    p_cln.set_defaults(func=cmd_cleanup_demos)

    p_bak = sub.add_parser(
        "backup", help="Create a consistent backup of SQLite DB and uploaded photos"
    )
    p_bak.add_argument("--output", required=True, help="Destination backup directory")
    p_bak.set_defaults(func=cmd_backup)

    p_res = sub.add_parser(
        "restore", help="Restore SQLite DB and uploaded photos from a backup directory"
    )
    p_res.add_argument("--source", required=True, help="Source backup directory")
    p_res.add_argument(
        "--confirm", action="store_true", help="Confirm overwriting current local data"
    )
    p_res.set_defaults(func=cmd_restore)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
