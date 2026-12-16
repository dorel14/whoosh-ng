---
title: "Expansion de requêtes"
sidebar_position: 56
---

# Expansion de requêtes

Module : `whoosh_modern.query_expansion`
Version : 1.1.0

L'expansion de requêtes ajoute des termes proches à une requête afin de retrouver aussi les documents qui utilisent d'autres mots pour la même idée. Trois stratégies sont fournies : dictionnaire de synonymes, retour de pertinence pseudo-aveugle (PRF) et un combinateur multi-sources. Aucune dépendance supplémentaire n'est nécessaire.

## Exemple minimal

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh.filedb.filestore import RamStorage
from whoosh.query import Term
from whoosh_modern.query_expansion import DictionaryExpander, QueryExpander

schema = Schema(id=ID(stored=True), body=TEXT(stored=True, vector=True))
ix = RamStorage().create_index(schema)
with ix.writer() as w:
    for i, t in enumerate(["car engine repair", "automobile engine maintenance",
                           "car engine oil change", "fruit salad recipe"]):
        w.add_document(id=str(i), body=t)

qe = QueryExpander(DictionaryExpander({"car": ["automobile"]}), "body")
with ix.searcher() as s:
    results, explanation = qe.search(s, Term("body", "car"))
    print([h["id"] for h in results])  # ['0', '2', '1']
    print(explanation)                 # automobile (source=dictionary, weight=0.500)
```

Le document `1` ne contient que « automobile » : la requête d'origine seule le manquerait.

## Exemple intermédiaire

Combiner un dictionnaire et le PRF, et pondérer la requête d'origine :

```python
from whoosh_modern.query_expansion import (
    DictionaryExpander, MultiSourceExpander, PseudoRelevanceFeedbackExpander, QueryExpander)

multi = MultiSourceExpander(
    [DictionaryExpander({"car": ["automobile"]}),
     PseudoRelevanceFeedbackExpander(top_docs=3, max_terms=2)],
    max_terms=3,
)
qe = QueryExpander(multi, "body", original_boost=2.0)
with ix.searcher() as s:
    q, explanation = qe.expand_query(Term("body", "car"), searcher=s)
    print(q)
    print(explanation.to_dict())
```

La requête réécrite est `Or([original, Term(champ, t, boost=poids), ...])`. Si rien n'est ajouté, la requête d'origine est renvoyée telle quelle.

## Préréglages

`QueryExpansionPresets` renvoie un `QueryExpander` prêt à l'emploi pour un
champ. Passez `synonyms` (un dict ou un fournisseur) pour ajouter des termes
du dictionnaire.

| Préréglage | Réglages | Quand l'utiliser |
|---|---|---|
| `fast(field, synonyms=None)` | PRF sur les 5 premiers résultats, 3 termes (Bo1) | La latence compte |
| `precise(field, synonyms=None)` | PRF sur les 10 premiers, 3 termes (KL, `min_score=0.1`), requête d'origine boostée x2 | La précision compte plus que le rappel |
| `semantic(field, synonyms)` | Synonymes (poids 0.8), puis PRF (Bo2) sur les 10 premiers | Vous avez un bon dictionnaire de synonymes |
| `aggressive(field, synonyms=None)` | PRF sur les 20 premiers, 10 termes (Bo1), jusqu'à 15 termes ajoutés | Le rappel prime ; un peu de dérive est attendue |

```python
from whoosh_modern.query_expansion import QueryExpansionPresets

expander = QueryExpansionPresets.precise("body", {"car": ["automobile"]})
with ix.searcher() as searcher:
    results, explanation = expander.search(searcher, query)
```

## L'expansion comme middleware

`QueryExpansionMiddleware` ajoute un argument `expand` à un searcher
enveloppé. L'argument est retiré avant la vraie recherche.

```python
from whoosh.middleware.integration import apply_middleware_to_searcher
from whoosh_modern.query_expansion import QueryExpansionMiddleware

middleware = QueryExpansionMiddleware(QueryExpansionPresets.fast("body"))
with apply_middleware_to_searcher(ix.searcher(), [middleware]) as searcher:
    results = searcher.search(query, expand=True)
    print(results.expansion)        # ExpansionExplanation
    plain = searcher.search(query)  # sans expansion
```

- `default=True` étend chaque recherche, sauf si l'appel passe `expand=False`.
- `kwarg="qe"` renomme l'argument.
- Seuls les objets requête sont étendus. Les chaînes de `find()` et
  `search_with_collector()` passent sans changement.
- Placez-le avant `CacheMiddleware`, pour que le cache utilise la requête étendue.

## Expansion dans la recherche hybride

`HybridSearcher` accepte un `QueryExpander` via `query_expander=`. Seule la
requête lexicale (BM25) est étendue ; la recherche vectorielle et le
reranker gardent la requête d'origine. `HybridSearcher.explain()` donne les
termes ajoutés dans son attribut `expansion`.

```python
from whoosh_modern.query_expansion import QueryExpansionPresets
from whoosh_modern.searching.hybrid import HybridSearcher

hybrid = HybridSearcher(
    searcher, provider, query_expander=QueryExpansionPresets.fast("body")
)
results = hybrid.search("car", query_vector=vector)
print(hybrid.explain("car", results[0].doc_id, query_vector=vector).expansion)
```

## Avancé : expandeur personnalisé

Dérivez `BaseExpander` et ne renvoyez que les termes ajoutés, avec des poids dans `(0, 1]` :

```python
from whoosh_modern.query_expansion import BaseExpander, ExpandedTerm

class PluralExpander(BaseExpander):
    def expand(self, terms, *, searcher=None, fieldname=None):
        return [ExpandedTerm(t + "s", 0.4, "plural", t) for t in terms]
