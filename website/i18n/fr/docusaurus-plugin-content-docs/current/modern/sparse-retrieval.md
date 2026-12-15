---
title: "Recherche creuse (SPLADE)"
sidebar_position: 61
---

# Recherche creuse (SPLADE)

Module : `whoosh_modern.sparse`
Version : 1.0.0

Les modèles creux appris comme SPLADE transforment un texte en vecteur creux :
quelques dizaines de termes du vocabulaire, chacun avec un poids, y compris des
termes proches absents du texte (« chaton » active aussi « chat »). Whoosh-NG
indexe ces vecteurs dans l'index inversé habituel : la recherche creuse ne
demande aucune base vectorielle.

- `SPARSE` est un champ qui reçoit un vecteur `{terme: poids}` et stocke chaque
  poids comme poids de posting ;
- `SparseQuery` note un document par le produit scalaire du vecteur de requête
  et du vecteur du document sur leurs termes communs ;
- `LibEmbeddingSparseEncoder` transforme un texte en vecteur avec un modèle
  creux de [libembedding-ng](https://pypi.org/project/libembedding-ng/)
  (SPLADE++, BGE-M3 sparse).

## Exemple minimal : vecteurs faits main

```python
from whoosh.fields import ID, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh_modern.sparse import SPARSE, SparseQuery

schema = Schema(id=ID(stored=True), terms=SPARSE())
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    w.add_document(id="a", terms={"cat": 1.2, "pet": 0.4})
    w.add_document(id="b", terms={"dog": 1.1, "pet": 0.9})

with ix.searcher() as s:
    for hit in s.search(SparseQuery("terms", {"pet": 1.0, "cat": 0.5})):
        print(hit["id"], round(hit.score, 3))  # poids stockés en float32
# a 1.0   (0.4 * 1.0 + 1.2 * 0.5)
# b 0.9   (0.9 * 1.0)
```

## Exemple intermédiaire : SPLADE avec libembedding-ng

Installez l'extra : `pip install "whoosh-ng[libembedding]"`. Le modèle
(`prithivida/Splade_PP_en_v1`, environ 530 Mo) se télécharge à la première
utilisation.

```python
import os

from whoosh.fields import ID, TEXT, Schema
from whoosh.index import create_in
from whoosh_modern.sparse import SPARSE, LibEmbeddingSparseEncoder, SparseQuery

encoder = LibEmbeddingSparseEncoder(top_terms=128)  # garde les 128 termes les plus lourds
texts = {
    "1": "The cat sleeps on the sofa all afternoon.",
    "2": "Stock markets fell sharply after the announcement.",
}

schema = Schema(id=ID(stored=True), body=TEXT(stored=True), splade=SPARSE())
os.makedirs("indexdir", exist_ok=True)
ix = create_in("indexdir", schema)
with ix.writer() as w:
    for (doc_id, text), vector in zip(texts.items(), encoder.encode(list(texts.values()))):
        w.add_document(id=doc_id, body=text, splade=vector)

query_vector = encoder.encode(["a kitten napping"])[0]
with ix.searcher() as s:
    print(s.search(SparseQuery("splade", query_vector, top_terms=32))[0]["body"])
# The cat sleeps on the sofa all afternoon.
```

Les termes sont les indices du vocabulaire du modèle sous forme de chaînes
(`"4937"`) : indexez et interrogez avec le même modèle. SPLADE++ est un modèle
anglais ; pour le multilingue, utilisez `BAAI/bge-m3`.

## Avancé : recherche hybride lexicale + creuse

`SparseQuery` garde sa notation par produit scalaire quelle que soit la
pondération du searcher, et se combine donc avec des requêtes BM25 :

```python
from whoosh.qparser import QueryParser
from whoosh.query import Or

with ix.searcher() as s:
    lexical = QueryParser("body", ix.schema).parse("kitten napping")
    sparse = SparseQuery("splade", query_vector, top_terms=32, boost=0.5)
    hits = s.search(Or([lexical, sparse]))
```

Réglez le `boost` de chaque côté : les scores BM25 et SPLADE n'ont pas la même
échelle. Pour une fusion de rangs plutôt qu'une addition de scores, voir la
recherche hybride (RRF) de `whoosh_modern.searching.hybrid`.

## Avancé : fusion avec BM25 et les vecteurs denses

`HybridSearcher` fusionne une troisième liste classée par produit scalaire
creux. Construisez-le avec `sparse_field=` et passez le vecteur creux de la
requête à `search()` :

```python
from whoosh_modern.searching.hybrid import HybridSearcher

hybrid = HybridSearcher(searcher, provider, sparse_field="splade")
results = hybrid.search(
    "kitten napping",
    query_vector=dense_vector,        # optionnel
    sparse_vector=splade_vector,      # dict, (indices, poids)...
    sparse_k=50,                      # candidats creux (défaut : vector_k)
    sparse_top_terms=32,              # borne le coût de la requête
    method="rrf",
)
```

- Avec `method="rrf"`, la liste creuse compte comme les autres :
  `1 / (rrf_k + rang)`.
- Avec `method="weighted"`, le score creux normalisé (min-max) est ajouté avec
  `sparse_weight` (0,5 par défaut) :
  `alpha * bm25 + (1 - alpha) * vecteur + sparse_weight * creux`.
- `filter=` et `mask=` restreignent aussi la liste creuse.
- `hybrid.explain(...)` donne l'étape `sparse` (produit scalaire et rang) et
  la part `sparse_part` du score fusionné.

## Formats de vecteur acceptés

Chacun peut être indexé ou interrogé (`to_sparse_dict` les normalise) :

- un dictionnaire `{terme: poids}` ; les clés entières deviennent des chaînes ;
- une paire `(indices, values)` ;
- un objet avec des attributs `indices` et `values`, comme
  `libembedding.SparseEmbedding` ou `fastembed.SparseEmbedding`.

Les poids doivent être finis. Les poids nuls ou négatifs sont ignorés ; les
termes en double sont additionnés.

## Options

| Paramètre | Où | Effet |
|---|---|---|
| `top_terms` | `SPARSE`, `SparseQuery`, encodeur | Garde seulement les termes les plus lourds : index plus petit, requêtes plus rapides |
| `field_boost` | `SPARSE` | Multiplie chaque poids du champ |
| `stored` | `SPARSE` | Stocke le vecteur avec le document |
| `boost` | `SparseQuery` | Multiplie le score de toute la requête |
| `min_weight` | encodeur | Ignore les termes plus légers que ce poids |

Le query parser transmet un mot à la fois à un champ `SPARSE`
(`terms:pet` donne `SparseQuery("terms", {"pet": 1.0})`). Construisez une
`SparseQuery` directement pour chercher avec un vecteur complet.
