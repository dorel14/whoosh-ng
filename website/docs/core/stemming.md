---
title: "Stemming and Stop Words"
sidebar_position: 7
Module: whoosh.analysis, whoosh.lang
Version: 2.7.4
---

# Stemming and Stop Words

This guide covers using stemmers, stop-word filters, and language-specific
text analysis with Whoosh.

## Stemmers

A stemmer reduces words to their root form (e.g., "running" → "run",
"cats" → "cat"), so that different forms of the same word match in
searches.

### Using StemmerFilter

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

### Snowball Stemmers

Whoosh includes Snowball stemmers for multiple languages:

```python
from whoosh.analysis import StemmerFilter
from whoosh.lang.snowball import EnglishStemmer

stem_analyzer = RegexTokenizer() | StemmerFilter(stemfn=EnglishStemmer().stem)
```

### Snowball port versions

Some Snowball ports were aligned with the reference Snowball algorithm, so some
words now get a different stem:

| Version | Languages aligned | Example |
|---|---|---|
| 2 | Danish, English, Portuguese | `realization` gives `realiz` instead of `realize` |
| 3 | Finnish, Hungarian, Spanish | Hungarian `kertről` gives `kert` instead of `kertről` |

The Hungarian port used to spell "ő" and "ű" as "õ" and "û", so endings such as
`-ről` or `-től` were never removed from real Hungarian text.

Existing indexes are not affected. `StemFilter` stores a `snowball_version` in the
schema of the index: a filter saved before this change loads as version 1 and keeps
the old stems, and a filter saved in version 2 keeps the version 2 stems, so queries
still match the documents already indexed. New indexes use the current version (3).

To move an existing index to the current version, rebuild it from your data with the current
schema. Older ports stay available with `stemmer_for_language(lang, snowball_version=N)`,
or `legacy=True` for version 1.

### Language-Aware Stemmer Selection

```python
from whoosh.lang import stemmer_for_language, StemmerFilter
from whoosh.analysis import RegexTokenizer

stem = stemmer_for_language("en")
analyzer = RegexTokenizer() | StemmerFilter(stemfn=stem)

# Or use the analysis StemmingAnalyzer:
from whoosh.analysis import StemmingAnalyzer

analyzer = StemmingAnalyzer("en")
```

### Available Languages

```python
from whoosh.lang import languages, has_stemmer, has_stopwords

print(languages)  # ('ar', 'da', 'nl', 'en', 'fi', 'fr', ...)
print(has_stemmer("en"))  # True
print(has_stopwords("en"))  # True
```

## Stop Words

Stop words are common words (like "the", "a", "and") that are typically
filtered out during indexing since they appear in too many documents to be
useful for ranking.

### Using StopFilter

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

### Combining Stemming and Stop Words

```python
from whoosh.analysis import StemmingAnalyzer

# StemmingAnalyzer automatically loads stemmer and stopwords for the language
analyzer = StemmingAnalyzer("en")

schema = fields.Schema(
    content=fields.TEXT(analyzer=analyzer),
)
```

### Custom Stop Words

```python
from whoosh.analysis import RegexTokenizer, StopFilter

# Custom stop words list
custom_stops = frozenset(["the", "a", "an", "foo", "bar"])
analyzer = RegexTokenizer() | StopFilter(stoplist=custom_stops)
```

### The French List

The French list is the Snowball list with a few changes: `les`, `cet`, `cette`, `leurs`, `dont`, `ni` and `donc` are added, and `été` / `étés` are removed, because they are also the noun "summer" (`vacances d'été`). New indexes use this list. An index keeps the analyzer it was written with, so existing indexes are not affected.

