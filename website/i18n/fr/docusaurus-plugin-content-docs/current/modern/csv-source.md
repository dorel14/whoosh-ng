---
title: "Source CSV : options, types et points de reprise"
sidebar_position: 75
---

# Source CSV : options, types et points de reprise

> **Module :** `whoosh_modern.data_sources.fast_csv` (`FastCSVSource`), `csv_options` (`CSVOptions`), `checkpoint` (`Checkpoint`, `FileCheckpointStore`)

`FastCSVSource` lit des fichiers délimités. Les valeurs par défaut se comportent
comme avant (en-tête sur la première ligne, aucune conversion, toutes les
valeurs en chaînes). Les options ci-dessous adaptent la source aux fichiers
réels : sans en-tête, guillemets, valeurs nulles, colonnes typées, lignes
invalides, parcours reprenables et recherche par identifiant.

## Options

```python
from whoosh_modern.data_sources.csv_options import CSVOptions
from whoosh_modern.data_sources.fast_csv import FastCSVSource

source = FastCSVSource(
    "orders.csv",
    delimiter=";",
    id_field="id",
    options=CSVOptions(null_values=("", "NULL"), on_bad_line="report", infer_types=True),
)
```

| Option | Défaut | Rôle |
|---|---|---|
| `delimiter` (argument de la source) | `","` | Un caractère, ou `"auto"` pour détecter `,` `;` tabulation ou `|`. Les fichiers `.tsv` et `.tab` utilisent la tabulation par défaut. |
| `decimal_separator` | `"."` | `","` lit `3,14` comme 3.14 ; `"auto"` vaut `","` quand le délimiteur est `;`. |
| `has_header` | `True` | La première ligne contient les noms de colonnes. Sans elle, les colonnes sont `column_1`, `column_2`... |
| `quotechar` | `"` | Caractère de guillemet (un seul caractère). |
| `escapechar` | `None` | Caractère d'échappement (un seul caractère). |
| `null_values` | `()` | Les cellules égales à l'une de ces chaînes deviennent `None`. |
| `date_format` | `None` | Format `strptime` des dates ; `None` signifie ISO 8601. |
| `on_bad_line` | `"lenient"` | `"lenient"` garde les lignes irrégulières (cellules en trop en `extra_N`) et les liste ; `"error"` lève une erreur ; `"skip"` ignore la ligne ; `"report"` l'ignore et la liste. |
| `on_bad_value` | `"reject"` | Avec `infer_types`, une valeur du mauvais type fait ignorer sa ligne (`"reject"`) ou reste du texte dans une ligne gardée (`"keep"`). |
| `type_tolerance` | `0.0` | Part des valeurs échantillonnées qui peuvent ne pas correspondre au type de leur colonne. `0.1` garde une colonne de nombres malgré quelques `n/a`. |
| `infer_types` | `False` | Détecte les colonnes bool, int, float, date et datetime et les convertit. |
| `discovery_sample_size` | `None` | Lignes utilisées pour la découverte ; `None` reprend `sample_size` (5 par défaut). |

Avec `DataSourceConfig`, mettez les mêmes clés dans `options` :

```python
DataSourceConfig(type="csv", path="orders.csv", options={"has_header": False, "on_bad_line": "skip"}).create()
```

Une option invalide lève `ConnectorConfigError` à la construction de la source.

## Fichiers CSV français / européens

Les fichiers exportés en France et dans une grande partie de l'Europe utilisent
`;` comme délimiteur et `,` comme séparateur décimal ; les fichiers anglo-saxons
utilisent `,` et `.`.

```python
source = FastCSVSource(
    "export.csv",
    delimiter="auto",            # détecte ; ici
    encoding="cp1252",           # export « CSV » d'Excel ; "utf-8" pour de l'UTF-8
    options=CSVOptions(decimal_separator="auto", infer_types=True),  # "3,14" -> 3.14
)
source.delimiter_info()
# {'configured': 'auto', 'delimiter': ';', 'method': 'sniffer', 'ambiguous': False}
```

