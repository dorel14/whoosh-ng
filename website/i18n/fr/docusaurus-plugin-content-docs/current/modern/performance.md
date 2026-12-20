---
title: "Performance et Benchmarking"
sidebar_position: 60
---

# Performance et Benchmarking

Whoosh-NG fournit une boîte à outils de profilage et de benchmark dans `whoosh_modern.profiling`. Cette page donne d'abord des conseils de réglage, montre ensuite comment mesurer votre propre charge, puis liste les chiffres que nous avons re-mesurés.

:::note
Les chiffres de cette page sont des exécutions uniques sur la machine Windows du mainteneur (décembre 2026). Ils donnent des ordres de grandeur, pas des garanties. Lancez les scripts sur votre matériel et vos données avant de conclure.
:::

## Checklist de réglage

1. **Utilisez `StemmingAnalyzer`** de `whoosh_modern.analysis` : avec `stemmer="auto"` (par défaut), il choisit PyStemmer s'il est installé, sinon le stemmer interne. Voir [Fournisseurs de stemmers](./stemming-providers.md).
2. **Gardez le cache du stemmer actif** pour les contenus répétitifs. `StemmingAnalyzer` utilise `cachesize=50000` par défaut, `PyStemmerProvider` 10000 ; `-1` signifie illimité et `None` désactive le cache.
3. **Utilisez des champs KEYWORD ou ID** pour les valeurs à faible cardinalité plutôt que des champs TEXT.
4. **Ne stockez pas les positions ni les caractères** sans besoin : les positions sont nécessaires aux requêtes de phrase et de proximité, les caractères à la mise en évidence.
5. **Groupez vos écritures** avec `BatchIndexWriter` (`batch_size=5000`, `limitmb=512`, `commit_every`, `multisegment=True` par défaut) plutôt que de valider document par document.
6. **Surveillez les termes singletons** (présents dans un seul document). Ils viennent le plus souvent d'identifiants, de nombres et de fautes de frappe : normalisez-les ou filtrez-les (par exemple `IntraWordFilter` avec `minsize`), ou indexez ces valeurs dans des champs ID ou KEYWORD. Une liste de mots vides ne supprime pas les termes rares.

## Optimisations intégrées

Ces mécanismes existent dans le code. Nous ne publions pas de gain chiffré pour eux, faute de mesure reproductible versionnée.

| Mécanisme | Composant |
|---|---|
| Postings compacts en ligne pour les termes à 1 posting, et pour ceux jusqu'à 8 postings | `whoosh.codec.whoosh3` (`W3TermInfo`, `W3PostingsWriter`) |
| Cache de champ dans `add_postings` | `whoosh.codec.base` |
| Décodage varint des positions | `whoosh.formats` |
| Cache LRU du stemmer | `whoosh.analysis.morph` |
| Cache d'analyseur (`AnalyzerCache`, `FieldAnalyzerCache`) | `whoosh_modern.profiling.field.analyzer_cache` |

`whoosh.analysis.acore.Token` utilise déjà `__slots__`.

Pour mesurer le chemin de commit sur vos données, utilisez `benchmark/segment_commit_benchmark.py` ou `benchmark/customers_csv.py` (voir `benchmark/README.md`).

## Profiler votre indexation

Utilisez les profileurs sur un échantillon de vos propres documents.

### IndexingPipelineProfiler

Mesure chaque étape (analyse, conversion des champs, postings) sur une liste de documents :

```python
from whoosh.fields import ID, TEXT, Schema
from whoosh_modern.analysis import StemmingAnalyzer
from whoosh_modern.profiling.pipeline import IndexingPipelineProfiler

schema = Schema(id=ID(stored=True), body=TEXT(analyzer=StemmingAnalyzer()))
documents = [{"id": "1", "body": "Running dogs jump over lazy foxes"}]

profiler = IndexingPipelineProfiler(schema)
for doc in documents:
    profiler.profile_document(doc)
print(profiler.report())
```

### CommitProfilerV2

`profile_commit` exécute `writer.commit()` et renvoie le détail des durées :

```python
import tempfile

from whoosh import index
from whoosh_modern.profiling.commit import profile_commit

ix = index.create_in(tempfile.mkdtemp(), schema)
writer = ix.writer()
for doc in documents:
    writer.add_document(**doc)

commit_profiler = profile_commit(writer)  # valide le writer
print(commit_profiler.report())
```

### FieldIndexProfiler

Détaille le coût de `field.index()` par étape de l'analyseur :

```python
from whoosh_modern.profiling.field import FieldIndexProfiler

field_profiler = FieldIndexProfiler(schema["body"])
field_profiler.profile_index("Running dogs jump over lazy foxes")
print(field_profiler.report())
```

### IndexQualityAnalyzer

