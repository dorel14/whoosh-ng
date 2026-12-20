---
title: "Index backup and restore"
sidebar_position: 270
---

# Index backup and restore

`whoosh_modern.backup` takes a consistent snapshot of a live index, stores it with a SHA-256 manifest, and restores it atomically. Only the index is covered here; application state (checkpoints, datasets) comes in a later release.

:::warning Archives are trusted input
An index stores pickled schemas and codecs. Restoring an archive from an untrusted source can run arbitrary code. Restore only archives you made, and sign them with an HMAC key (below) when they travel through a medium you do not control.
:::

## Back up

```python
from whoosh.index import open_dir
from whoosh_modern.backup import LocalDestination, backup_index

ix = open_dir("indexdir")
dest = LocalDestination("/backups/search")
manifest = backup_index(ix, dest, hmac_key=b"my-secret")  # hmac_key is optional
print(manifest.backup_id, manifest.generation, len(manifest.files))
```

`backup_index` also accepts the index directory (`backup_index("indexdir", dest)`; pass `indexname=` if it is not `MAIN`).

How the snapshot stays consistent while writers commit: the index write lock is held for a few milliseconds, the latest TOC generation and the exact files it references are hard-linked into a hidden staging directory, then the lock is released. The files are hashed and uploaded from the links, which survive Whoosh's post-commit cleanup. Readers are never blocked. If hard links are impossible (FAT, network share, other volume), files are copied while the lock is held, so writers wait longer. If a writer keeps the lock beyond `lock_timeout` (30 s by default), `IndexLockedError` is raised.

The archive is `<backup_id>/index/<files>`, then `manifest.sig` (if signed), then `manifest.json` last: a backup without a manifest is partial and can never be restored.

## Verify and restore

```python
from whoosh_modern.backup import restore_index, verify_backup

verify_backup(dest, manifest.backup_id, hmac_key=b"my-secret")
restore_index(dest, manifest.backup_id, "indexdir-restored", hmac_key=b"my-secret")
```

Pass `None` as `backup_id` for the most recent complete backup. Restore copies into a temporary directory next to the target, checks every size and SHA-256 (and the HMAC), reads the TOC with Whoosh's allow-listed unpickler, validates each segment, then swaps the directory. On any failure the target is untouched.

Rules for the target directory:

- It must not exist, be empty, or hold the index being replaced; any other directory is refused.
- It is replaced as a whole. Close every reader and writer first. A locked index, or (on Windows) open files, raises `TargetBusyError` and leaves the target intact.

## Destinations

A destination implements the streaming `BackupDestination` protocol (`open_write`, `open_read`, `exists`, `list`, `delete`). `LocalDestination` stores files under a directory; remote adapters are planned.

## Errors

All derive from `BackupError`: `IndexLockedError`, `SnapshotError`, `IntegrityError`, `SignatureError`, `ManifestError`, `BackupNotFoundError`, `RestoreError`, `TargetBusyError`, `DestinationError`.