- **`delimiter="auto"`** lit les 64 premiers Ko (100 lignes au plus) et demande à
  `csv.Sniffer` de choisir entre `,` `;` tabulation et `|`. Sa réponse n'est
  retenue que si l'échantillon se découpe en un même nombre de colonnes (au moins
  deux) sur 80 % des lignes et qu'aucun autre candidat ne fait aussi bien ; sinon
  le candidat au nombre de colonnes le plus régulier l'emporte. Si aucun n'est
  régulier (fichier à une colonne, fichier vide, égalité comme `a,b;c`), la source
  retombe sur `,` et `delimiter_info()["ambiguous"]` vaut `True` : montrez-le à
  l'utilisateur et laissez-le fixer le délimiteur. `metadata()` donne `delimiter`
  (utilisé), `delimiter_configured` et `delimiter_detected`.
- Le défaut reste `","` pour ne pas changer les configurations existantes ;
  `"auto"` est optionnel. Avec `DataSourceConfig`, le défaut `","` cède devant une
  extension `.tsv` ou `.tab` ; tout autre délimiteur explicite l'emporte.
- **TSV :** utilisez un fichier `.tsv` / `.tab`, `delimiter="\t"`, ou
  `type="tsv"` dans une configuration (même classe, délimiteur tabulation, mêmes
  options).
- **Virgule décimale :** avec `decimal_separator=","`, `3,14` est un flottant et
  une cellule contenant un point (`1.5`, `1.234,5`) n'est pas lue comme un nombre.
  Les séparateurs de milliers ne sont pas gérés.
- **Encodage :** l'export « CSV » d'Excel est le plus souvent en `cp1252`. Une
  marque d'ordre des octets UTF-8 est ignorée de façon transparente avec
  `encoding="utf-8"` (ou `"utf-8-sig"`).

## Lignes invalides

