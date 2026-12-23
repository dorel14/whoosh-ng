---
title: "Enrichissement asynchrone"
sidebar_position: 62
---

# Enrichissement asynchrone

> **Module :** `whoosh_modern.enrichment`

> **Aperçu : magasins de base uniquement, pipeline dans les sprints suivants.**
> Cette page couvre le modèle de jobs, l'outbox SQLite, le magasin de vecteurs
> annexe et les dispatchers. Il n'existe pas encore de worker ni de broker.

L'enrichissement (embeddings denses ou creux, classification...) est lent. Un
document doit être cherchable dès son indexation, puis enrichi plus tard par
des workers. Tout est en bibliothèque standard (`sqlite3`).

## Un seul fichier : `enrichment.sqlite`

`SqliteEnrichmentStore` (outbox) et `SqliteVectorStore` (vecteurs) partagent
un fichier SQLite, donc une seule sauvegarde capture les deux. Utilisez
`whoosh_modern.backup.SQLiteStore("enrichment", store.path)` pour le
sauvegarder dans le même snapshot que l'index.

```python
from whoosh_modern.enrichment import (
    JobIdempotencyKey, SqliteEnrichmentStore, SqliteVectorStore,
)

outbox = SqliteEnrichmentStore("enrichment.sqlite")
vectors = SqliteVectorStore("enrichment.sqlite")

key = JobIdempotencyKey("products", "doc-1", generation=1, kind="dense")
outbox.enqueue(key, content_hash="abc")        # avant le commit de l'index
outbox.reconcile(lambda index, doc: lookup_hash(index, doc))  # après crash ou commit

(task,) = outbox.claim("worker-1", lease_seconds=60)
vectors.put("products", "doc-1", "dense", 1, "bge-base", [0.1, 0.2])
outbox.complete(task.job_id, "worker-1")
```

## États d'un job

`pending_commit -> ready -> leased -> done`, avec `failed` (`retry()` explicite
vers `ready`), `discarded` et `cancelled`. Toute autre transition lève
`IllegalTransitionError`. Un bail expiré remet le job en `ready` (au prochain
`claim`), et le `complete()` du worker périmé renvoie `False`.

## Réconciliation

Une entrée `pending_commit` est confrontée à l'index grâce au `content_hash`
du contenu réellement indexé : document absent, l'entrée est supprimée ; hash
égal, `ready` ; hash différent (mise à jour enregistrée, crash avant commit),
`discarded`. Le hash doit être stocké dans l'index (champ stocké) ou
recalculable depuis les champs stockés. Une suppression écrit une tombstone et
incrémente une génération de suppression ; les jobs ouverts du document sont
annulés et un worker qui termine plus tard ne peut pas conclure.

## Magasin de vecteurs et rafraîchissement incrémental

Chaque put et chaque delete reçoit un `seq` monotone. Les suppressions restent
sous forme de tombstones : un lecteur avec un watermark appelle
`iter_changes(since_seq)` et reçoit modifications et suppressions. Un put de
génération plus ancienne, ou non supérieure à celle d'une tombstone, est
refusé. Les dimensions sont validées par index, type et modèle.

Après une restauration, `find_orphans(generation_exists)` liste les vecteurs
qui renvoient à une génération absente de l'index ; `generation_exists(index_id, doc_id, kind, generation)`
indique si elle existe (à utiliser dans le hook
`check` de `SQLiteStore`).

## Dispatchers

`NoOpDispatcher` n'accepte rien. `LocalDispatcher(handler)` exécute le handler
dans la tâche appelante (déterministe, pour les tests). Les deux respectent le
protocole `EnrichmentDispatcher`.

## Embedding par lots

`EmbeddingProvider.embed_batch(texts)` est additif ; le défaut boucle sur
`embed`. Pour les providers qui ne définissent que `embed`, utilisez
`whoosh_modern.embeddings.protocol.embed_batch(provider, texts)`.

## Writer d'indexation enrichi

`EnrichingBatchWriter` enveloppe `BatchIndexWriter` (même comportement, la
recherche lexicale est disponible dès le commit) et enregistre les intentions
de l'outbox. Aucun embedding n'est calculé dans le chemin d'écriture.

