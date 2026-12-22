---
title: "Benchmarks de performance"
sidebar_position: 64
---

# Benchmarks de performance

Quelle est la vitesse de whoosh-NG face au Whoosh 2.7 d'origine ? Cette page décrit une campagne reproductible qui exécute les mêmes charges sous les deux moteurs. Les résultats ont été mesurés sur une machine au repos (voir [Résultats](#résultats)).

> **Script :** `benchmark/perf_campaign.py` (lanceur : `benchmark/run_perf_campaign.py`)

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

## Résultats

Mesurés sur une machine au repos le 22/12/2026 : Intel Core i7-1065G7 (8 threads), 15,7 Go de RAM, Windows 11, Python 3.12.10. whoosh-NG 7.1.0 (git `4ac79b61d4`) contre Whoosh 2.7.4 (PyPI). Tailles 20 000 et 50 000 documents, 5 passes (3 pour 50 000), graine 20260101, 10 commits pour le cas par lots. Médiane avec [min-max] entre crochets ; les lignes de recherche donnent les médianes P50 / P95 / P99 (min-max dans les fichiers bruts). Le ratio est whoosh-NG / Whoosh 2.7 : au-dessus de 1 favorise whoosh-NG pour les débits, en dessous pour les temps, latences et tailles.

| Mesure | Unité | whoosh-NG | Whoosh 2.7 | Ratio NG/2.7 |
|---|---|---|---|---|
| Indexation 20 000 docs, un commit | docs/s | 1 548 [1 138-1 580] | 932 [794-960] | 1,66 |
| Indexation 20 000 docs, 10 commits | docs/s | 1 385 [1 237-1 525] | 735 [735-748] | 1,89 |
| Indexation 50 000 docs, un commit | docs/s | 1 677 [1 522-1 714] | 638 [625-641] | 2,63 |
| Indexation 50 000 docs, 10 commits | docs/s | 1 570 [1 435-1 599] | 816 [815-838] | 1,92 |
| Temps de commit, 20 000 docs, un commit | s | 6,33 [5,56-8,27] | 15,51 [15,24-17,43] | 0,41 |
| Temps de commit, 50 000 docs, un commit | s | 13,50 [13,04-15,26] | 50,32 [49,42-51,18] | 0,27 |
| Temps d'optimisation, 20 000 docs, un commit | s | 10,63 [8,15-15,91] | 33,05 [32,77-38,25] | 0,32 |
| Temps d'optimisation, 50 000 docs, un commit | s | 21,47 [19,21-21,73] | 76,95 [76,58-77,20] | 0,28 |
| Taille de l'index, 50 000 docs, après optimisation | Mo | 30,4 [30,4-30,4] | 55,2 [55,2-55,2] | 0,55 |
| Recherche terme, P50 / P95 / P99 | ms | 2,39 / 33,61 / 43,56 | 4,49 / 61,65 / 79,15 | 0,53 / 0,55 / 0,55 |
| Recherche multi-termes, P50 / P95 / P99 | ms | 2,19 / 22,06 / 75,72 | 4,55 / 39,37 / 149,79 | 0,48 / 0,56 / 0,51 |
| Recherche phrase, P50 / P95 / P99 | ms | 1,44 / 64,13 / 101,56 | 2,49 / 125,01 / 208,59 | 0,58 / 0,51 / 0,49 |
| Recherche préfixe, P50 / P95 / P99 | ms | 2,93 / 29,42 / 46,89 | 3,16 / 45,30 / 74,39 | 0,93 / 0,65 / 0,63 |
| Recherche joker, P50 / P95 / P99 | ms | 4,77 / 57,80 / 67,45 | 5,08 / 176,95 / 226,97 | 0,94 / 0,33 / 0,30 |
| Recherche facettes, P50 / P95 / P99 | ms | 2,00 / 69,66 / 95,74 | 3,26 / 109,75 / 157,55 | 0,61 / 0,63 / 0,61 |
| Recherche tri, P50 / P95 / P99 | ms | 1,15 / 37,78 / 49,01 | 1,71 / 52,59 / 74,06 | 0,67 / 0,72 / 0,66 |
| Pic du working set, 50 000 docs, un commit | Mo | 748,2 | 395,2 | 1,89 |

Là où whoosh-NG est moins bon : l'indexation de 50 000 documents en un seul commit atteint un pic de 748 Mo de working set contre 395 Mo pour Whoosh 2.7 (x1,89). La cause est l'estimation de taille du pool de postings : whoosh-NG compte environ 64 octets de surcoût par posting alors qu'un posting en occupe environ 150 (Whoosh 2.7 utilise 150), donc il vide ses runs triés sur disque plus tard que `limitmb` ne l'indique. C'est le prix de la vitesse : un comptage honnête ramenait le pic à environ 420 Mo mais l'indexation passait d'environ 2 100 à 1 500 docs/s, l'estimation n'a donc pas été modifiée. Le levier est `limitmb` : avec `ix.writer(limitmb=128)` le même travail pointe à environ 440 Mo pour environ 1 500 docs/s, et `limitmb=32` à environ 175 Mo. Deux médianes de recherche sont proches de la parité (préfixe P50 x0,93, joker P50 x0,94).

**Cohérence.** Les nombres de documents et de résultats sont identiques dans les deux moteurs pour chaque requête, et le top-10 est identique pour les 40 requêtes comparées de type terme, multi-termes et phrase.

**Extras whoosh-NG** (sans équivalent Whoosh 2.7) : `BatchIndexWriter`, 20 000 docs : 2 021 docs/s [1 999-2 047]. Cache d'analyseur, 20 000 valeurs courtes : 0 194 s sans, 0 024 s avec (x8,07, taux de succès 0 963). `StemmingAnalyzer`, 5 000 corps : 0 436 s sans cache, 0 437 s avec (aucun gain).

Données brutes : [`perf_campaign_compare_2026-12-22.md`](https://github.com/dorel14/whoosh-NG/blob/dev/benchmark/results/perf_campaign_compare_2026-12-22.md) (tous les chiffres, dont les tailles à 10 commits) et les fichiers JSON voisins dans `benchmark/results/`.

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
