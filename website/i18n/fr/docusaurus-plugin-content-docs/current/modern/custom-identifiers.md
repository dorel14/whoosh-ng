---
sidebar_label: Identifiants personnalisés
title: Identifiants personnalisés et plugins d'analyseurs
---

# Identifiants personnalisés et plugins d'analyseurs

Votre entreprise a ses propres codes : références produit, emplacements d'entrepôt, numéros de contrat. Ils se cherchent comme les [identifiants que whoosh-NG connaît](structured-identifiers.md), de trois façons :

| Vous avez | Utilisez |
|---|---|
| un code de forme fixe | une définition, sans écrire d'analyseur |
| une règle qu'une définition ne sait pas dire | une classe |
| plusieurs applications qui en ont besoin | un paquet |

## Tutoriel 1 : une référence produit

`VIS-M6-20` s'écrit aussi `vis m6 20`. On cherche la référence entière, ou la famille.

```python
from whoosh.fields import TEXT, Schema
from whoosh_modern.analysis.structured import StructuredAnalyzerBuilder

reference = (
    StructuredAnalyzerBuilder("product_reference", "Référence produit")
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

La même définition est du simple JSON, pour un fichier de configuration ou le mapping d'un dataset (analyseur `custom`, option `definition`). Rien n'y est exécuté :

```json
{
  "name": "product_reference",
  "normalize": [{"op": "strip"}, {"op": "upper"}, {"op": "remove", "characters": " -"}],
  "pattern": "(?P<family>[A-Z]{3})(?P<diameter>M\\d{1,2})(?P<length>\\d{2,3})",
  "searchable": ["family"],
  "facet": "family"
}
```

| Clé | Rôle |
|---|---|
| `normalize` | opérations dans l'ordre : `strip`, `upper`, `lower`, `remove` (`characters`), `replace` (`old`, `new`), `remove_prefix`, `remove_suffix`, `add_prefix`, `add_suffix` (`text`), `zero_pad` (`length`) |
| `pattern` | forme du code entier ; ses groupes nommés sont des composants |
| `components` | d'autres composants, trouvés chacun par une expression |
| `length`, `charset`, `checksum` | d'autres contrôles ; `charset` : `digits`, `letters`, `alphanumeric` ; `checksum` : `gs1`, `luhn`, `mod97` |
| `searchable`, `facet` | composants trouvés par leur seule valeur, et celui qui regroupe bien les valeurs |
| `sensitive` | `true` pour un code privé : préfixes, jokers et intervalles ne trouvent rien |

Une définition fausse est refusée à la lecture, avec la raison. De même pour une expression qui pourrait ne jamais finir, comme `(a+)+` ou quatre répétitions sans limite : donnez des longueurs, `[A-Z]{1,10}` au lieu de `[A-Z]+`. Les valeurs sont limitées à 256 caractères.

## Tutoriel 2 : un emplacement d'entrepôt

`WH-01 A-123` est le site 01, l'allée A, le rack 123. Enregistrez la définition pour l'utiliser par son nom, dans tous les mappings :

```python
from whoosh_modern.analysis.structured import StructuredAnalyzerBuilder, get_registry

location = (
    StructuredAnalyzerBuilder("warehouse_location", "Emplacement")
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

Le second champ est une facette par site.

## Tutoriel 3 : un code avec sa propre lettre de contrôle

Un bac est un numéro et une lettre calculée à partir de lui. Cette règle demande une classe :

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

Ne redéfinissez que le nécessaire. Mettez des codes dans les erreurs, jamais la valeur : elle peut être privée. Si une méthode lève une exception, la valeur est indexée telle quelle et le journal nomme l'analyseur.

## Depuis des exemples, et depuis Studio

`sketch_from_examples()` propose la forme d'un code à partir de quelques valeurs, partie par partie ; c'est ce que [Search Studio](studio.md#décrire-vos-propres-codes) montre dans son mode simple. Un `DefinitionStore` garde les définitions dans un dossier, et les enregistre :

```python
from whoosh_modern.analysis.structured import DefinitionStore, get_registry, sketch_from_examples

sketch = sketch_from_examples(["WH-01 A-123", "WH-02 B-007", "WH-01 C-040"])
store = DefinitionStore("workspace/codes")
store.save(sketch.definition("warehouse_location", "Emplacement"))

store.load()  # au démarrage d'une application
get_registry().create("warehouse_location").validate("wh 02 b-007").valid  # True
```

## Le partager dans un paquet

```toml
[project.entry-points."whoosh_ng.plugins.analyzers"]
warehouse = "my_package:plugin"
```

```python
from whoosh_modern.analysis.structured import AnalyzerPlugin

plugin = AnalyzerPlugin(
    name="warehouse",
    version="1.0.0",
    analyzers=(location, BinAnalyzer),  # définitions et classes
    min_version="8.0",
)
```

Installer un paquet ne l'exécute pas. Nommez les plugins à charger, dans le code ou dans l'environnement :

```python
from whoosh_modern.analysis.structured import get_registry, installed_plugins, load_plugins

installed_plugins()  # noms et versions, rien n'est importé
load_plugins(get_registry(), ["warehouse"])
```

```bash
WHOOSH_NG_ANALYZER_PLUGINS=warehouse,other   # ou "all"
```

Un plugin est ajouté en entier ou pas du tout, et ne remplace jamais un analyseur existant. Un paquet complet se trouve dans [`examples/whoosh-ng-analyzer-warehouse`](https://github.com/dorel14/whoosh-ng/tree/dev/examples/whoosh-ng-analyzer-warehouse).

:::note Versions
Un index garde son analyseur avec la version qui l'a créé. Si le premier nombre de `version` change, l'ouverture de l'index écrit un avertissement : changez-le quand les index existants doivent être reconstruits.
:::