```python
from whoosh_modern.enrichment import EnrichingBatchWriter, SqliteEnrichmentStore

outbox = SqliteEnrichmentStore("enrichment.sqlite")
with EnrichingBatchWriter(index, outbox, index_id="products", fields=["body"]) as w:
    w.add_batch(docs)          # intentions pending_commit, puis documents
# commit -> reconcile -> jobs ready -> dispatcher (optionnel) notifié
```

Le schéma doit déclarer un champ stocké `enr_hash` (`fields.STORED()`, nom
réglable avec `hash_field`) : il contient le SHA-256 des champs à enrichir
(`content_hash`) du texte réellement indexé, que `reconcile` compare. Les
intentions sont écrites en une transaction par lot, avant les documents ;
`apply_changes` n'enregistre que l'état final de chaque identifiant.

- **Commit** (`commit()`/`close()`) : réconciliation, puis notification du
  dispatcher pour les documents `ready`. Une erreur du dispatcher est
  journalisée, jamais levée.
- **Suppressions** : tombstone et génération de suppression écrits après le
  commit. `delete_by_term`/`delete_by_query` ne sont pas proposés (ils ne
  nomment pas d'identifiants).
- **Échec / `cancel()`** : rien n'est tombstoné ; les intentions restent
  `pending_commit` et la prochaine réconciliation les supprime (document absent)
  ou les écarte (hash différent). Rien ne devient `ready` sans commit.
  Le writer ne réconcilie que les entrées de son propre `index_id` : plusieurs
  index peuvent partager une même outbox.

`SyncManager(..., writer_factory=lambda index, id_field: EnrichingBatchWriter(...))`
permet aux synchronisations de datasets de l'utiliser ; le défaut est inchangé.

## Runner et rafraîchissement des vecteurs

`EnrichmentRunner` transforme les jobs `ready` en vecteurs, de façon synchrone et sans courtier :

```python
runner = EnrichmentRunner(index, outbox, vectors, provider, index_id="products", fields=["body"])
runner.run_until_idle()          # ou run_once() ; LocalDispatcher(runner) le lance après chaque commit
```

Chaque tour réclame un lot par bail, lit le texte dans les champs stockés de
l'index, appelle `embed_batch` (un fournisseur qui n'a que `embed` est appelé en
boucle), vérifie les dimensions et écrit via `SqliteVectorStore.put`, gardé par
la génération du job, puis termine le job.

- **Job périmé** : si le `enr_hash` stocké diffère du `content_hash` du job, le
  document a été mis à jour entre-temps ; le job passe `discarded` sans écrire de vecteur.
- **Échec** : une erreur d'embedding remet le job `ready` (la tentative est
  journalisée) jusqu'à `max_attempts`, puis il passe `failed`. Une dimension
  incorrecte ou un document absent échoue immédiatement.
- **Suppressions** : une pierre tombale de vecteur est écrite pour chaque document supprimé.
- **Bail** : le bail d'un worker planté expire ; un autre runner reprend le job.

Les documents sont cherchables en lexical dès le commit. Les vecteurs arrivent
dans le fournisseur de vecteurs par `SearchApplication.refresh_vectors()` :

```python
app = SearchApplication(..., vector_provider=provider, vector_store=vectors,
                        enrichment_index_id="products", vector_refresh_interval=30.0)
app.refresh_vectors()            # incrémental, depuis le watermark (seq) de cette instance
app.refresh_vectors(force=True)  # recharge tout
```

Les événements de modification et de suppression sont appliqués depuis le
watermark propre à l'instance : plusieurs applications peuvent lire un même
magasin. `vector_refresh_interval` (défaut `None`, désactivé) démarre un thread
daemon, arrêté par `close()`. `build()` et `restore()` forcent un rafraîchissement.

## Taskiq et taskiq-flow

Optionnel : un broker Taskiq peut livrer « du travail est prêt » et exécuter le
job dans un processus worker. L'outbox SQLite reste la source de vérité (baux,
générations, tombstones, retries) ; Taskiq ne la remplace jamais. Le cœur
n'importe rien de Taskiq : l'intégration vit dans
`whoosh_modern.integrations.taskiq` et lève une `ImportError` qui nomme l'extra
quand le paquet manque.

```bash
pip install "whoosh-ng[enrichment-taskiq]"   # taskiq
pip install "whoosh-ng[enrichment-flow]"     # + taskiq-flow
pip install taskiq-redis                     # broker d'exemple, au choix
```

