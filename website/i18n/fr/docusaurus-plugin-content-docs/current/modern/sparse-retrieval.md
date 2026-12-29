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
  (SPLADE++, OpenSearch multilingue, BGE-M3 sparse).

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

query_vector = encoder.encode_query(["a kitten napping"])[0]
with ix.searcher() as s:
    print(s.search(SparseQuery("splade", query_vector, top_terms=32))[0]["body"])
# The cat sleeps on the sofa all afternoon.
```

Les termes sont les indices du vocabulaire du modèle sous forme de chaînes
(`"4937"`) : indexez et interrogez avec le même modèle. Utilisez
`encode()` pour les documents et `encode_query()` pour les requêtes : les deux ne
diffèrent que pour les modèles asymétriques, décrits ci-dessous.

## Choisir un modèle

| Modèle | Langues | Taille | Requêtes |
|---|---|---|---|
| `prithivida/Splade_PP_en_v1` (défaut) | anglais | 532 Mo | exécutent le modèle |
| `dorel14/Splade_PP_en_v1-int8` | anglais | 206 Mo | exécutent le modèle |
| `dorel14/opensearch-neural-sparse-encoding-multilingual-v1-int8` | 15, dont le français | 503 Mo | sans exécuter le modèle |
| `BAAI/bge-m3` | plus de 100 | 2,3 Go | exécutent le modèle |

- Sur CPU, SPLADE++ INT8 encode environ 2,5 fois plus vite que le modèle par défaut, avec la même qualité sur SciFact.
- Le modèle OpenSearch est asymétrique : les documents passent par le modèle, alors qu'une requête se réduit à ses propres tokens pondérés par une table IDF. `encode_query()` ne coûte donc presque rien. Encoder les requêtes avec `encode()` est plus lent et donne de moins bons résultats : nDCG@10 de 0,495 au lieu de 0,549 sur Alloprof (français).
- `prune_ratio=0.1` retire de chaque document les termes plus légers que 10 % du plus lourd. Avec le modèle OpenSearch, cela divise par deux le nombre de termes par document pour 0,1 point de nDCG@10. Les requêtes ne sont pas élaguées.

```python
encoder = LibEmbeddingSparseEncoder(
    "dorel14/opensearch-neural-sparse-encoding-multilingual-v1-int8",
    prune_ratio=0.1,
)
document_vectors = encoder.encode(["Le chat dort sur le canapé."])
query_vector = encoder.encode_query(["où dort le chat ?"])[0]
```

Ces chiffres sont les mesures de libembedding-ng.

:::warning Reconstruisez les index créés avec `BAAI/bge-m3`
Avant libembedding-ng 2.5, les poids creux de `BAAI/bge-m3` étaient sans rapport avec le texte. Whoosh-NG requiert maintenant la 2.6 : encodez à nouveau les documents et reconstruisez l'index. La vérification de `model` ne peut pas le détecter, car le nom du modèle est le même.
:::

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

## Refuser les vecteurs d'un autre modèle

Documents et requêtes doivent être encodés par le même modèle : deux modèles partageant un vocabulaire, ou les fichiers FP32 et INT8 d'un même modèle, donnent des poids différents que rien ne distingue dans l'index. Déclarez l'encodeur sur le champ :

```python
encoder = LibEmbeddingSparseEncoder("prithivida/Splade_PP_en_v1", top_terms=128)
schema = Schema(id=ID(stored=True), splade=SPARSE(model=encoder.model_id))
```

L'identifiant est enregistré avec le schéma. `LibEmbeddingSparseEncoder` marque les vecteurs qu'il renvoie avec son `model_id` (le nom du modèle, ou le `model_id=` que vous passez pour votre propre fichier), et indexer ou interroger avec un autre lève `SparseModelMismatchError`, avant toute écriture ou suppression. Pour changer de modèle, reconstruisez l'index.

Les dictionnaires `{terme: poids}` bruts n'ont pas d'identifiant et ne sont pas vérifiés, pas plus que les champs déclarés sans `model` ni les segments copiés avec `add_reader()`. Avec votre propre encodeur, renvoyez `EncodedSparse(poids, "mon-modele")`, ou passez `SparseQuery(..., model_id="mon-modele")`. Convertir un vecteur avec `dict()` fait perdre l'identifiant.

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
| `model` | `SPARSE` | Refuser les vecteurs d'un autre encodeur |
| `boost` | `SparseQuery` | Multiplie le score de toute la requête |
| `min_weight` | encodeur | Ignore les termes plus légers que ce poids |
| `prune_ratio` | encodeur | Dans les documents, ignore les termes plus légers que cette fraction du plus lourd |

Le query parser transmet un mot à la fois à un champ `SPARSE`
(`terms:pet` donne `SparseQuery("terms", {"pet": 1.0})`). Construisez une
`SparseQuery` directement pour chercher avec un vecteur complet.

## Benchmark

Mesuré sur BEIR SciFact (5 183 documents, 300 requêtes de test jugées), avec
`prithivida/Splade_PP_en_v1` exécuté par libembedding-ng, en ONNX et en GGUF.
Un document est son titre suivi de son texte. BM25 utilise le scoring par
défaut de Whoosh-NG sur un OU des termes analysés de la requête ; les fusions
passent par `HybridSearcher` avec `alpha=0.5` et `sparse_weight=0.5`. Chaque
système renvoie 100 résultats.

| Système | nDCG@10 | MRR@10 | recall@100 | latence p50 / p95 (ms), ONNX | latence p50 / p95 (ms), GGUF |
|---|---|---|---|---|---|
| BM25 | 0.650 | 0.617 | 0.876 | 24 / 69 | 20 / 36 |
| SPLADE++ seul | 0.709 | 0.681 | 0.924 | 156 / 251 | 197 / 292 |
| BM25 + SPLADE++ (RRF) | 0.698 | 0.669 | 0.920 | 194 / 346 | 216 / 300 |
| BM25 + SPLADE++ (pondéré) | 0.703 | 0.674 | 0.917 | 193 / 318 | 216 / 309 |

La pertinence est la même pour les deux moteurs (écarts inférieurs à 0.001).
SPLADE++ gagne environ 6 points de nDCG@10 et 5 points de recall@100 sur BM25.
Les fusions ne battent pas SPLADE seul sur SciFact. Elles aident surtout sur
les corpus riches en identifiants exacts, ce qui n'est pas le cas de SciFact.

| | ONNX | GGUF |
|---|---|---|
| Encodage des documents | 1,55 doc/s (3 336 s) | 0,98 doc/s (5 310 s) |
| Indexation (encodage exclu) | 26 s | 12 s |
| Termes par document | 205 | 208 |

Les latences incluent l'encodage de la requête par SPLADE (environ 130 à
190 ms des lignes SPLADE). Le matériel est un processeur Intel portable à
8 threads (sans GPU) qui faisait tourner d'autres programmes : lisez débit et
latence comme des ordres de grandeur, pas comme une référence. Les nDCG@10
publiés sur BEIR SciFact sont d'environ 0.665 à 0.69 pour BM25 et 0.70 pour
SPLADE++. SPLADE++ est au niveau (0.709). Notre BM25 est un peu plus bas
(0.650), sans doute à cause de l'analyseur (mots vides retirés, pas de
stemming) et du titre concaténé au texte au lieu d'un champ séparé pondéré.

Pour reproduire (le jeu de données est lu dans `~/.cache/libembedding` ;
prévoir environ deux heures sur CPU) :

```bash
python -m benchmark.sparse_scifact_benchmark --model both \
    --output benchmark/results/sparse_scifact.json
# vérification rapide
python -m benchmark.sparse_scifact_benchmark --model onnx --limit-docs 300
```
