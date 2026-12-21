---
title: "Jeux de données d'application"
sidebar_position: 75
---

# Jeux de données d'application

Un `manifest.yaml` décrit un jeu de données public pour une démo ou un benchmark sans embarquer les données brutes : leur origine, leur licence, les fichiers avec leur sha256, la façon de les échantillonner, et éventuellement des requêtes et des jugements de pertinence. Le chargeur valide le manifeste, télécharge chaque fichier dans un cache en vérifiant son checksum, choisit un échantillon déterministe par palier de taille, l'indexe et produit un rapport de pertinence.

> **Module:** `whoosh_modern.appdata`

Ce n'est pas `whoosh_modern.datasets`, qui stocke des spécifications de mapping enregistrées. Les jeux de données eux-mêmes ont vocation à vivre dans un dépôt séparé ; ce dépôt ne contient que le format et le chargeur.

## Manifeste

```yaml
name: ecommerce-tiny
date: 2026-12-21            # date de téléchargement ou d'épinglage
source:
  url: https://example.org/project
  commit: 0123abc           # ou version: épingle les données exactes
license:
  name: MIT
  attribution: "Data by Example Project"
  redistribution_reviewed: false
  notes: Vérifié sur les fichiers exacts, pas seulement sur le dépôt.
files:
  - {name: products.csv, url: "https://example.org/products.csv", sha256: "<64 hex>"}
  - {name: queries.tsv,  url: "https://example.org/queries.tsv",  sha256: "<64 hex>"}
  - {name: qrels.txt,    url: "https://example.org/qrels.txt",    sha256: "<64 hex>"}
documents: products.csv     # un des fichiers ; json, jsonl, csv ou parquet
id_field: product_id
preprocessing: ["lignes sans titre supprimées"]
sampling:
  seed: 42
  tiers: {small: 5000, medium: 100000}
queries: queries.tsv        # optionnel
qrels: qrels.txt            # optionnel
schema: {}                  # indice de mapping libre
```

Un champ manquant ou invalide lève `ManifestError` avec le chemin du champ. Les noms de fichiers doivent être de simples noms (sans répertoire), les checksums de 64 caractères hexadécimaux, et `documents`, `queries` et `qrels` doivent désigner un fichier listé.

## Utilisation

```python
from whoosh.filedb.filestore import FileStorage
from whoosh_modern.appdata import evaluate_dataset, import_dataset, load_manifest

manifest = load_manifest("manifest.yaml")
import_dataset(manifest, "small", "cache/", lambda schema: FileStorage("ix").create_index(schema))
report = evaluate_dataset(manifest, "cache/", my_search_function)  # liste d'ids par texte de requête
```

- `fetch_file(entry, cache_dir)` accepte les URL `https://`, `file://` ou des chemins locaux, vérifie le sha256 et lève `ChecksumError` en cas d'écart (le téléchargement est écarté). Les fichiers téléchargés sont seulement hachés et lus comme des données, jamais exécutés.
- `sample_documents(docs, id_field, size, seed)` garde les documents dont `sha256("seed:id")` est le plus petit. Le résultat ne dépend ni de l'ordre d'entrée, ni de la plateforme, ni de la version de Python, et un petit palier est inclus dans un plus grand.
- `import_dataset` utilise les sources JSON/JSONL, CSV et Parquet existantes et stocke le champ id comme `ID` unique stocké.
- Les requêtes sont des lignes `query_id<TAB>texte` ; les qrels suivent le format TREC ou BEIR lu par `whoosh_modern.evaluation.load_qrels`.

## Liste de contrôle des licences

- Ne jamais versionner de données brutes tierces : versionnez des manifestes et des scripts de téléchargement avec checksums.
- Vérifier la licence des fichiers exacts téléchargés, pas seulement celle du dépôt.
- Noter l'attribution à afficher et si la redistribution a été examinée.
- Épingler un commit ou une version et noter la date de téléchargement.
