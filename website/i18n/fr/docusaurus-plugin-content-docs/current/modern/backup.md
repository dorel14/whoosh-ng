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

Les fichiers sont stockés comme objets adressés par leur contenu, `objects/<2 hex>/<sha256>`, partagés entre sauvegardes. Viennent ensuite `<backup_id>/manifest.sig` (si signée) et `<backup_id>/manifest.json` en dernier : une sauvegarde sans manifeste est partielle et ne peut jamais être restaurée. Le manifeste (format 3) liste tous les fichiers de la sauvegarde, donc chaque sauvegarde est complète, mais un objet déjà présent dans la destination n'est pas renvoyé : une deuxième sauvegarde n'écrit que les nouveaux segments, le TOC et les fichiers d'état modifiés. Les formats 1 et 2 (un répertoire par sauvegarde) restent lisibles, vérifiables et restaurables.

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

## Sauvegarde de l'application

`SearchApplication.backup()` sauvegarde l'index **et** l'état applicatif sous un seul identifiant. L'index est figé d'abord, puis chaque magasin d'état, puis la configuration : un point de reprise peut donc être en avance sur l'index mais jamais en retard, et rejouer quelques lignes est idempotent (upsert).

```yaml
backup:
  destination: /var/backups/whoosh
  include:
    - {name: checkpoints, path: state/checkpoints}       # FileCheckpointStore
    - {name: datasets,    path: state/datasets}          # FileDatasetStore
    - {name: jobs,        path: state/jobs}              # FileJobStore
    - {name: enrichment,  path: state/enrichment.sqlite, kind: sqlite}
  include_embedding_cache: false      # true exige embedding_cache_path
  embedding_cache_path: cache/emb.npz
  hmac_key: env:WHOOSH_BACKUP_KEY     # référence env: / keyring: uniquement
  lock_timeout: 30
  staging_max_age: 3600
```

| Clé | Rôle |
|---|---|
| `destination` | Répertoire local qui reçoit les sauvegardes. |
| `include` | Magasins d'état : `name`, `path`, `kind` (`directory` par défaut, `sqlite`, `file`). |
| `include_embedding_cache` | Archive le cache d'embeddings. Désactivé par défaut (recalculable). |
| `hmac_key` | `env:VAR` ou `keyring:service/user`. Une clé en clair est refusée. |
| `staging_max_age` | Les répertoires `.bkp-staging-*` laissés par un snapshot interrompu, plus vieux que cette durée (secondes), sont supprimés au début d'une sauvegarde. |

```python
manifest = app.backup()                      # utilise le bloc backup:
app.restore(manifest.backup_id)              # ou None pour la dernière
```

`restore()` ferme les searchers ouverts (sous Windows, les fichiers ouverts bloquent l'échange), restaure dans un répertoire temporaire, vérifie tout, échange, puis rouvre l'index et recharge le fournisseur de vecteurs. Si la restauration est refusée, l'ancien index est rouvert intact. La restauration est tout ou rien sur l'index et les magasins : chaque version précédente est gardée en `.old-*` jusqu'à ce que tous les échanges aient réussi ; si l'un échoue, tout ce qui a été échangé est remis en place et `RestoreError` est levée. Si le retour arrière échoue aussi, rien n'est supprimé et l'erreur nomme les chemins `.old-*` à récupérer à la main. `restore_index`, de bas niveau, continue de refuser une cible occupée.

**Types de magasins.** `DirectoryStore` copie un répertoire de fichiers JSON (verrous et fichiers temporaires ignorés). `SQLiteStore` copie une base avec l'API de sauvegarde en ligne de SQLite : la copie est cohérente même si un writer est actif ; ne copiez jamais un tel fichier avec `cp`. `FileStore` copie un fichier. Tous se passent à `backup_index(..., stores=[...])` et `restore_index(..., stores=[...])` sans application.

**Hook de cohérence.** Une fois les fichiers récupérés et vérifiés, et avant tout remplacement, `verify_restored(index_dir, store_dir, manifest)` de chaque magasin s'exécute contre l'index restauré (ou le `check=` fourni au magasin). Par défaut il ne fait rien ; une exception refuse toute la restauration sans rien toucher. Le `enrichment.sqlite` de l'EPIC 24 (magasin latéral des vecteurs, outbox, états de reprise) s'y branchera comme un `SQLiteStore` capturé dans la même sauvegarde, avec un hook vérifiant qu'aucun vecteur ne renvoie à une génération absente de l'index restauré.

**Secrets.** Le `app/config.json` archivé masque tout secret en clair (`***`, y compris les identifiants dans les URL) ; les références `env:` et `keyring:` restent des références. La clé de signature n'est jamais archivée.

**Format du manifeste.** Le format 2 ajoute les sections `stores` et `config`. Les sauvegardes au format 1 restent lisibles et restaurables.

## Rétention

```python
from whoosh_modern.backup import apply_retention, list_backups

for m in list_backups(dest):          # de la plus ancienne à la plus récente
    print(m.backup_id, m.created_at)
deleted = apply_retention(dest, keep_last=3, keep_daily=7, keep_weekly=4)  # ids supprimés
```

Une sauvegarde est conservée si elle fait partie des `keep_last` plus récentes, ou si c'est la plus récente de l'un des `keep_daily` derniers jours, ou la plus récente de l'une des `keep_weekly` dernières semaines ISO (UTC, d'après `created_at`). Au moins une règle est obligatoire. Supprimer une sauvegarde retire d'abord son manifeste, puis un ramasse-miettes marque-et-balaie (`collect_garbage`) supprime, sous le verrou de la destination, les objets qu'aucun manifeste restant ne référence.

