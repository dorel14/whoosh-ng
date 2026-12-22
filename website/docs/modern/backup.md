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

Files are stored as content-addressed objects `objects/<2 hex>/<sha256>`, shared between backups. Then come `<backup_id>/manifest.sig` (if signed) and `<backup_id>/manifest.json` last: a backup without a manifest is partial and can never be restored. The manifest (format 3) lists every file of the backup, so each backup is complete, but an object already in the destination is not uploaded again: a second backup only writes the new segments, the TOC and the changed state files. Formats 1 and 2 (one directory per backup) are still read, verified and restored.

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

## Application backup

`SearchApplication.backup()` saves the index **and** the application state in one backup id. The index is snapshotted first, then each state store, then the configuration; a checkpoint can therefore be ahead of the index but never behind it, and replaying a few rows is idempotent (upsert).

```yaml
backup:
  destination: /var/backups/whoosh
  include:
    - {name: checkpoints, path: state/checkpoints}       # FileCheckpointStore
    - {name: datasets,    path: state/datasets}          # FileDatasetStore
    - {name: jobs,        path: state/jobs}              # FileJobStore
    - {name: enrichment,  path: state/enrichment.sqlite, kind: sqlite}
  include_embedding_cache: false      # true needs embedding_cache_path
  embedding_cache_path: cache/emb.npz
  hmac_key: env:WHOOSH_BACKUP_KEY     # env: / keyring: reference only
  lock_timeout: 30
  staging_max_age: 3600
```

| Key | Meaning |
|---|---|
| `destination` | Local directory receiving the backups. |
| `include` | State stores: `name`, `path`, `kind` (`directory` default, `sqlite`, `file`). |
| `include_embedding_cache` | Archive the embedding cache. Off by default (it can be recomputed). |
| `hmac_key` | `env:VAR` or `keyring:service/user`. An inline key is refused. |
| `staging_max_age` | Leftover `.bkp-staging-*` directories of crashed snapshots older than this (seconds) are removed at the start of a backup. |

```python
manifest = app.backup()                      # uses the backup: block
app.restore(manifest.backup_id)              # or None for the latest
```

`restore()` closes the open searchers (on Windows, open files block the swap), restores into a temporary directory, verifies everything, swaps, then reopens the index and reloads the vector provider. If the restore is refused, the previous index is reopened untouched. The restore is all-or-nothing across the index and the stores: every previous version is kept as `.old-*` until all swaps succeeded; if a swap fails, everything already swapped is moved back and `RestoreError` is raised. If a rollback itself fails, nothing is deleted and the error names the `.old-*` paths to recover by hand. The low-level `restore_index` keeps refusing a busy target.

**State store kinds.** `DirectoryStore` copies a directory of JSON files (lock and temporary files skipped). `SQLiteStore` copies a database with SQLite's online backup API, so it is consistent while a writer is active; never copy such a file with `cp`. `FileStore` copies one file. All can be passed to `backup_index(..., stores=[...])` and `restore_index(..., stores=[...])` without an application.

**Consistency hook.** After the files are fetched and verified, and before anything is replaced, each store's `verify_restored(index_dir, store_dir, manifest)` runs against the restored index (or the `check=` callable given to the store). The default does nothing; an exception refuses the whole restore and nothing is touched. EPIC 24's `enrichment.sqlite` (vector side store, outbox, resume state) will plug in as a `SQLiteStore` captured in the same backup, with a hook checking that no vector refers to a generation missing from the restored index.

**Secrets.** The archived `app/config.json` has every inline secret masked (`***`, also credentials inside URLs); `env:` and `keyring:` references are kept as references. The signing key is never archived.

**Manifest format.** Format 2 adds the `stores` and `config` sections. Format 1 backups stay readable and restorable.

## Retention

```python
from whoosh_modern.backup import apply_retention, list_backups

for m in list_backups(dest):          # oldest first
    print(m.backup_id, m.created_at)
deleted = apply_retention(dest, keep_last=3, keep_daily=7, keep_weekly=4)  # ids deleted
```

A backup is kept if it is among the `keep_last` newest, the newest of one of the `keep_daily` most recent days, or the newest of one of the `keep_weekly` most recent ISO weeks (UTC, from `created_at`). At least one rule is required. Deleting a backup removes its manifest first, then a mark-and-sweep garbage collection (`collect_garbage`) deletes the objects no remaining manifest references, under the destination lock.

