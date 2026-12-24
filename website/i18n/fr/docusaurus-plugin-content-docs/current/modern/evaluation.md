---
title: "Évaluation de la pertinence"
sidebar_position: 62
---

# Évaluation de la pertinence

Mesurez la qualité d'une recherche au lieu de la deviner. Donnez à `evaluate()` une fonction de recherche, des requêtes et des jugements de pertinence (quels documents répondent à chaque requête). Elle renvoie precision, recall, MRR, MAP et nDCG, ainsi que la latence de recherche. `compare()` exécute plusieurs systèmes sur les mêmes requêtes, par exemple BM25, hybride et hybride avec reranker. Utilisez-la avant et après un changement d'analyseur, de poids de fusion ou de reranker.

> **Module :** `whoosh_modern.evaluation`

Le module n'a aucune dépendance optionnelle. La fonction de recherche est la vôtre : le module l'appelle avec un texte de requête et lit les identifiants de documents renvoyés.

## Métriques

`k` coupe chaque classement. Un document est pertinent quand sa note est supérieure à 0. Les identifiants répétés dans un classement ne comptent qu'une fois (une répétition ne rapporte rien). Les identifiants sont comparés comme du texte.

| Métrique | Définition |
|---|---|
| `precision` | Documents pertinents dans les `k` premiers, divisés par `k`. |
| `recall` | Documents pertinents dans les `k` premiers, divisés par tous les documents pertinents de la requête. |
| `mrr` | Rang réciproque (`1 / rang`, rang compté à partir de 1) du premier document pertinent dans les `k` premiers ; 0.0 s'il n'y en a aucun. |
| `map` | Précision moyenne sur les `k` premiers : somme des précisions à chaque rang pertinent, divisée par `min(k, nombre de documents pertinents)`. |
| `ndcg` | Gain cumulé actualisé normalisé avec pertinence graduée : gain `2**note - 1`, décote `log2(rang + 1)`, divisé par le DCG du classement idéal. |

Chaque métrique existe aussi comme fonction prenant `(ranked, judgment, k=10)` : `precision_at_k`, `recall_at_k`, `reciprocal_rank`, `average_precision`, `ndcg_at_k`. Elles lèvent `ValueError` si `k` est inférieur à 1. `recall`, `map` et `ndcg` renvoient 0.0 quand rien n'est pertinent. Le tuple `METRICS` liste les noms dans l'ordre du rapport : `precision`, `recall`, `mrr`, `map`, `ndcg`.

Un jugement est soit une collection d'identifiants pertinents (note 1 chacun), soit un mapping id -> note. Les notes ne comptent que pour `ndcg` ; les autres métriques testent seulement « note supérieure à 0 ».

## API

| Nom | Comportement |
|---|---|
| `evaluate(search, queries, judgments, *, k=10)` | Exécute `search(text)` sur chaque requête jugée. `queries` associe id de requête -> texte, `judgments` associe id de requête -> jugement. Renvoie un `EvaluationReport`. Les requêtes sans jugement, ou sans document pertinent, ne sont pas exécutées et sont listées dans `skipped`. |
| `compare(systems, queries, judgments, *, k=10)` | `systems` associe nom -> fonction de recherche. Renvoie nom -> `EvaluationReport`, dans l'ordre de `systems`. |
| `format_comparison(reports)` | Tableau texte, une ligne par système : les cinq métriques moyennes, puis la latence moyenne et p95 en ms. |
| `load_qrels(path)` | Lit un fichier qrels TREC en id de requête -> id de document -> note. |
| `load_queries(path)` | Lit des requêtes en id de requête -> texte : un fichier `.jsonl` est au format BEIR (`_id`, `text`), tout autre fichier est un TSV `id<TAB>texte`. Les lignes vides sont ignorées ; une ligne mal formée lève `ValueError` avec son numéro de ligne. |
| `paired_comparison(a, b, metric="ndcg", *, samples=1000, seed=0, confidence=0.95)` | Compare deux rapports requête par requête, voir plus bas. |

### EvaluationReport

| Membre | Comportement |
|---|---|
| `k` | Le seuil `k` utilisé. |
| `queries` | Liste de `QueryResult` (`query_id`, `ranked`, `metrics`, `latency_ms`), dans l'ordre des requêtes. |
| `skipped` | Identifiants des requêtes sans document pertinent. |
| `means` | Nom de métrique -> moyenne sur les requêtes évaluées (0.0 s'il n'y en a pas). |
| `latency` | Temps de recherche `mean`, `p50`, `p95` et `max` en millisecondes (percentiles par interpolation linéaire). |
| `to_dict()` | Données simples (`k`, `means`, `latency`, `skipped`, `queries`), prêtes pour `json.dumps`. |
| `EvaluationReport.from_dict(data)` | Méthode de classe, inverse exact de `to_dict()` (`means` et `latency` sont dérivés et ignorés). |
| `str(report)` | Métriques moyennes sur une ligne, latence sur la suivante. |

## Progression

`evaluate(..., progress=callback)` appelle `callback(done, total)` après chaque requête, y compris celles ignorées (`total` vaut `len(queries)`). Utile pour une barre de progression.

