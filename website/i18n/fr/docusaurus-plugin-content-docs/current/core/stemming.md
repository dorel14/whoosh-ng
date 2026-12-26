---
title: 'Racinement (Stemming) et mots vides'
sidebar_position: 100
---

# Racinement (Stemming) et mots vides

Ce guide couvre l'utilisation des racines (stemmers), des filtres de
mots vides (stop words) et de l'analyse de texte spécifique à chaque
langue avec Whoosh.

## Racines (Stemmers)

Un racine (stemmer) réduit les mots à leur forme racine (par ex.,
"running" → "run", "cats" → "cat"), afin que les différentes formes
du même mot correspondent lors des recherches.

### Utilisation de StemmerFilter

```python
from whoosh.analysis import RegexTokenizer, StemmerFilter
from whoosh.lang.porter import stem
from whoosh import fields

# English Porter stemmer
stem_analyzer = RegexTokenizer() | StemmerFilter(stemfn=stem)

schema = fields.Schema(
    title=fields.TEXT(stored=True),
    content=fields.TEXT(analyzer=stem_analyzer),
)
```

### Racines Snowball

Whoosh inclut des racines Snowball pour plusieurs langues :

```python
from whoosh.analysis import StemmerFilter
from whoosh.lang.snowball import EnglishStemmer

stem_analyzer = RegexTokenizer() | StemmerFilter(stemfn=EnglishStemmer().stem)
```

### Versions des ports Snowball

Certains ports Snowball ont été alignés sur l'algorithme Snowball de référence, donc
certains mots ont maintenant une autre racine :

| Version | Langues alignées | Exemple |
|---|---|---|
| 2 | danois, anglais, portugais | `realization` donne `realiz` au lieu de `realize` |
| 3 | finnois, hongrois, espagnol | le hongrois `kertről` donne `kert` au lieu de `kertről` |

Le port hongrois écrivait « ő » et « ű » sous la forme « õ » et « û » : les
terminaisons comme `-ről` ou `-től` n'étaient jamais retirées d'un vrai texte hongrois.

Les index existants ne changent pas. `StemFilter` enregistre un `snowball_version`
dans le schéma de l'index : un filtre enregistré avant ce changement se charge en
version 1 et garde les anciennes racines, et un filtre enregistré en version 2 garde
les racines de la version 2 : les requêtes trouvent donc toujours les documents déjà
indexés. Les nouveaux index utilisent la version actuelle (3).

Pour passer un index existant à la version actuelle, reconstruisez-le depuis vos données avec
le schéma actuel. Les anciens ports restent disponibles avec
`stemmer_for_language(lang, snowball_version=N)`, ou `legacy=True` pour la version 1.

### Sélection de racine selon la langue

```python
from whoosh.lang import stemmer_for_language, StemmerFilter
from whoosh.analysis import RegexTokenizer

stem = stemmer_for_language("en")
analyzer = RegexTokenizer() | StemmerFilter(stemfn=stem)

# Ou utilisez l'analyseur StemmingAnalyzer :
from whoosh.analysis import StemmingAnalyzer

analyzer = StemmingAnalyzer("en")
```

### Langues disponibles

```python
from whoosh.lang import languages, has_stemmer, has_stopwords

print(languages)  # ('ar', 'da', 'nl', 'en', 'fi', 'fr', ...)
print(has_stemmer("en"))  # True
print(has_stopwords("en"))  # True
```

## Mots vides (Stop Words)

Les mots vides sont des mots fréquents (comme "the", "a", "and") qui
sont généralement filtrés lors de l'indexation car ils apparaissent
dans trop de documents pour être utiles au classement.

### Utilisation de StopFilter

```python
from whoosh.analysis import RegexTokenizer, StopFilter
from whoosh.lang import stopwords_for_language

# English stop words
stop_words = set(stopwords_for_language("en"))
stop_analyzer = RegexTokenizer() | StopFilter(stoplist=stop_words)

schema = fields.Schema(
    content=fields.TEXT(analyzer=stop_analyzer),
)
```

### Combinaison de racinement et de mots vides

```python
from whoosh.analysis import StemmingAnalyzer

# StemmingAnalyzer charge automatiquement le racine et les mots vides pour la langue
analyzer = StemmingAnalyzer("en")

schema = fields.Schema(
    content=fields.TEXT(analyzer=analyzer),
)
```