```

## Mesurer un expandeur

`ExpansionProfiler` exécute des requêtes jugées avec et sans expansion, et
rapporte ce qui change. Les jugements associent chaque requête (chaîne ou
objet requête) aux identifiants de ses documents pertinents, lus dans un
champ identifiant stocké.

```python
from whoosh_modern.profiling import ExpansionProfiler

profiler = ExpansionProfiler(expander, k=10, id_field="id")
with ix.searcher() as searcher:
    report = profiler.profile(searcher, {"car": {"1", "4"}, "soup": {"7"}})

print(report.recall_gain, report.precision_gain)  # gains absolus à k
print(report.latency_overhead_ms)                 # temps ajouté par requête
print(report.source_attribution)                  # {"dictionary": 3, "prf": 5}
report.to_dict()                                  # synthèse et détail par requête
```

La précision à `k` divise par `k` ; le rappel à `k` divise par le nombre de
documents pertinents. Une requête sans document pertinent lève `ValueError`.

## Expansion par LLM

`LLMExpander` demande des termes proches à n'importe quel générateur de texte.
Le générateur est un simple appelable `prompt -> texte` (protocole
`ExpansionGenerator`) : aucun SDK de LLM n'est requis, il suffit d'envelopper
votre client dans une fonction. Cette forme permet à un générateur d'une autre
bibliothèque de l'implémenter plus tard sans changement ici.

```python
import json
import urllib.request

from whoosh_modern.query_expansion import LLMExpander, QueryExpander

def generate(prompt: str) -> str:
    # À titre d'illustration : appelez l'API du modèle de votre choix.
    req = urllib.request.Request(
        "https://llm.example.com/complete",
        data=json.dumps({"prompt": prompt}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.load(resp)["text"]

expander = LLMExpander(generate, max_terms=5, weight=0.3, timeout=5)
query_expander = QueryExpander(expander, "content")
```

La réponse peut être une liste JSON, des termes séparés par des virgules ou
des retours à la ligne, ou une liste numérotée ou à puces. Les termes sont
mis en minuscules et découpés en mots simples ; les termes d'origine, les
doublons, les éléments vides ou trop longs sont écartés, et le résultat est
limité à `max_terms`. Les termes ajoutés portent la source `"llm"` dans
`ExpansionExplanation` et reçoivent un poids faible (`0.3` par défaut). Le
modèle de prompt est modifiable (`prompt=`, marqueurs `{query}` et
`{max_terms}`). `LLMExpander` peut être une source d'un `MultiSourceExpander`.

Sûreté : avec `on_error="ignore"` (défaut), une exception ou un `timeout` du
générateur journalise un avertissement et n'ajoute aucun terme, la recherche
continue ; `on_error="raise"` la propage. Les réponses sont gardées dans un
cache LRU indexé par `(query, max_terms)` (`cache_size=128`, `0` le
désactive) ; les échecs ne sont jamais mis en cache. Un appel expiré continue
de tourner dans son thread ; chaque expandeur utilise au plus 4 de ces threads,
les appels lents attendent leur tour au lieu de s'accumuler. `close()` (ou un bloc
`with`) les arrête une fois les appels en cours terminés ; ils s'arrêtent aussi
quand l'expandeur est libéré.

Depuis la configuration, référencez le générateur par son chemin d'import ; il
est résolu à la construction de l'application, et un chemin non résolu ou non
appelable lève une `ValueError`. Les termes du LLM sont fusionnés avec ceux du
préréglage choisi :

```yaml
query_expansion:
  enabled: true
  preset: fast
  llm:
    generator: "mypackage.expansion:generate"
    max_terms: 5
    weight: 0.3
    on_error: ignore   # ou raise
    cache_size: 128
    timeout: 5
    # prompt: "Synonymes de {query}, au plus {max_terms}, en liste JSON."
```

`generator` est importé à la construction de l'application, donc exécute du
code : ne chargez que des fichiers de configuration de confiance, comme pour les
répertoires d'index.

Les résultats dépendent du modèle : évaluez l'expandeur avec le module
d'évaluation (voir « Mesurer un expandeur ») avant de vous y fier.

## Référence

- `ExpandedTerm(term, weight, source, original)` : dataclass figée ; `original` vaut `None` pour le PRF.
- `ExpansionExplanation(original_terms, added)` : `to_dict()` et un `str()` lisible.
- `DictionaryExpander(provider, weight=0.5, max_per_term=None, lowercase=True)` : `provider` est un objet avec `get_synonyms(word)` ou un simple `dict`. Sortie dédoublonnée, triée, sans jamais répéter un terme d'origine.
- `PseudoRelevanceFeedbackExpander(top_docs=10, max_terms=5, model=Bo1Model, weight=0.5, min_score=0.0)` : exige `searcher` et `fieldname` (sinon `ValueError`). Le champ doit être vectorisé ou stocké.
- `MultiSourceExpander(expanders, max_terms=None)` : un terme trouvé par plusieurs sources garde le poids maximal et la première source ; tri par poids décroissant puis par terme.
- `QueryExpander(expander, fieldname, original_boost=1.0)` : `expand_query(query, searcher=None)` et `search(searcher, query, **kwargs)`.
- Les termes ajoutés sont utilisés tels quels : ils ne passent pas par l'analyseur du champ. Sur un champ racinisé, fournissez des formes racinisées.
- `LLMExpander(generator, *, max_terms=5, weight=0.3, prompt=DEFAULT_PROMPT, on_error="ignore", cache_size=128, timeout=None)` : `generator` est un appelable `prompt -> str | Sequence[str]`. Bloc de configuration `query_expansion.llm`.
