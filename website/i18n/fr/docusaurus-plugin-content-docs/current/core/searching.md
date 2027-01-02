---
title: "Recherche"
sidebar_position: 25
---

# Recherche

Guide pour exécuter des recherches, travailler avec les résultats, le scoring et le tri.

## Recherche basique

```python
from whoosh.qparser import QueryParser

with ix.searcher() as searcher:
    qp = QueryParser("content", ix.schema)
    q = qp.parse("bonjour monde")
    results = searcher.search(q)
    for hit in results:
        print(hit["title"], hit.score)
```

## Le Searcher

Le `Searcher` est l'interface principale pour lire l'index.

```python
# Toujours utiliser le context manager
with ix.searcher() as searcher:
    results = searcher.search(query)

# Ou gestion manuelle
searcher = ix.searcher()
try:
    results = searcher.search(query)
finally:
    searcher.close()
```

## QueryParser

Convertit une chaîne de requête en objet Query :

```python
from whoosh.qparser import QueryParser, OrGroup

# AND par défaut entre termes
qp = QueryParser("content", schema)
q = qp.parse("bonjour monde")  # content:bonjour AND content:monde

# Changer l'opérateur par défaut
qp = QueryParser("content", schema, group=OrGroup)
q = qp.parse("bonjour monde")  # content:bonjour OR content:monde
```

## Méthodes de recherche

### search()

```python
results = searcher.search(
    query,
    limit=10,           # Max résultats (None pour tout)
    sortedby=None,      # Clé(s) de tri
    reverse=False,      # Tri inversé
    terms=False,        # Collecter les termes matchés
    filter=None,        # Autoriser seulement ces docnums
    mask=None,          # Exclure ces docnums
    collapse=None       # Facette d'effondrement
)
```

### search_page()

```python
# Page 1, 10 résultats par page (défaut)
results = searcher.search_page(query, 1)

# Page 3, 20 résultats par page
results = searcher.search_page(query, 3, pagelen=20)
```

## Résultats

`Results` agit comme une liste de documents matchés :

```python
results = searcher.search(query)

# Support de slice
first_five = results[0:5]

# Longueur (peut déclencher un recompte)
total = len(results)

# Longueur scorée (ce qui est réellement retourné)
scored = results.scored_length()
```

### Objet Hit

```python
for hit in results:
    # Champs stockés
    title = hit["title"]
    path = hit["path"]

    # Score
    print(hit.score)

    # Surbrillance
    highlights = hit.highlights("content", top=3)
```

## Scoring

Le modèle de scoring par défaut est BM25F :

```python
from whoosh import scoring

with ix.searcher(weighting=scoring.BM25F()) as s:
    results = s.search(query)
```

### Scoring personnalisé

```python
class MyScorer(scoring.WeightingModel):
    def scorer(self, searcher, fieldname, text, qf=1):
        return MyCustomScorer(searcher, fieldname, text, qf)

with ix.searcher(weighting=MyScorer()) as s:
    results = s.search(query)
```

### Expliquer un score

`searcher.explain(query, docnum)` montre comment un document a obtenu son score. La méthode renvoie un arbre `Explanation` (`whoosh.searching.explain`), avec un nœud par matcher. Chaque nœud a `score`, `description`, `matched`, `details` et `children`. Le score de la racine est égal à celui du hit, ajustement `final()` du modèle de pondération compris.

```python
from whoosh.query import And, Term

q = And([Term("body", "blue"), Term("body", "sea")])
with ix.searcher() as s:
    hit = s.search(q)[0]
    print(s.explain(q, hit.docnum))
```

Avec quatre documents courts (le premier hit est « the blue sky over the blue sea »), on obtient :

```text
2.4988 sum of (all required)
  0.8800 bm25 term body:'sea' [tf=1.0000, field_length=5, idf=1.0000, avg_field_length=3.7500, B=0.7500, K1=1.2000]
  1.6188 bm25 term body:'blue' [tf=2.0000, field_length=5, idf=1.2877, avg_field_length=3.7500, B=0.7500, K1=1.2000]
```

