"""
Back up or restore the farm records.

    python scripts/backup_database.py create
    python scripts/backup_database.py list
    python scripts/backup_database.py restore backups/agropulse_20260101_080000.db

Backups can be made while the application is running. Close it before a restore.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db.backup import BackupError, create_backup, list_backups, restore_backup  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Back up or restore the farm records.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="write a new backup")
    create.add_argument("--folder", help="where to write it (default: backups/)")
    commands.add_parser("list", help="show existing backups")
    restore = commands.add_parser("restore", help="replace the current records with a backup")
    restore.add_argument("file")
    restore.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args(argv)

    try:
        if args.command == "create":
            print(f"Backup written: {create_backup(args.folder)}")
        elif args.command == "list":
            for path in list_backups():
                print(f"{path}  ({path.stat().st_size / 1024:.0f} KB)")
        else:
            if not args.yes:
                print("This replaces ALL current farm records with those in the backup.")
                if input("Close AgroPulse AI first. Type RESTORE to continue: ").strip() != "RESTORE":
                    print("Nothing was changed.")
                    return 1
            safety = restore_backup(args.file)
            print("Records restored.")
            if safety:
                print(f"The previous records were saved to: {safety}")
    except BackupError as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
