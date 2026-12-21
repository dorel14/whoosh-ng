"""CLI for index backups (EPIC 23, BKP-5).

Usage::

    whoosh-ng-backup create indexdir /backups --hmac-key-env BACKUP_KEY
    whoosh-ng-backup restore <backup_id> s3://bucket/prefix indexdir-restored
    whoosh-ng-backup verify <backup_id> /backups
    whoosh-ng-backup list /backups
    whoosh-ng-backup prune /backups --keep-last 7 --keep-daily 30

``<dest>`` is a directory or an ``s3://bucket/prefix`` URI. The HMAC key is
read from the environment variable named by ``--hmac-key-env``, never from the
command line. Exit codes: 0 ok, 1 backup error, 2 usage.

Archives are trusted input (pickled schemas): never restore an untrusted one.

Author: dorel14
Version: 1.0.0
"""

from __future__ import annotations

import argparse
import os
import sys

from whoosh_modern.backup import (
    BackupError,
    apply_retention,
    backup_index,
    list_backups,
    restore_index,
    verify_backup,
)
from whoosh_modern.backup.app_state import resolve_destination


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser.

    Returns:
        Configured ``ArgumentParser``.
    """
    parser = argparse.ArgumentParser(
        prog="whoosh-ng-backup", description="Back up Whoosh-NG indexes."
    )
    parser.add_argument(
        "--hmac-key-env", metavar="VAR", help="Name of the env var holding the HMAC key."
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    p = sub.add_parser("create", help="Back up an index.")
    p.add_argument("index_dir")
    p.add_argument("dest")
    p = sub.add_parser("restore", help="Restore a backup into a directory.")
    p.add_argument("backup_id")
    p.add_argument("dest")
    p.add_argument("index_dir")
    p = sub.add_parser("verify", help="Verify a backup without restoring it.")
    p.add_argument("backup_id")
    p.add_argument("dest")
    p = sub.add_parser("list", help="List the complete backups.")
    p.add_argument("dest")
    p = sub.add_parser("prune", help="Delete backups outside a retention policy.")
    p.add_argument("dest")
    for name in ("keep-last", "keep-daily", "keep-weekly"):
        p.add_argument(f"--{name}", type=int)
    return parser


def _run(args: argparse.Namespace) -> None:
    key = None
    if args.hmac_key_env:
        value = os.environ.get(args.hmac_key_env)
        if value is None:
            raise BackupError(f"Environment variable {args.hmac_key_env} is not set")
        key = value.encode("utf-8")
    dest = resolve_destination(args.dest, None)
    if args.command == "create":
        m = backup_index(args.index_dir, dest, hmac_key=key)
        print(f"{m.backup_id} generation={m.generation} files={len(m.files)}")
    elif args.command == "restore":
        m = restore_index(dest, args.backup_id, args.index_dir, hmac_key=key)
        print(f"restored {m.backup_id} into {args.index_dir}")
    elif args.command == "verify":
        m = verify_backup(dest, args.backup_id, hmac_key=key)
        print(f"ok {m.backup_id}")
    elif args.command == "list":
        for m in list_backups(dest):
            print(f"{m.backup_id}\t{m.created_at}\tgeneration={m.generation}")
    else:
        deleted = apply_retention(
            dest,
            keep_last=args.keep_last,
            keep_daily=args.keep_daily,
            keep_weekly=args.keep_weekly,
        )
        print(f"deleted {len(deleted)} backup(s)")


def main(argv: list[str] | None = None) -> int:
    """Run the CLI.

    Args:
        argv: Arguments; defaults to ``sys.argv[1:]``.

    Returns:
        0 on success, 1 on a backup error, 2 on a usage error.
    """
    try:
        args = _build_parser().parse_args(argv)
    except SystemExit as exc:  # argparse exits with 2 (or 0 for --help)
        return int(exc.code or 0)
    try:
        _run(args)
    except BackupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:  # e.g. prune without any --keep-* option
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