A running backup writes its objects before its manifest, so for a while they are unreferenced. The sweep therefore only deletes objects older than `grace` seconds (one hour by default). Never run a backup longer than `grace` while a retention runs, or raise `grace`.

## Destinations

A destination implements the streaming `BackupDestination` protocol (`open_write`, `open_read`, `exists`, `list`, `delete`, `mtime`, `lock`). `LocalDestination` stores files under a directory.

### S3

`S3Destination(bucket, prefix="", client=None, **client_kwargs)` stores the archives in an S3 or S3-compatible bucket (`pip install whoosh-ng[s3]`; `boto3` is imported only when no `client` is given). A `backup.destination` of the form `s3://bucket/prefix` builds one, with credentials taken from the usual boto3 chain (environment, profile, role): they are never written to a manifest.

```python
from whoosh_modern.backup import S3Destination, backup_index

dest = S3Destination("my-bucket", "backups/prod", endpoint_url="http://minio:9000")
backup_index(ix, dest)
```

Writes are spooled to a temporary file and uploaded (multipart) only when the block succeeds, so a failed backup leaves no object and no manifest. Objects are content-addressed: an incremental backup uploads only new files. `lock()` is a best-effort `.lock` object created with a conditional put (`IfNoneMatch="*"`), considered stale after 60 s and not renewed; it needs a store supporting conditional writes (AWS S3, recent MinIO).

## Command line

`whoosh-ng-backup` (standard library only) wraps the functions above. `<dest>` is a directory or an `s3://bucket/prefix` URI.

```bash
whoosh-ng-backup create indexdir /backups
whoosh-ng-backup list /backups
whoosh-ng-backup verify <backup_id> /backups
whoosh-ng-backup restore <backup_id> /backups indexdir-restored
whoosh-ng-backup prune /backups --keep-last 7 --keep-daily 30 --keep-weekly 8
```

To sign and check archives, name an environment variable with `--hmac-key-env VAR` (before the subcommand). The key is never accepted as a literal on the command line. Exit codes: 0 success, 1 backup error (`BackupError`, missing variable), 2 usage error (including `prune` without any `--keep-*`).

## Admin routes

`create_admin_app(index, auth=..., backup_config=config.backup)` adds:

| Route | Action |
|---|---|
| `POST /admin/backups` | Back up the index (and the `backup.include` stores) |
| `GET /admin/backups` | List the complete backups |
| `POST /admin/backups/verify` | Verify the most recent backup |

Authentication is mandatory: without `auth`, these routes answer HTTP 403 even though the rest of the admin app stays open (and without `backup_config` they do not exist). The destination, the HMAC key and the lock settings come only from the `backup:` block, never from the request, so HTTP cannot read or write an arbitrary path. There is deliberately no restore route: a restore closes and reopens the index under the running app; use `SearchApplication.restore()` or the CLI.

:::warning Restored data stays trusted input
Never restore an archive you did not make, or whose HMAC you cannot check: the TOC and codecs are pickled. Restoring never enables `allow_legacy_pickle` for the embedding cache; a legacy pickled `.npz` in an archive is not loaded for you.
:::

## Benchmark

```bash
python benchmark/bench_backup.py 2000
```

Prints JSON: full backup, incremental backup after a small commit, snapshot (write-lock) time, verify and restore.

Results (2026-12-22, idle machine, 3 runs, 50,000 small synthetic documents: an `id` and a one-line `body`; snapshots use hard links). Median [min-max], seconds:

| Step | Time |
|---|---|
| Full backup | 0.1085 [0.1011-0.1152] |
| Incremental backup | 0.0492 [0.0423-0.0516] |
| Snapshot (upper bound of the write-lock hold) | 0.0088 [0.0081-0.0101] |
| Verify | 0.0291 [0.0278-0.0295] |
| Restore | 0.0324 [0.0313-0.0357] |

Raw data: `benchmark/results/bench_backup_2026-12-22.json`. Documents this small make the index small; larger documents will take longer.

## Errors

All derive from `BackupError`: `IndexLockedError`, `SnapshotError`, `IntegrityError`, `SignatureError`, `ManifestError`, `BackupNotFoundError`, `RestoreError`, `TargetBusyError`, `DestinationError`.