- Pour un rapport qui couvre aussi l'analyse de la requête, la fusion hybride et le reranking, voir `SearchApplication.explain()` et `HybridSearcher.explain()` dans [Search Application](../modern/search-application.md).
- Les feuilles BM25F portent les entrées de la formule (`tf`, `field_length`, `idf`, `avg_field_length`, `B`, `K1`). `whoosh.scoring.bm25(idf, tf, field_length, avg_field_length, B, K1)` redonne leur score. Les autres modèles de pondération indiquent `tf` et le score.
- Les nœuds internes nomment leur façon de combiner leurs enfants : `sum of (all required)` (AND), `sum of (any)` (OR), `max of` (DisjunctionMax), `boost x2.0`, etc. Les enfants qui ne correspondent pas au document ont `matched=False`.
- Un document qui ne correspond pas donne une racine avec `matched=False` et un score de 0. Un `docnum` inconnu lève `ValueError`.
- Les nœuds de terme portent `term`, le couple `(fieldname, text)` du terme, qu'il ait été trouvé ou non ; les autres nœuds ont `None`. `to_dict()` l'écrit sous la clé `"term"`.
- `to_dict()` renvoie l'arbre sous forme de données prêtes pour JSON.

## Tri

```python
from whoosh import sorting

# Tri par champ unique
results = searcher.search(query, sortedby="date")

# Tri inversé
results = searcher.search(query, sortedby="date", reverse=True)

# Tri multi-champs
results = searcher.search(query, sortedby=[
    sorting.FieldFacet("category"),
    sorting.ScoreFacet()
])
```

## Facettes

```python
from whoosh import sorting

facet = sorting.FieldFacet("category")
with searcher.all_features() as features:
    facets = features.facet(facet)
    for cat, count in facets.most_common():
        print(f"{cat}: {count}")
```

## Filtrage et masquage

```python
from whoosh.query import Term

# Autoriser seulement les documents publiés
filter_q = Term("published", True)
results = searcher.search(query, filter=filter_q)

# Exclure les brouillons
mask_q = Term("draft", True)
results = searcher.search(query, mask=mask_q)
```

Un filtre qui laisse moins de la moitié de l'index agit dans la recherche même, qui saute d'un document autorisé au suivant : moins il en laisse, plus la recherche est rapide. Elle l'est surtout quand les documents gardés ont été indexés ensemble. Un searcher retient ses 32 dernières requêtes de filtre. Un filtre ne change pas les scores : BM25F compte les mots de tout l'index.

`filter` et `mask` acceptent une requête, un objet `Results` ou une collection de numéros de documents. Seul `None` signifie « pas de filtre » : un `filter` vide (ensemble vide, requête ou résultats sans correspondance) ne renvoie aucun document, une règle de visibilité qui n'autorise rien reste donc fermée. Un `mask` vide n'exclut rien.

## Surbrillance

```python
results = searcher.search(query, terms=True)

for hit in results:
    print(hit.highlights("content", top=2))
```

## Recherche asynchrone

`Index.asearch()` exécute la recherche dans un thread (`asyncio.to_thread`) :

```python
results = await ix.asearch("title:hello", limit=10)
print(results[0]["title"])
```

Une requête texte est analysée sur le premier champ `TEXT`. `weighting` et `closereader` vont au searcher ; les autres arguments nommés (`limit`, `filter`, `sortedby`...) vont à `Searcher.search()`. Le searcher reste ouvert tant que les résultats sont utilisés, pour lire les hits et les champs stockés ; il est fermé quand les résultats sont libérés par le ramasse-miettes.

## Recherches à temps limité

```python
from whoosh.collectors import TimeLimitCollector

with ix.searcher() as s:
    c = s.collector(limit=None)
    tlc = TimeLimitCollector(c, timelimit=5.0)
    try:
        s.search_with_collector(query, tlc)
    except TimeLimit:
        print("Recherche annulée: trop lente")
    results = tlc.results()
```
