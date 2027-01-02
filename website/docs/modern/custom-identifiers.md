---
sidebar_label: Custom identifiers
title: Custom identifiers and analyzer plugins
---

# Custom identifiers and analyzer plugins

Your company has its own codes: product references, warehouse locations, contract numbers. They can be searched like the [identifiers that whoosh-NG knows](structured-identifiers.md), in three ways:

| You have | Use |
|---|---|
| a code with a fixed form | a definition, without writing an analyzer |
| a rule that a definition cannot say | a class |
| several applications that need it | a package |

## Tutorial 1: a product reference

`VIS-M6-20` is also typed `vis m6 20`. People look for the whole reference, or for the family.

```python
from whoosh.fields import TEXT, Schema
from whoosh_modern.analysis.structured import StructuredAnalyzerBuilder

reference = (
    StructuredAnalyzerBuilder("product_reference", "Product reference")
    .strip()
    .uppercase()
    .remove(" -")
    .pattern(r"(?P<family>[A-Z]{3})(?P<diameter>M\d{1,2})(?P<length>\d{2,3})")
    .search_by("family")
    .facet("family")
    .build()
)
reference.analyze("vis m6 20").components
# {'family': 'VIS', 'diameter': 'M6', 'length': '20'}

schema = Schema(reference=TEXT(analyzer=reference, phrase=False, stored=True))
```

The same definition is plain JSON, for a configuration file or the mapping of a dataset (analyzer `custom`, option `definition`). Nothing in it is executed:

```json
{
  "name": "product_reference",
  "normalize": [{"op": "strip"}, {"op": "upper"}, {"op": "remove", "characters": " -"}],
  "pattern": "(?P<family>[A-Z]{3})(?P<diameter>M\\d{1,2})(?P<length>\\d{2,3})",
  "searchable": ["family"],
  "facet": "family"
}
```

| Key | Meaning |
|---|---|
| `normalize` | operations in order: `strip`, `upper`, `lower`, `remove` (`characters`), `replace` (`old`, `new`), `remove_prefix`, `remove_suffix`, `add_prefix`, `add_suffix` (`text`), `zero_pad` (`length`) |
| `pattern` | form of the whole code; its named groups are components |
| `components` | more components, each found by an expression |
| `length`, `charset`, `checksum` | more checks; `charset`: `digits`, `letters`, `alphanumeric`; `checksum`: `gs1`, `luhn`, `mod97` |
| `searchable`, `facet` | components found by their value alone, and the one that groups values well |
| `sensitive` | `true` for a private code: prefixes, wildcards and ranges find nothing |

A wrong definition is refused when it is read, with the reason. So is an expression that could run for ever, such as `(a+)+` or four open-ended repetitions: give lengths, `[A-Z]{1,10}` instead of `[A-Z]+`. Values are limited to 256 characters.

## Tutorial 2: a warehouse location

`WH-01 A-123` is site 01, aisle A, rack 123. Register the definition to use it by name, in every mapping:

```python
from whoosh_modern.analysis.structured import StructuredAnalyzerBuilder, get_registry

location = (
    StructuredAnalyzerBuilder("warehouse_location", "Warehouse location")
    .strip()
    .uppercase()
    .remove(" -")
    .pattern(r"WH(?P<site>\d{2})(?P<aisle>[A-Z])(?P<rack>\d{3})")
    .facet("site")
    .definition()
)
get_registry().define(location)
```

```python
from whoosh_modern.datasets.mapping import FieldMapping

FieldMapping("loc", role="text", analyzer="warehouse_location")
FieldMapping("loc", target="loc_site", role="keyword", analyzer="warehouse_location", component="site")
```

The second field is a facet by site.

## Tutorial 3: a code with its own check letter

A bin is a number and a letter computed from it. That rule needs a class:

```python
from whoosh_modern.analysis.structured import StructuredAnalyzer, ValidationResult


class BinAnalyzer(StructuredAnalyzer):
    name = "warehouse_bin"
    searchable = ("number",)
    letters = "ABCDEFGHJKLMNPRSTUVWXYZ"

    def normalize(self, value):
        return value.strip().upper().replace("-", "")

    def validate(self, value):
        text = self.normalize(value)
        if not text[:-1].isdigit():
            return ValidationResult.invalid("format")
        if self.letters[int(text[:-1]) % 23] != text[-1]:
            return ValidationResult.invalid("check_digit")
        return ValidationResult.ok()

    def extract(self, value):
        return {"number": self.normalize(value)[:-1]}
```

Override only what you need. Put codes in errors, never the value: it may be private. If a method raises, the value is indexed as it is and the log names the analyzer.

## From examples, and from Studio

`sketch_from_examples()` proposes the form of a code from some values, part by part; it is what [Search Studio](studio.md#describe-your-own-codes) shows in its simple form. A `DefinitionStore` keeps the definitions in a directory, and registers them:

```python
from whoosh_modern.analysis.structured import DefinitionStore, get_registry, sketch_from_examples

sketch = sketch_from_examples(["WH-01 A-123", "WH-02 B-007", "WH-01 C-040"])
store = DefinitionStore("workspace/codes")
store.save(sketch.definition("warehouse_location", "Warehouse location"))

store.load()  # at the start of an application
get_registry().create("warehouse_location").validate("wh 02 b-007").valid  # True
```

## Share it as a package

```toml
[project.entry-points."whoosh_ng.plugins.analyzers"]
warehouse = "my_package:plugin"
```

```python
from whoosh_modern.analysis.structured import AnalyzerPlugin

plugin = AnalyzerPlugin(
    name="warehouse",
    version="1.0.0",
    analyzers=(location, BinAnalyzer),  # definitions and classes
    min_version="8.0",
)
```

Installing a package does not run it. Name the plugins to load, in the code or in the environment:

```python
from whoosh_modern.analysis.structured import get_registry, installed_plugins, load_plugins

installed_plugins()  # names and versions, nothing is imported
load_plugins(get_registry(), ["warehouse"])
```

```bash
WHOOSH_NG_ANALYZER_PLUGINS=warehouse,other   # or "all"
```

A plugin is added whole or not at all, and never replaces an analyzer that exists. A complete package is in [`examples/whoosh-ng-analyzer-warehouse`](https://github.com/dorel14/whoosh-ng/tree/dev/examples/whoosh-ng-analyzer-warehouse).

:::note Versions
An index keeps its analyzer with the version it was made with. If the first number of `version` changes, opening the index logs a warning: change it when existing indexes must be rebuilt.
:::