### Mots vides personnalisés

```python
from whoosh.analysis import RegexTokenizer, StopFilter

# Liste personnalisée de mots vides
custom_stops = frozenset(["the", "a", "an", "foo", "bar"])
analyzer = RegexTokenizer() | StopFilter(stoplist=custom_stops)
```

### La liste française

La liste française est celle de Snowball avec quelques changements : `les`, `cet`, `cette`, `leurs`, `dont`, `ni` et `donc` sont ajoutés, et `été` / `étés` sont retirés, car ce sont aussi le nom « été » (`vacances d'été`). Les nouveaux index utilisent cette liste. Un index garde l'analyseur avec lequel il a été écrit : les index existants ne changent pas.

La liste reste courte exprès : un mot vide n'est jamais indexé, il ne peut donc plus être cherché. Des listes plus longues comme [stopwords-iso](https://github.com/stopwords-iso/stopwords-fr) (690 mots) retirent aussi des mots comme `valeur`, `personne` ou les mois : elles conviennent mieux à l'analyse de texte qu'à la recherche. Pour en utiliser une, passez-la en `stoplist=`.

## StemmingAnalyzer (Recommandé)

Le `StemmingAnalyzer` combine le tokeniseur, le racinement et le
filtrage des mots vides :

```python
from whoosh.analysis import StemmingAnalyzer

# Utilise automatiquement le bon racine et les mots vides pour la langue
analyzer = StemmingAnalyzer("en")

# Vous pouvez remplacer les valeurs par défaut
analyzer = StemmingAnalyzer("en",
                            use_stopwords=True,
                            use_stems=True)
```

### Options de StemmingAnalyzer

- `lang` : Code de langue (ex. : `"en"`, `"fr"`, `"de"`)
- `use_stopwords` : Charge et applique les mots vides (par défaut `True`)
- `use_stems` : Applique le racinement (par défaut `True`)
- `args` : Arguments passés au tokeniseur
- `kwargs` : Arguments du mot-clé pour le racine ou les mots vides

## Considérations spécifiques selon la langue

### Arabe (ISRI Stemmer)

```python
from whoosh.analysis import StemmerFilter
from whoosh.lang.isri import ISRIStemmer

stem_analyzer = RegexTokenizer() | StemmerFilter(stemfn=ISRIStemmer().stem)
```

### Chinois, japonais et coréen (CJK)

Le racinement ne s'applique pas à ces langues : le problème est que les mots ne
sont pas séparés par des espaces. Un analyseur classique fait de
`東京は日本の首都です` un seul token, donc une recherche sur `日本` ne trouve rien.

`CJKAnalyzer` découpe chaque suite de caractères Han, kana ou Hangul en bigrammes
qui se chevauchent, comme le `CJKAnalyzer` de Lucene et l'analyseur `cjk`
d'Elasticsearch. Le texte dans les autres écritures est découpé en mots en
minuscules, comme d'habitude. Aucun dictionnaire n'est nécessaire.

```python
from whoosh.analysis import CJKAnalyzer
from whoosh.fields import TEXT, Schema

[t.text for t in CJKAnalyzer()("東京タワー and Tokyo")]
# ['東京', '京タ', 'タワ', 'ワー', 'and', 'tokyo']

schema = Schema(body=TEXT(analyzer=CJKAnalyzer(), multitoken_query="phrase"))
```

Un mot de requête de plus de deux caractères devient lui aussi plusieurs bigrammes.
Avec `multitoken_query="phrase"`, ils doivent se suivre, ce qui donne la meilleure
précision ; par défaut, ils sont reliés par l'opérateur par défaut du parseur (AND).

Les bigrammes trouvent bien les mots, mais peuvent correspondre à cheval sur deux
mots. Les segmenteurs à dictionnaire (ci-dessous) sont plus précis.

#### Segmenteurs à dictionnaire

> **Module :** `whoosh.analysis.segmenters`

Ces tokenizers découpent le texte en vrais mots grâce à une bibliothèque
optionnelle. Elle est importée à la première utilisation, jamais au chargement du
module. Les espaces et la ponctuation sont supprimés.