The list stays short on purpose: a stop word is never indexed, so it can no longer be searched. Longer lists such as [stopwords-iso](https://github.com/stopwords-iso/stopwords-fr) (690 words) also remove words like `valeur`, `personne` or months, which suits text mining better than search. To use one, pass it as `stoplist=`.

## StemmingAnalyzer (Recommended)

The `StemmingAnalyzer` combines tokenizer, stemming, and stop word filtering:

```python
from whoosh.analysis import StemmingAnalyzer

# Automatically uses the correct stemmer and stop words for the language
analyzer = StemmingAnalyzer("en")

# You can override defaults
analyzer = StemmingAnalyzer("en",
                            use_stopwords=True,
                            use_stems=True)
```

### StemmingAnalyzer Options

- `lang`: Language code (e.g., `"en"`, `"fr"`, `"de"`)
- `use_stopwords`: Whether to load and apply stop words (default `True`)
- `use_stems`: Whether to apply stemming (default `True`)
- `args`: Arguments passed to the tokenizer
- `kwargs`: Keyword arguments for the stemmer or stopwords

## Language-Specific Considerations

### Arabic (ISRI Stemmer)

```python
from whoosh.analysis import StemmerFilter
from whoosh.lang.isri import ISRIStemmer

stem_analyzer = RegexTokenizer() | StemmerFilter(stemfn=ISRIStemmer().stem)
```

### Chinese, Japanese and Korean (CJK)

Stemming does not apply to these languages: the problem is that words are not
separated by spaces. A regular analyzer turns `東京は日本の首都です` into a single
token, so a search for `日本` finds nothing.

`CJKAnalyzer` splits each run of Han, kana or Hangul characters into overlapping
bigrams, like Lucene's `CJKAnalyzer` and Elasticsearch's `cjk` analyzer. Text in
other scripts is split into lowercase words as usual. It needs no dictionary.

```python
from whoosh.analysis import CJKAnalyzer
from whoosh.fields import TEXT, Schema

[t.text for t in CJKAnalyzer()("東京タワー and Tokyo")]
# ['東京', '京タ', 'タワ', 'ワー', 'and', 'tokyo']

schema = Schema(body=TEXT(analyzer=CJKAnalyzer(), multitoken_query="phrase"))
```

A query word longer than two characters also becomes several bigrams. With
`multitoken_query="phrase"` they must appear in sequence, which gives the best
precision; the default joins them with the parser's default operator (AND).

Bigrams find words reliably but can match across word boundaries. Dictionary
segmenters (below) are more precise.

#### Dictionary segmenters

> **Module:** `whoosh.analysis.segmenters`

These tokenizers cut text into real words with an optional library. The library
is imported on first use, never when the module loads. Spaces and punctuation
are dropped.

| Extra | Class | Library | Options (default) |
|---|---|---|---|
| `whoosh-ng[chinese]` | `JiebaTokenizer` | jieba | `search=True`: also yield the shorter words inside long ones; `hmm=True`: guess words missing from the dictionary |
| `whoosh-ng[japanese]` | `JanomeTokenizer` | janome (pure Python) | `base_form=False`: index the dictionary form of conjugated words |
| `whoosh-ng[korean]` | `KiwiTokenizer` | kiwipiepy | `content_only=True`: keep nouns, verbs, adjectives, adverbs, foreign words and numbers; drop particles and endings |

```bash
pip install "whoosh-ng[chinese]"   # or [japanese], [korean]
```

`ChineseAnalyzer(search=True, stoplist=None)`, `JapaneseAnalyzer(base_form=False,
stoplist=None)` and `KoreanAnalyzer(content_only=True, stoplist=None)` chain the
tokenizer with a lowercase filter, and a stop filter when `stoplist` is given.

```python
from whoosh.analysis.segmenters import ChineseAnalyzer
from whoosh.fields import TEXT, Schema

schema = Schema(body=TEXT(analyzer=ChineseAnalyzer(), multitoken_query="phrase"))
```

If the library is missing, the first use raises `ImportError` with the
`pip install whoosh-ng[<extra>]` hint.

#### Fallback in `MultiLanguageAnalyzer`

For the languages `zh`, `ja` and `ko`, `MultiLanguageAnalyzer`
(`whoosh_modern.linguistics.analyzers`) uses the matching analyzer above when
jieba, janome or kiwipiepy is installed. Otherwise it falls back to
`CJKAnalyzer` (bigrams), so it works without any extra. The choice is made on
first use.

#### Version warning when reopening an index

Each tokenizer records the version of its library (for Korean, also of
`kiwipiepy_model`) when it is created, and that version is saved with the
schema. When the index is opened again with a different version installed, a
`SegmenterVersionWarning` (a `UserWarning`) is issued: a new dictionary may cut
words differently than the indexed terms, so queries can miss documents. After
upgrading a dictionary library, re-index your documents.

```python
import warnings
from whoosh.analysis.segmenters import SegmenterVersionWarning

# make a version mismatch an error instead of a warning
warnings.simplefilter("error", SegmenterVersionWarning)
```

### Double Metaphone for Phonetic Matching

```python
from whoosh.analysis import RegexTokenizer, DoubleMetaphoneFilter

analyzer = RegexTokenizer() | DoubleMetaphoneFilter()
```

## Query-Side Stemming

The analyzer is applied at both index time and query time (via the query
parser), so stemming is automatically applied to search terms:

```python
from whoosh.qparser import QueryParser

# If the index uses stemming, queries are stemmed too
qp = QueryParser("content", schema=ix.schema)
q = qp.parse("running cats")  # Will match "run", "cat", etc.
```

## N-gram Analysis

For substring and prefix matching, use N-gram analyzers:

```python
from whoosh.analysis import NgramWordAnalyzer

analyzer = NgramWordAnalyzer(minsize=2, maxsize=4)
schema = fields.Schema(content=fields.TEXT(analyzer=analyzer))
```

See the [N-grams Guide](ngrams.md) for more details.

## Modern Stemmer Providers (Whoosh-NG 2.0)

Whoosh-NG 2.0 introduces a plugin-style stemmer provider system with auto-detection, PyStemmer support, and language-specific analyzers. For full details (backends, `StemmingAnalyzer`, language analyzers, custom providers), see the [Stemmer Providers Guide](../modern/stemming-providers.md). This page covers the classic `whoosh.analysis` API only.
