---
title: "Expansion de requêtes"
sidebar_position: 56
---

# Expansion de requêtes

Module : `whoosh_modern.query_expansion`
Version : 1.0.0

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

## Référence

- `ExpandedTerm(term, weight, source, original)` : dataclass figée ; `original` vaut `None` pour le PRF.
- `ExpansionExplanation(original_terms, added)` : `to_dict()` et un `str()` lisible.
- `DictionaryExpander(provider, weight=0.5, max_per_term=None, lowercase=True)` : `provider` est un objet avec `get_synonyms(word)` ou un simple `dict`. Sortie dédoublonnée, triée, sans jamais répéter un terme d'origine.
- `PseudoRelevanceFeedbackExpander(top_docs=10, max_terms=5, model=Bo1Model, weight=0.5, min_score=0.0)` : exige `searcher` et `fieldname` (sinon `ValueError`). Le champ doit être vectorisé ou stocké.
- `MultiSourceExpander(expanders, max_terms=None)` : un terme trouvé par plusieurs sources garde le poids maximal et la première source ; tri par poids décroissant puis par terme.
- `QueryExpander(expander, fieldname, original_boost=1.0)` : `expand_query(query, searcher=None)` et `search(searcher, query, **kwargs)`.
- Les termes ajoutés sont utilisés tels quels : ils ne passent pas par l'analyseur du champ. Sur un champ racinisé, fournissez des formes racinisées.