`taskiq-redis` exige `redis>=8`, alors que l'extra `redis` de whoosh-NG autorise
`>=5,<9` : n'installez les deux qu'avec `redis>=8`.

Module worker (n'importe quel broker ; Redis n'est qu'un exemple) :

```python
from taskiq import InMemoryBroker              # tests / un seul processus
# from taskiq_redis import ListQueueBroker     # exemple de production
from whoosh_modern.integrations.taskiq import make_enrichment_task

broker = InMemoryBroker()                      # ListQueueBroker("redis://localhost:6379")
runner = EnrichmentRunner(index, outbox, vectors, provider, index_id="ix", fields=["body"])
make_enrichment_task(broker, runner)           # enregistre "whoosh_ng.enrichment.run"
```

```bash
taskiq worker mon_module:broker
```

Côté producteur, dans le processus d'indexation (le broker doit avoir fait
`await broker.startup()`) :

```python
from whoosh_modern.integrations.taskiq import TaskiqDispatcher

writer = EnrichingBatchWriter(index, outbox, index_id="ix", fields=["body"],
                              dispatcher=TaskiqDispatcher(broker))
```

Le message ne contient que `index_id`, les ids de documents, `kind` et
`request_id` : jamais de texte ni de vecteurs. Le producteur n'importe pas le
code du worker.

`make_enrichment_pipeline(broker, runner)` (module
`whoosh_modern.integrations.taskiq.flow`) construit un `Pipeline` taskiq-flow
linéaire `load -> process -> status` et ajoute `PipelineMiddleware` au broker.
`load` prend un bail sur un lot et transmet les ids de jobs, `process` prépare,
embarque, valide et persiste avec le runner, `status` renvoie les compteurs.
Lancement : `await pipeline.kiq()`.

Garanties :

- Livraison au moins une fois. Un message en double ou tardif ne réclame rien :
  un job déjà sous bail, terminé, écarté (génération périmée) ou annulé est sans
  effet.
- Un embedding en échec repasse par le retry de l'outbox (`READY`, puis `FAILED`
  après `max_attempts`) ; les baux perdus expirent et sont repris.
- Si le broker est indisponible au commit, le commit réussit quand même et les
  jobs restent dans l'outbox pour la prochaine exécution.

## Dense et sparse en parallèle (ENR-5)