Une ligne est invalide quand son nombre de champs diffère de l'en-tête, quand
elle ne peut pas être analysée (par exemple un guillemet isolé) ou, avec
`infer_types`, quand une valeur ne correspond pas au type de sa colonne. Le mode par défaut
`"lenient"` garde les lignes irrégulières : l'en-tête définit les colonnes. Une
ligne courte ne donne que les colonnes présentes (les autres sont absentes, pas
vides). Une ligne longue est conservée en entier : chaque cellule au-delà de
l'en-tête devient un champ `extra_1`, `extra_2`... dans l'ordre (sans
soulignement initial, Whoosh l'interdit). Si l'en-tête a déjà une colonne
`extra_1`, le prochain numéro libre est utilisé : une vraie colonne n'est jamais
écrasée. `get`, `iter_changes` et `discover_schema` (en texte, si l'échantillon
contient des lignes longues) incluent ces champs. Rien n'est levé, et les deux
types de lignes sont comptés et listés dans le rapport. Pour les nouveaux
pipelines, préférez `"report"` ou `"error"`. Les
lignes vides sont ignorées. Après un parcours, `source.bad_line_report()` donne
`rows_read`, `bad_count` et, avec `on_bad_line="report"` ou `"lenient"`, les 1000 premières
lignes en cause (`line`, `reason`, `raw`). `document_count()`, l'échantillonnage
et l'index de `get` ignorent les lignes invalides sans bruit.

Un fichier qui ne peut pas être décodé avec `encoding` lève toujours
`DataSourceError`.

## Découverte des types

Avec `infer_types=True`, `discover_schema()` examine `discovery_sample_size`
lignes (montez à 100 ou plus si les premières lignes ne sont pas représentatives)
et donne à chaque colonne le type le plus étroit accepté par toutes ses valeurs :

| Valeurs | Type | Champ Whoosh |
|---|---|---|
| `true` / `false` | bool | `BOOLEAN` |
| `12`, `-3` | int | `NUMERIC(int)` |
| `1.5`, `2e3`, entiers et flottants mêlés | float | `NUMERIC(float)` |
| `2024-01-02` | date | `DATETIME` |
| `2024-01-02T10:00:00`, ou `date_format` avec une heure | datetime | `DATETIME` |
| tout le reste | texte | comme avant |

Les nombres à zéro initial (`007`) restent du texte : identifiants et codes
postaux ne sont pas altérés. Les cellules vides sont ignorées à l'inférence et
deviennent `None`. Les dates sont renvoyées en `datetime` (minuit pour une date).
`source.column_types()` donne le type découvert de chaque colonne. Les colonnes
de `overrides` l'emportent toujours et ne sont pas converties. Une valeur qui ne
correspond plus à sa colonne plus loin dans le fichier est une ligne invalide.

## Recherche par identifiant

`get(doc_id)` construit à la première utilisation un index identifiant vers
décalage en octets (un passage, mémoire proportionnelle au nombre
d'identifiants), puis se place directement sur la ligne. L'index est reconstruit
quand le fichier change. Les identifiants sont comparés comme chaînes. Pour un
identifiant dupliqué, la première ligne l'emporte ; `duplicate_ids()` les liste.

## Parcours reprenables et points de reprise

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore

store = FileCheckpointStore(".checkpoints")
for doc in source.scan_from(store=store, key="orders"):
    writer.add(doc)
```

Un `Checkpoint` contient le `offset` en octets, le numéro de `line`, le dernier
`cursor` incrémental, un `tie_break` et des données libres `extra`.
`FileCheckpointStore` écrit un fichier JSON par clé de façon atomique (fichier
temporaire, flush, `os.replace`) : un arrêt brutal ne laisse jamais un fichier
à moitié écrit. Implémentez le protocole `CheckpointStore` (`load`, `save`,
`delete`) pour stocker les points de reprise ailleurs.

`scan_from` reprend après le point de reprise enregistré, sauvegarde tous les
`save_every` documents (1000 par défaut) et à la fin ou à la fermeture du
générateur. Le point de reprise couvre les documents que vous avez terminés : le
document en cours lors d'un arrêt est livré à nouveau (au moins une fois),
rendez donc l'indexation idempotente, par exemple avec `id_field`. Un point de
reprise est refusé par `DataSourceError` si le fichier a été remplacé (sa
première ligne a changé) ou tronqué ; ajouter des lignes est permis. Les
décalages demandent un encodage où le saut de ligne tient sur un octet (UTF-8,
Latin-1... mais pas UTF-16) ; `capabilities_of` signale `CHECKPOINT` et
`GET_BY_ID` en conséquence.

## Lectures incrémentales

Renseignez `incremental_field`, puis appelez `iter_changes(since)`. `since`
vaut `None` (tout), une valeur (strictement après) ou un tuple `(valeur, ligne)`
ou un `Checkpoint` (strictement après cette position). Les nombres, les dates
ISO et les dates au `date_format` se comparent comme tels, les autres valeurs
comme du texte. Les lignes qui partagent la même valeur sont ordonnées par
ligne : un passage interrompu au milieu d'un groupe d'horodatages égaux ne perd
ni ne répète rien :

```python
changes = list(source.iter_changes(None))
saved = source.checkpoint          # plus grand (valeur, ligne) vu
later = list(source.iter_changes(saved))
```

Tout le fichier est lu à chaque fois et les lignes n'ont pas besoin d'être
triées. Un fichier CSV ne montre pas les suppressions : aucune n'est signalée.
`incremental_field` doit être une colonne (sinon `DataSourceError`) et
`validate()` le vérifie.

## Notes de comportement

- Les lignes irrégulières restent tolérées par défaut (`on_bad_line="lenient"`) ;
  les lignes longues gardent maintenant leurs cellules en trop en champs `extra_N`
  au lieu de les perdre.
- Corrections : les lignes vides ne produisent plus de documents vides, et
  `iter_changes` ne renvoyait rien ; il filtre maintenant sur
  `incremental_field`. `INCREMENTAL` n'est signalé que si `incremental_field` est
  renseigné.
- `FastCSVSource` implémente maintenant `get` et signale donc `GET_BY_ID` ; les
  identifiants sont des chaînes, sauf conversion par `infer_types`.

## Voir aussi

- [Contrat des sources et registre de connecteurs](./data-source-manager.md) — contrat commun à toutes les sources
- [Source SQLAlchemy asynchrone](./data-sources-async.md) — source base de données asynchrone
- [Sources de données](../examples/data-sources.md) — exemples pour chaque source
