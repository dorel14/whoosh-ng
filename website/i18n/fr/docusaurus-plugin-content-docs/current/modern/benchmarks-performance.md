---
title: "Benchmarks de performance"
sidebar_position: 64
---

# Benchmarks de performance

Quelle est la vitesse de whoosh-NG face au Whoosh 2.7 d'origine ? Cette page décrit une campagne reproductible qui exécute les mêmes charges sous les deux moteurs. Les résultats sont en attente : ils doivent être mesurés sur une machine au repos, et aucun chiffre n'est publié ici d'ici là.

> **Script :** `benchmark/perf_campaign.py` (lanceur : `benchmark/run_perf_campaign.py`)

:::note
Résultats en attente : à mesurer sur une machine au repos. Des temps relevés sur une machine occupée n'ont pas de sens, donc aucun n'est listé.
:::

## Ce qui est mesuré

Les charges n'utilisent que l'API commune à Whoosh 2.7 et au cœur de whoosh-NG (`create_in`, `add_document`, `commit`, `searcher.search`, `QueryParser`, `whoosh.sorting`) : le même fichier tourne sous les deux.

| Mesure | Détail |
|---|---|
| Débit d'indexation | docs/s sur un jeu synthétique déterministe, un commit et 10 commits |
| Temps de commit | temps passé dans `commit()` |
| Temps d'optimisation | `optimize()` après les commits multiples |
| Latence de recherche | P50 / P95 / P99 sur 100 requêtes fixes par famille : terme, multi-termes, phrase, préfixe, joker, facettes, tri |
| Taille de l'index | sur disque, avant et après optimisation |
| Mémoire maximale | pic du working set d'un processus neuf (psutil) |

Chaque mesure a un échauffement puis plusieurs passes chronométrées ; le rapport donne la médiane et l'écart min / max. Les extras propres à whoosh-NG (`BatchIndexWriter`, cache d'analyseur, cache du stemmer) sont dans une section séparée.

## Contrôles de cohérence

Le lanceur vérifie que les deux moteurs indexent le même nombre de documents et renvoient les mêmes nombres de résultats pour chaque requête contrôlée, et liste toute divergence.

## Reproduire

Les deux paquets s'appellent `whoosh` : chaque moteur tourne dans son propre interpréteur. Le lanceur utilise votre environnement whoosh-NG et crée un venv isolé avec Whoosh 2.7.4 (`uv` requis).

```bash
python benchmark/run_perf_campaign.py --sizes 20000,50000 --runs 5 --runs-large 3
```

Il écrit `perf_campaign_<moteur>_<date>.json` et `perf_campaign_compare_<date>.md` dans `benchmark/results/`. Pour un seul moteur : `python benchmark/perf_campaign.py --sizes 20000 --runs 5`.

## Limites

- Une seule machine, Python pur, un seul processus : les résultats donnent des ordres de grandeur, pas des garanties.
- Texte synthétique (fréquences de mots de type Zipf) ; les corpus réels se comportent autrement.
- Fermez les autres programmes avant de mesurer.