| Extra | Classe | Bibliothèque | Options (défaut) |
|---|---|---|---|
| `whoosh-ng[chinese]` | `JiebaTokenizer` | jieba | `search=True` : produit aussi les mots plus courts à l'intérieur des mots longs ; `hmm=True` : devine les mots absents du dictionnaire |
| `whoosh-ng[japanese]` | `JanomeTokenizer` | janome (Python pur) | `base_form=False` : indexe la forme du dictionnaire des mots conjugués |
| `whoosh-ng[korean]` | `KiwiTokenizer` | kiwipiepy | `content_only=True` : garde noms, verbes, adjectifs, adverbes, mots étrangers et nombres ; supprime particules et terminaisons |

```bash
pip install "whoosh-ng[chinese]"   # ou [japanese], [korean]
```

`ChineseAnalyzer(search=True, stoplist=None)`, `JapaneseAnalyzer(base_form=False,
stoplist=None)` et `KoreanAnalyzer(content_only=True, stoplist=None)` enchaînent
le tokenizer avec un filtre de minuscules, et un filtre de mots vides si
`stoplist` est fourni.

```python
from whoosh.analysis.segmenters import ChineseAnalyzer
from whoosh.fields import TEXT, Schema

schema = Schema(body=TEXT(analyzer=ChineseAnalyzer(), multitoken_query="phrase"))
```

Si la bibliothèque est absente, la première utilisation lève `ImportError` avec
l'indication `pip install whoosh-ng[<extra>]`.

#### Repli dans `MultiLanguageAnalyzer`

Pour les langues `zh`, `ja` et `ko`, `MultiLanguageAnalyzer`
(`whoosh_modern.linguistics.analyzers`) utilise l'analyseur correspondant
ci-dessus quand jieba, janome ou kiwipiepy est installé. Sinon, il se replie sur
`CJKAnalyzer` (bigrammes) : il fonctionne donc sans aucun extra. Le choix est fait
à la première utilisation.

#### Avertissement de version à la réouverture d'un index

Chaque tokenizer enregistre la version de sa bibliothèque (pour le coréen, aussi
celle de `kiwipiepy_model`) à sa création, et cette version est sauvegardée avec
le schéma. Quand l'index est rouvert avec une autre version installée, un
`SegmenterVersionWarning` (un `UserWarning`) est émis : un nouveau dictionnaire
peut découper certains mots autrement que les termes indexés, et les requêtes
peuvent alors manquer des documents. Après la mise à jour d'une bibliothèque de
dictionnaire, ré-indexez vos documents.

```python
import warnings
from whoosh.analysis.segmenters import SegmenterVersionWarning

# transformer une différence de version en erreur plutôt qu'en avertissement
warnings.simplefilter("error", SegmenterVersionWarning)
```

### Double Métaphone pour la correspondance phonétique

```python
from whoosh.analysis import RegexTokenizer, DoubleMetaphoneFilter

analyzer = RegexTokenizer() | DoubleMetaphoneFilter()
```

## Racinement côté requête

L'analyseur est appliqué à la fois lors de l'indexation et lors de la
requête (via l'analyseur de requête), donc le racinement est automatiquement
appliqué aux termes de recherche :

```python
from whoosh.qparser import QueryParser

# Si l'index utilise le racinement, les requêtes sont racinées aussi
qp = QueryParser("content", schema=ix.schema)
q = qp.parse("running cats")  # Correspondra à "run", "cat", etc.
```

## Analyse N-gramme

Pour la correspondance de sous-chaînes et les requêtes par préfixe,
utilisez les analyseurs N-gramme :

```python
from whoosh.analysis import NgramWordAnalyzer

analyzer = NgramWordAnalyzer(minsize=2, maxsize=4)
schema = fields.Schema(content=fields.TEXT(analyzer=analyzer))
```

Voir le [Guide N-grammes](ngrams.md) pour plus de détails.

## Fournisseurs de racines modernes (Whoosh-NG 2.0)

Whoosh-NG 2.0 introduit un système de fournisseurs de racines de style
plugin avec détection automatique, support de PyStemmer et d'analyseurs
spécifiques à chaque langue. Pour plus de détails, voir le
[Guide des fournisseurs de stemmers](../modern/stemming-providers.md). Cette page ne couvre que l'API classique `whoosh.analysis`.