Un document a des canaux indépendants : `dense` (embedding) et `sparse` (`{terme: poids}` d'un `SparseEncoder` de `whoosh_modern.sparse`). Demandez les deux avec `EnrichingBatchWriter(..., kinds=("dense", "sparse"))`. `SparseEnrichmentRunner` traite le type `sparse` et écrit dans `SqliteSparseStore` (même fichier, table propre) ; `EnrichmentRunner(kind=...)` ne réclame que les jobs de son type. Baux, reprises, backoff, rejet des générations obsolètes et tombstones fonctionnent comme pour le dense. Un vecteur sparse (ou dense) manquant ou en échec ne cache jamais le document de la recherche lexicale.

```python
from whoosh_modern.enrichment import SparseEnrichmentRunner, SqliteSparseStore
from whoosh_modern.integrations.taskiq.flow import make_dense_sparse_pipeline

sparse = SparseEnrichmentRunner(index, outbox, SqliteSparseStore(db), encoder,
                                index_id="ix", fields=["body"], owner="sparse-1")
pipeline = make_dense_sparse_pipeline(
    broker, dense_runner, sparse,
    max_parallel_batches={"dense": 2, "sparse": 1},
)
result = await pipeline.kiq_dataflow()   # result["status"]
```

Le DAG (extra `enrichment-flow`) est : `load` (bail d'un lot par type), puis `dense` et `sparse` en parallèle, puis `status` (fan-in). Une branche qui lève une exception est signalée par `{"error": ...}` et n'arrête pas l'autre. `max_parallel_batches` est une limite par type et par processus : les lots en trop attendent, aucun n'est perdu.

Les pipelines sont enregistrés par nom et version (`register_pipeline`, `build_pipeline`). La version figure dans les noms de tâches (`whoosh_ng.enrichment.dag.<nom>.v<version>.<étape>`) et dans `status` ; enregistrez une nouvelle version plutôt que de modifier une existante.

## Profils par source (ENR-6)

Un `EnrichmentProfile` déclare, pour une source, les types enrichis, le modèle, les champs et la taille de lot. `nom@version` est écrit dans la colonne `profile_version` de l'outbox et l'identifiant de modèle de chaque type dans `model_revision` : les jobs en file restent reproductibles. Les profils se chargent depuis la section `enrichment:` de la configuration, indexés par nom de source (`WhooshNGConfig.enrichment`) ; la section est validée mais `ConfigEngine.build()` ne la câble pas, on passe le profil au writer ou à la synchronisation soi-même. Les clés inconnues, `fields` vide, `batch_size < 1` et un `name` contenant `@` sont rejetés. `fields` est partagé par tous les types (un seul hash de contenu par document).

```yaml
enrichment:
  shop:                       # e-commerce : dense + sparse
    version: 1
    fields: [title, description]
    dense:  {model: multilingual-e5-small, batch_size: 32}
    sparse: {model: splade-v3-distil}
  docs:                       # documentation : dense + sparse, lots plus grands
    version: 1
    fields: [title, body]
    dense:  {model: bge-m3, batch_size: 64}
    sparse: {model: bge-m3-sparse, batch_size: 64}
  logs:                       # logs : sélectif, dense seul
    version: 1
    fields: [message]
    dense:  {model: multilingual-e5-small}
```

Ce sont des exemples, pas des valeurs par défaut : sans section `enrichment:`, rien n'est enrichi.

```python
from whoosh_modern.config.models import WhooshNGConfig
from whoosh_modern.enrichment import profile_writer_factory, reenrich

profile = WhooshNGConfig.model_validate(cfg).enrichment["shop"]

# Enrichissement incrémental : ajouts, mises à jour et suppressions synchronisés alimentent l'outbox.
sync = SyncManager(datasets, index, jobs, checkpoints,
                   writer_factory=profile_writer_factory(outbox, profile, index_id="ix"))

# Après changement d'un modèle ou incrément de `version` : un appel, sans réindexation lexicale.
reenrich(outbox, "ix", profile, batch=1000)   # renvoie le nombre de jobs créés
```

`reenrich` appelle `SqliteEnrichmentStore.reprocess` pour chaque type activé (ou seulement `kind=`), `batch` documents à la fois, jusqu'à épuisement. Un document dont le dernier job `DONE` porte un autre modèle ou un autre `profile_version` reçoit un job à la génération suivante : un résultat calculé sous l'ancienne génération est rejeté comme périmé. L'appel est idempotent et reprenable. Limites : seuls les documents `DONE` sont remis en file (un job déjà en file garde son profil), et `EnrichingBatchWriter` accepte aussi `model_revision` sous forme de dictionnaire `{type: révision}`.

## Fiabilité

**Catégories d'erreurs.** `EnrichmentRunner` classe chaque erreur du fournisseur
ou du store avec `is_retryable(exc) -> bool` (par défaut `default_is_retryable`) :

| Catégorie | Exemples | Résultat |
|---|---|---|
| Permanente | `PermanentEnrichmentError`, `ValueError` (entrée invalide, dimensions incohérentes), `TypeError`, `KeyError` | `FAILED` immédiat, erreur stockée dans `last_error` |
| Transitoire | `TimeoutError`, `OSError`, SQLite occupé ou verrouillé, `TransientEnrichmentError`, erreurs inconnues | de nouveau `READY` avec un backoff, `FAILED` après `max_attempts` |

Un lot rejeté par une erreur permanente est ré-encodé document par document :
un document invalide ne fait pas échouer ses voisins.

**Backoff.** Le délai après la tentative `n` vaut `min(backoff_max, backoff_base * 2**(n-1))`,
réduit d'une fraction aléatoire `jitter` (défauts 1 s, 300 s, 0,5). Le job reste
non réclamable jusqu'à son heure `not_before`. `backoff_base=0` supprime l'attente.

**Jobs empoisonnés et remise en file.** Après `max_attempts`, un job passe en
`FAILED` avec sa dernière erreur, y compris un job dont le worker plante à chaque
fois (un bail expiré compte comme une tentative). Listez les jobs morts avec
`store.list_by_status(JobStatus.FAILED)` et remettez-les en file avec
`store.requeue_failed("ix")` (ou `job_ids=[...]`) ; le budget de tentatives
repart à zéro sauf `reset_attempts=False`.

**Changement de modèle.** `store.reprocess("ix", "model-v2", limit=1000)` crée un
nouveau job `READY` (même hash de contenu, génération suivante) pour chaque
document dont le dernier job terminé utilisait un autre `model_revision`, sans
toucher à l'index. Lancez un runner avec `model_id="model-v2"` : ses vecteurs
remplacent les anciens. L'appel est idempotent ; répétez-le jusqu'à ce qu'il
renvoie 0 pour reprendre un traitement par lots.

**Migration du schéma.** `enrichment.sqlite` est versionné par `PRAGMA user_version`.
Un ancien fichier est mis à niveau à l'ouverture (colonne `not_before`).

## Statut, pause et métriques (ENR-7)

`store.status(index_id=None)` renvoie un `QueueStatus` par index et par kind :
`counts` par état, `depth` (jobs `ready`), `oldest_ready_age` (âge du backlog en
secondes), `failed`, `progress` (`done / total`), `paused` et les dernières `errors`.
`status.report()` donne le `JobReport(type, target, state, progress, errors)`
générique (`state` : `idle`, `running`, `paused`, `failed`) que les autres clients
de jobs (sync, sauvegarde) peuvent publier sous la même forme.

```python
store.pause("ix")              # ou store.pause("ix", "sparse")
store.enqueue(key, "hash")     # toujours accepté : rien n'est perdu
store.resume("ix")             # lève toutes les pauses de l'index
```

La pause est stockée dans `enrichment.sqlite`. Les runners ne prennent plus de job
d'une file en pause ; les jobs déjà loués se terminent normalement.

**Métriques.** `EnrichmentRunner(..., metrics=EnrichmentMetrics(registry))` met à jour,
par `index` et `kind` : `whoosh_enrichment_requests_total`, `_completed_total`,
`_failed_total`, `_retries_total`, `_stale_total`, `whoosh_enrichment_queue_depth`,
`whoosh_enrichment_processing_seconds` et `whoosh_enrichment_batch_size`. Sans
`prometheus_client` (`pip install whoosh-ng[metrics]`), l'objet ne fait rien.

**HTTP.** `create_app(index, enrichment=store, auth=...)` monte, derrière `auth`,
sous `{prefix}/enrichment` :

| Route | Résultat |
|---|---|
| `GET /status?index_id=` | `{"queues": [QueueStatus...], "jobs": [JobReport...]}` |
| `POST /pause?index_id=&kind=` | `{"index_id", "kind", "paused": true}` |
| `POST /resume?index_id=&kind=` | `{"index_id", "kind", "paused": false}` |
| `POST /retry-failed?index_id=` | `{"index_id", "requeued": n}` |

Sans `enrichment=`, les routes n'existent pas (404).

## Sauvegarde

`enrichment.sqlite` (vecteurs, outbox, états de reprise) fait partie de la
sauvegarde : quand `vector_store` est défini, `app.backup()` le capture dans le
même snapshot que l'index (une entrée `backup.include` de même chemin est
prioritaire ; utilisez `enrichment_state_store(path, index_id=..., id_field=...)`
avec `backup_index`). À la restauration, un contrôle refuse la restauration avec
une erreur explicite si un vecteur vivant référence un document absent de
l'index restauré ou une génération que l'outbox n'a jamais enregistrée.

`benchmark/enrichment_bench.py` compare lexical seul (A), embedding synchrone
avec un faux fournisseur (B), outbox sans worker (C) et outbox avec un thread
worker saturé (D). Au moins 3 passages, médiane et dispersion, sortie JSON.

## Performance de référence

L'outbox a un coût sur le chemin d'écriture. `benchmark/enrichment_bench.py` le mesure (20 000 documents, 3 exécutions, médianes, machine au repos, 22/12/2026) :

| Scénario | Documents/s |
|---|---|
| A. Indexation lexicale seule (`BatchIndexWriter`) | 11 194 |
| C. Outbox + indexation lexicale, sans worker (`EnrichingBatchWriter`) | 7 576 |
| D. Outbox avec un runner qui interroge la file en même temps | 4 710 |

Écrire via l'outbox est environ 32 % plus lent que l'indexation lexicale seule. L'objectif préliminaire de la RFC était de 5 %.

Ces 32 % sont une **baseline provisoire ENR-1**, pas un objectif de performance atteint. Ils paient les garanties que la conception conserve :

- chaque job est écrit de façon durable dans SQLite ;
- l'indexation lexicale n'attend pas les workers d'enrichissement ;
- l'enrichissement reste asynchrone, idempotent, et survit à un crash.

### Profilage (ENR-PERF, machine au repos, 23/12/2026)

Où part le coût, pour 20 000 documents en un seul commit (médianes de 5 exécutions, points de débit perdus par rapport à l'indexation lexicale seule) :

| Étape | Coût |
|---|---|
| Hachage du contenu (calculé, puis stocké dans l'index) | 7,6 points |
| Intentions dans l'outbox (une transaction SQLite par lot) | environ 12 points |
| Réconciliation après commit (lecture du hachage dans l'index, mise à jour du statut) | environ 13 points |

Ce qui ne compte pas :

- **Les synchronisations disque.** `PRAGMA synchronous=NORMAL` ne gagne rien de mesurable : l'outbox garde la durabilité complète par défaut.
- **Les index SQL de l'outbox.** Les supprimer gagne moins de 3 %, dans le bruit de mesure.

Ce qui change le chiffre :

- **La taille du corpus.** 53 % à 2 000 documents (les coûts fixes dominent), 38 % à 10 000, 37 % à 50 000.
- **Un index sur disque.** 29 % face à un index lexical sur disque, au lieu de 32 % face à un index en RAM.
- **La taille des commits.** Chaque commit paie environ 40 ms de coût fixe sur un index de 100 000 documents (deux transactions SQLite et l'ouverture d'un searcher). Des commits de 100 documents perdent 60 à 70 % ; des commits de 1 000 documents ou plus perdent environ 45 à 55 %.
- **Les workers.** Un worker dans un processus séparé (le déploiement Taskiq) fait passer le coût de 45 % à 57 % (20 commits de 1 000 documents). Un worker en thread dans le même processus coûte davantage, car il se dispute le GIL.

La réconciliation retrouve désormais chaque document avec `searcher.document_number` au lieu de `searcher.document` (2,7 fois plus rapide), et ne parcourt tous les champs stockés que si le lot représente au moins un tiers de l'index. Sur un index de 100 000 documents, la réconciliation passe de 154 à 107 ms pour 1 000 documents, et de 1 156 à 729 ms pour 10 000.

**Débit du runner.** Le profilage a aussi trouvé un vrai goulet côté worker : le runner ouvrait deux transactions SQLite par document (écrire le vecteur, marquer le job terminé), environ 11 ms chacune, ce qui le plafonnait vers 50 documents par seconde quel que soit le modèle. Un lot est désormais une seule transaction (`shared_transaction`) : chaque appel au store y devient un savepoint, donc un document en échec est toujours annulé seul, et un crash annule tout le lot, dont les jobs loués sont ensuite repris. Un vecteur et sa marque `done` sont maintenant écrits de façon atomique. `process_ids` (le chemin des pipelines) lit aussi ses jobs en une seule transaction. Avec un embedder factice à 0,2 ms par texte (640 jobs, 5 exécutions) :

| Worker | Avant | Après |
|---|---|---|
| Runner interne, dense | 51 jobs/s | 1 314 jobs/s |
| Runners internes, dense puis sparse | 36 jobs/s | 1 327 jobs/s |
| Pipeline linéaire taskiq-flow (`InMemoryBroker`) | 39 jobs/s | 280 jobs/s |
| DAG taskiq-flow, dense ∥ sparse (`InMemoryBroker`) | 47 jobs/s | 185 jobs/s |

Les chiffres taskiq-flow attendent le résultat de chaque pipeline (`wait_result` interroge toutes les 0,2 s) : ils surestiment le coût d'orchestration, que des workers qui n'attendent pas de résultat ne paient pas. Les deux branches du DAG se relaient aussi sur le verrou d'écriture SQLite : avec un embedder peu coûteux, dense ∥ sparse ne gagne rien sur les deux runners en séquence ; le DAG devient utile quand les modèles sont lents.

**Verdict.** Aucune étape ne domine : le coût est un travail par document qui paie les garanties (hachage, intention durable, vérification dans l'index). L'architecture ne change pas. Pour limiter le coût, faites des commits d'au moins 1 000 documents et lancez les workers dans des processus séparés.
