---
title: "Découverte de schéma"
sidebar_position: 247
---

# Découverte de schéma

La découverte de schéma infère un schéma Whoosh à partir des métadonnées de résultats ou d'échantillons de documents.

## Depuis les métadonnées de colonnes

```python
from whoosh_modern.schema_discovery import SchemaDiscovery
import sqlite3

conn = sqlite3.connect("benchmark/benchmark_data.db")
cursor = conn.cursor()
cursor.execute("PRAGMA table_info(reuters_articles)")
columns = [(row[1], row[2]) for row in cursor.fetchall()]

schema = SchemaDiscovery.from_result_set(columns)
```

## Depuis des échantillons de documents

```python
from whoosh_modern.data_sources.sql import SQLSource

source = SQLSource(connection=conn, query="SELECT * FROM reuters_articles LIMIT 10", allow_free_query=True)
docs = list(source.iter_documents())[:10]
schema = SchemaDiscovery.from_sample(docs)
```

### Options des champs

Par défaut `from_sample` renvoie des champs avec leurs options par défaut (rien
n'est stocké). Les options nommées construisent chaque champ déduit avec les
réglages voulus, pour utiliser le schéma tel quel à la création de l'index :

```python
from whoosh.analysis import CharsetFilter, StandardAnalyzer
from whoosh.support.charset import accent_map

schema = SchemaDiscovery.from_sample(
    docs,
    stored=True,                                      # tous les champs stockés
    text_analyzer=StandardAnalyzer() | CharsetFilter(accent_map),  # champs TEXT
    keyword_options={"commas": True, "lowercase": True},           # champs KEYWORD
)
```

Avec l'une de ces options, les champs `NUMERIC` gardent le type numérique déduit
(`2.5` donne `NUMERIC(float)`). `from_sample_optimized` accepte les mêmes
options. Les `overrides` restent prioritaires sur la déduction.

## Détection du champ ID

```python
id_field = SchemaDiscovery.detect_id_field(dict(schema))
```

## Détection des doublons

`from_result_set` lève `SchemaDiscoveryError` sur les noms de colonnes dupliqués.

## Schéma contractuel

L'inférence devine ; un contrat déclare. Déclarez les types qui comptent et
laissez la découverte gérer le reste. Les surcharges l'emportent toujours sur
l'inférence.

```python
from whoosh_modern.data_sources.json import JSONSource

source = JSONSource(
    "songs.json",
    overrides={"genre": "text", "year": "numeric"},  # alias ou instances de champ
    exclude=["internal_notes"],
)
```

Alias : `text`, `keyword`, `id`, `numeric`, `datetime`, `boolean`, `stored`. Une
surcharge portant sur une colonne inconnue lève `ValueError` en listant les
colonnes disponibles. `SchemaDiscovery.from_sample`, `from_result_set` et
`apply_contract` acceptent les mêmes arguments `overrides` / `exclude` ;
`SearchApplication(fields=...)` et `SearchView(fields=...)` acceptent aussi les alias.

À l'indexation, chaque valeur est convertie vers le type de champ déclaré
(`"1999"` devient `1999` pour NUMERIC, les chaînes ISO deviennent `datetime`
pour DATETIME), ce qui rend les intervalles numériques utilisables. Une valeur
non convertible lève `ValidationError`.

### Détecter la dérive de schéma

```python
from whoosh_modern.schema_discovery import compare_schemas, schema_fingerprint

schema_fingerprint(schema)          # sha256 stable, indépendant de l'ordre des champs
diff = compare_schemas(old, new)    # SchemaDiff(added, removed, changed)
print(diff.summary())
```

Quand `SearchApplication` ouvre un index existant dont le schéma diffère du
schéma configuré, `on_schema_change` décide du comportement :

| Valeur | Comportement |
|---|---|
| `"error"` (défaut) | lève `SchemaMismatchError` (le diff est dans `exc.diff`) |
| `"rebuild"` | recrée l'index avec le nouveau schéma |
| `"warn"` | journalise un avertissement et conserve l'index existant |
| `"ignore"` | conserve l'index existant silencieusement |
