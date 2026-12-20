---
title: "Sauvegarde et restauration d'index"
sidebar_position: 270
---

# Sauvegarde et restauration d'index

`whoosh_modern.backup` prend un instantané cohérent d'un index en service, le stocke avec un manifeste SHA-256, et le restaure de façon atomique. Seul l'index est couvert ici ; l'état applicatif (points de reprise, jeux de données) viendra dans une version ultérieure.

:::warning Les archives sont une entrée de confiance
Un index contient des schémas et des codecs sérialisés avec pickle. Restaurer une archive d'origine inconnue peut exécuter du code arbitraire. Ne restaurez que vos propres archives, et signez-les avec une clé HMAC (ci-dessous) quand elles transitent par un support que vous ne maîtrisez pas.
:::

## Sauvegarder

```python
from whoosh.index import open_dir
from whoosh_modern.backup import LocalDestination, backup_index

ix = open_dir("indexdir")
dest = LocalDestination("/backups/search")
manifest = backup_index(ix, dest, hmac_key=b"mon-secret")  # hmac_key est facultatif
print(manifest.backup_id, manifest.generation, len(manifest.files))
```

`backup_index` accepte aussi le répertoire de l'index (`backup_index("indexdir", dest)` ; passez `indexname=` si ce n'est pas `MAIN`).

Comment l'instantané reste cohérent pendant que des écrivains valident : le verrou d'écriture de l'index est tenu quelques millisecondes, la dernière génération de TOC et les fichiers exacts qu'elle référence sont liés (liens physiques) dans un répertoire de travail caché, puis le verrou est relâché. Les fichiers sont hachés et envoyés depuis ces liens, qui survivent au nettoyage de Whoosh après commit. Les lecteurs ne sont jamais bloqués. Si les liens physiques sont impossibles (FAT, partage réseau, autre volume), les fichiers sont copiés verrou tenu, donc les écrivains attendent plus longtemps. Si un écrivain garde le verrou au-delà de `lock_timeout` (30 s par défaut), `IndexLockedError` est levée.

L'archive est `<backup_id>/index/<fichiers>`, puis `manifest.sig` (si signée), puis `manifest.json` en dernier : une sauvegarde sans manifeste est partielle et ne peut jamais être restaurée.

## Vérifier et restaurer

```python
from whoosh_modern.backup import restore_index, verify_backup

verify_backup(dest, manifest.backup_id, hmac_key=b"mon-secret")
restore_index(dest, manifest.backup_id, "indexdir-restaure", hmac_key=b"mon-secret")
```

Passez `None` comme `backup_id` pour la dernière sauvegarde complète. La restauration copie dans un répertoire temporaire à côté de la cible, vérifie chaque taille et SHA-256 (et le HMAC), lit le TOC avec le désérialiseur à liste blanche de Whoosh, valide chaque segment, puis échange les répertoires. En cas d'échec, la cible n'est pas touchée.

Règles pour le répertoire cible :

- Il ne doit pas exister, être vide, ou contenir l'index à remplacer ; tout autre répertoire est refusé.
- Il est remplacé en entier. Fermez d'abord tous les lecteurs et écrivains. Un index verrouillé, ou (sous Windows) des fichiers ouverts, lève `TargetBusyError` et laisse la cible intacte.

## Destinations

Une destination implémente le protocole à flux `BackupDestination` (`open_write`, `open_read`, `exists`, `list`, `delete`). `LocalDestination` stocke des fichiers dans un répertoire ; des adaptateurs distants sont prévus.

## Erreurs

Toutes dérivent de `BackupError` : `IndexLockedError`, `SnapshotError`, `IntegrityError`, `SignatureError`, `ManifestError`, `BackupNotFoundError`, `RestoreError`, `TargetBusyError`, `DestinationError`.