Une sauvegarde en cours écrit ses objets avant son manifeste : pendant ce temps ils ne sont référencés par personne. Le balayage ne supprime donc que les objets plus vieux que `grace` secondes (une heure par défaut). Ne lancez pas de rétention pendant une sauvegarde plus longue que `grace`, ou augmentez `grace`.

## Destinations

Une destination implémente le protocole à flux `BackupDestination` (`open_write`, `open_read`, `exists`, `list`, `delete`, `mtime`, `lock`). `LocalDestination` stocke des fichiers dans un répertoire.

### S3

`S3Destination(bucket, prefix="", client=None, **client_kwargs)` stocke les archives dans un bucket S3 ou compatible S3 (`pip install whoosh-ng[s3]` ; `boto3` n'est importé que si aucun `client` n'est fourni). Un `backup.destination` de la forme `s3://bucket/prefix` en construit une, avec les identifiants de la chaîne boto3 habituelle (environnement, profil, rôle) : ils ne sont jamais écrits dans un manifeste.

```python
from whoosh_modern.backup import S3Destination, backup_index

dest = S3Destination("my-bucket", "backups/prod", endpoint_url="http://minio:9000")
backup_index(ix, dest)
```

Les écritures passent par un fichier temporaire et ne sont envoyées (multipart) que si le bloc réussit : une sauvegarde en échec ne laisse ni objet ni manifeste. Les objets sont adressés par contenu : une sauvegarde incrémentale n'envoie que les nouveaux fichiers. `lock()` est un objet `.lock` au mieux, créé par écriture conditionnelle (`IfNoneMatch="*"`), périmé après 60 s et non renouvelé ; il exige un stockage gérant les écritures conditionnelles (AWS S3, MinIO récent).

## Ligne de commande

`whoosh-ng-backup` (bibliothèque standard uniquement) enveloppe les fonctions ci-dessus. `<dest>` est un répertoire ou une URI `s3://bucket/prefix`.

```bash
whoosh-ng-backup create indexdir /backups
whoosh-ng-backup list /backups
whoosh-ng-backup verify <backup_id> /backups
whoosh-ng-backup restore <backup_id> /backups indexdir-restored
whoosh-ng-backup prune /backups --keep-last 7 --keep-daily 30 --keep-weekly 8
```

Pour signer et vérifier les archives, nommez une variable d'environnement avec `--hmac-key-env VAR` (avant la sous-commande). La clé n'est jamais acceptée en clair sur la ligne de commande. Codes de sortie : 0 succès, 1 erreur de sauvegarde (`BackupError`, variable absente), 2 erreur d'usage (dont `prune` sans aucun `--keep-*`).

## Routes d'administration

`create_admin_app(index, auth=..., backup_config=config.backup)` ajoute :

| Route | Action |
|---|---|
| `POST /admin/backups` | Sauvegarde l'index (et les stores de `backup.include`) |
| `GET /admin/backups` | Liste les sauvegardes complètes |
| `POST /admin/backups/verify` | Vérifie la sauvegarde la plus récente |

L'authentification est obligatoire : sans `auth`, ces routes répondent HTTP 403 alors que le reste de l'admin reste ouvert (et sans `backup_config` elles n'existent pas). La destination, la clé HMAC et les délais viennent uniquement du bloc `backup:`, jamais de la requête : HTTP ne peut ni lire ni écrire un chemin arbitraire. Il n'y a volontairement pas de route de restauration : restaurer ferme puis rouvre l'index de l'application en marche ; utilisez `SearchApplication.restore()` ou la CLI.

:::warning Les données restaurées restent une entrée de confiance
Ne restaurez jamais une archive que vous n'avez pas créée, ou dont vous ne pouvez pas vérifier le HMAC : le TOC et les codecs sont picklés. La restauration n'active jamais `allow_legacy_pickle` pour le cache d'embeddings ; un `.npz` picklé hérité contenu dans une archive n'est pas chargé pour vous.
:::

## Benchmark

```bash
python benchmark/bench_backup.py 2000
```

Affiche du JSON : sauvegarde complète, sauvegarde incrémentale après un petit commit, durée du snapshot (verrou d'écriture), vérification et restauration.

Résultats (22/12/2026, machine au repos, 3 passes, 50 000 petits documents synthétiques : un `id` et un `body` d'une ligne ; les snapshots utilisent des liens physiques). Médiane [min-max], en secondes :

| Étape | Durée |
|---|---|
| Sauvegarde complète | 0,1085 [0,1011-0,1152] |
| Sauvegarde incrémentale | 0,0492 [0,0423-0,0516] |
| Snapshot (borne haute de la tenue du verrou d'écriture) | 0,0088 [0,0081-0,0101] |
| Vérification | 0,0291 [0,0278-0,0295] |
| Restauration | 0,0324 [0,0313-0,0357] |

Données brutes : `benchmark/results/bench_backup_2026-12-22.json`. Des documents aussi petits donnent un index petit ; des documents plus gros prendront plus de temps.

## Erreurs

Toutes dérivent de `BackupError` : `IndexLockedError`, `SnapshotError`, `IntegrityError`, `SignatureError`, `ManifestError`, `BackupNotFoundError`, `RestoreError`, `TargetBusyError`, `DestinationError`.