## Comparaison appariée

`paired_comparison(a, b, metric="ndcg")` indique si le rapport `b` bat vraiment le rapport `a`, ou seulement par hasard. Sur les requêtes évaluées dans les deux rapports, elle renvoie un `PairedComparison` figé : `metric`, `queries` (nombre de requêtes communes), `mean_delta` (moyenne de `b - a`), `ci_low` / `ci_high` (intervalle bootstrap par percentiles de cette moyenne), `p_value` (test de randomisation apparié bilatéral : les signes des écarts sont inversés au hasard, `p = (extrêmes + 1) / (samples + 1)`), `wins`, `ties`, `losses` (du point de vue de `b`), `deltas` (id de requête -> écart) et `to_dict()`. Le résultat est reproductible pour un `seed` donné. Elle lève `ValueError` pour une métrique inconnue, des rapports de `k` différents, aucune requête commune, `samples` inférieur à 1 ou `confidence` hors de `(0, 1)`.

```python
reports = compare(systems, queries, judgments, k=10)
result = paired_comparison(reports["bm25"], reports["hybrid"], "ndcg")
print(f"{result.mean_delta:+.3f} [{result.ci_low:+.3f}, {result.ci_high:+.3f}] p={result.p_value:.3f}")
```

## Exemple : deux systèmes sur un petit index

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.qparser import OrGroup, QueryParser
from whoosh_modern.evaluation import compare, format_comparison

schema = Schema(id=ID(stored=True), body=TEXT)
ix = RamStorage().create_index(schema)
docs = {
    "d1": "docker deploy containers",
    "d2": "deploy python packages",
    "d3": "docker compose files",
    "d4": "python packaging guide",
}
with ix.writer() as writer:
    for doc_id, body in docs.items():
        writer.add_document(id=doc_id, body=body)

queries = {"q1": "docker deploy", "q2": "python packaging"}
judgments = {"q1": {"d1": 2, "d3": 1}, "q2": {"d4": 2, "d2": 1}}  # id -> note

with ix.searcher() as searcher:
    parser = QueryParser("body", schema, group=OrGroup)

    def bm25(text):
        return [hit["id"] for hit in searcher.search(parser.parse(text))]

    def reversed_bm25(text):
        return list(reversed(bm25(text)))

    reports = compare({"bm25": bm25, "reversed": reversed_bm25}, queries, judgments, k=3)

print(format_comparison(reports))
print(reports["bm25"].to_dict()["means"])
```

## Comparer BM25, hybride et hybride + reranker

`HybridSearcher.search()` renvoie des objets `HybridResult` avec un `doc_id` ; la fonction donnée à `evaluate()` doit seulement renvoyer les identifiants. Construisez un searcher sans reranker et un avec (voir [Reranking](./reranking.md) pour l'index et le provider). `embed` représente votre fonction d'embedding et `provider` un provider vectoriel déjà alimenté.

```python
from whoosh_modern.evaluation import compare, format_comparison, load_qrels
from whoosh_modern.reranking import LibEmbeddingReranker
from whoosh_modern.searching.hybrid import HybridSearcher

judgments = load_qrels("qrels.txt")
queries = {"q1": "docker deploy", "q2": "python packaging"}

with ix.searcher() as searcher, LibEmbeddingReranker() as reranker:
    hybrid = HybridSearcher(searcher, provider, id_field="id")
    reranked = HybridSearcher(
        searcher, provider, id_field="id", reranker=reranker, rerank_field="content"
    )

    systems = {
        "bm25": lambda q: [hit["id"] for hit in searcher.search(parser.parse(q), limit=10)],
        "hybrid": lambda q: [r.doc_id for r in hybrid.search(q, embed(q), limit=10)],
        "hybrid+rerank": lambda q: [
            r.doc_id for r in reranked.search(q, embed(q), limit=10, rerank_top_n=30, vector_k=30)
        ],
    }
    print(format_comparison(compare(systems, queries, judgments, k=10)))
```

Les colonnes de latence montrent le coût de chaque étape : un reranker améliore généralement le nDCG, mais augmente aussi `ms mean` et `ms p95`.

## Format qrels

`load_qrels()` lit le format TREC, un jugement par ligne, quatre colonnes séparées par des espaces : `query_id iteration doc_id grade`. La colonne iteration est ignorée (par convention `0`). Les lignes vides et celles commençant par `#` sont ignorées.

```text
# query_id iteration doc_id grade
q1 0 d1 2
q1 0 d3 1
q2 0 d4 2
q2 0 d2 1
```

- Une ligne sans exactement quatre colonnes, ou avec une note non numérique, lève `ValueError` avec le fichier et le numéro de ligne.
- Les identifiants de requête des qrels doivent correspondre aux clés du mapping `queries`.
- Un document non listé pour une requête est considéré non pertinent (note 0).

## Voir aussi

- [Reranking](./reranking.md) — Re-scorer les résultats fusionnés avec un cross-encoder
- [Vector Search](./vector.md) — Providers vectoriels et recherche hybride