Lit un dossier d'index existant et renvoie des métriques de fréquence des termes (`singletons`, `total_terms`, percentiles de postings par terme, taille) :

```python
from whoosh_modern.profiling.index import IndexQualityAnalyzer

analyzer = IndexQualityAnalyzer(ix.storage.folder)  # chemin du dossier d'index
metrics = analyzer.analyze()
print(metrics["singletons"], "termes singletons sur", metrics["total_terms"])
print(analyzer.report())
```

## Benchmarks

### Jeux de données synthétiques

`SyntheticDatasetGenerator` produit des textes déterministes de quatre tailles : le jeu A compte environ 2 tokens par texte, B environ 50, C environ 500 et D environ 1200.

```python
from whoosh_modern.profiling.synthetic_datasets import SyntheticDatasetGenerator

gen = SyntheticDatasetGenerator(seed=42)
datasets = gen.generate_all(count=5000)  # clés "A", "B", "C", "D"
for name, texts in datasets.items():
    print(f"{name}: {len(texts)} documents")
```

### Benchmarks de tokenizer, de Token et de stemmer

```python
from whoosh_modern.profiling.benchmarks.regex_tokenizer import run_p5_1
from whoosh_modern.profiling.benchmarks.token_optimization import run_p5_2
from whoosh_modern.profiling.stemmer_benchmark import StemmerBenchmark

run_p5_1(datasets)                  # implémentations de tokenizer, par jeu
run_p5_2(token_count=100_000)       # implémentations de l'objet Token

bench = StemmerBenchmark()
bench.run(datasets["B"], warmup=True)
print(bench.report())               # colonnes : Stemmer, Tokens/s, Time (s), Tokens
```

### Chiffres mesurés

Exécutions uniques, Windows, Python de l'environnement du projet, `PYTHONPATH=src`. Sources : `profiling/benchmarks/regex_tokenizer.py` (`run_p5_1`, jeu B), `profiling/benchmarks/token_optimization.py` (`run_p5_2`, 100 000 tokens) et `profiling/stemmer_benchmark.py` (jeu B). Attendez-vous à un bruit de quelques pourcents entre exécutions.

| Benchmark | Variante | Tokens/s | Relatif |
|---|---|---|---|
| Tokenizer regex (jeu B) | Regex courante (`RegexTokenizer`) | 402 842 | 1.0x |
| | Regex compilée globale (outil du benchmark) | 546 925 | 1.36x |
| | Boucle Python manuelle (outil du benchmark) | 608 883 | 1.51x |
| Objet Token (100 000 tokens) | `Token` courant | 562 579 | 1.0x |
| | `__slots__` | 585 151 | 1.04x |
| | `dataclass(slots=True)` | 589 347 | 1.05x |
| | `namedtuple` | 421 834 | 0.75x |
| Stemmer (jeu B) | `StemFilter` interne | 307 753 | 1.0x |
| | PyStemmer | 418 475 | 1.36x |

Le gain sur Token est faible et dans le bruit, puisque `Token` utilise déjà `__slots__`. Les tokenizers compilé et manuel sont des outils du benchmark, pas des classes publiques.

## Fournisseurs de stemmers

Whoosh-NG a un système de stemmers extensible, décrit dans [Fournisseurs de stemmers](./stemming-providers.md). En bref :

```python
from whoosh_modern.analysis import StemmingAnalyzer, list_available_backends
from whoosh_modern.analysis.stemmer_providers import StemmerProvider

# Backends installés ici, par exemple
# {'internal': 'available', 'pystemmer': 'available', 'snowballstemmer': 'available'}
print(list_available_backends())

analyzer = StemmingAnalyzer(stemmer="auto")          # par défaut
analyzer = StemmingAnalyzer(stemmer="internal")
analyzer = StemmingAnalyzer(stemmer="pystemmer")     # pip install whoosh-ng[fast-stemming]
analyzer = StemmingAnalyzer(stemmer="snowballstemmer")  # pip install whoosh-ng[snowball]


class MyStemmer(StemmerProvider):
    def __init__(self, language="english"):
        self._lang = language

    def stem(self, word):
        return word.lower()

    @property
    def name(self):
        return "my_stemmer"

    @property
    def language(self):
        return self._lang


analyzer = StemmingAnalyzer(stemmer=MyStemmer())
```

## Exécuter les tests

Les tests unitaires qui couvrent ces optimisations sont des tests de non-régression, pas des benchmarks :

```bash
uv run python -m pytest tests/test_regex_tokenizer_unicode.py tests/test_token_slots.py tests/test_stemmer_compatibility.py -v

# Suite de tests complète
uv run python -m pytest -q
```

Pour les chiffres de qualité de recherche, voir [Benchmarks de pertinence](./benchmarks-relevance.md).
