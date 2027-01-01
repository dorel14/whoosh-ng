---
title: "Évaluer la qualité de recherche dans Studio"
sidebar_position: 281
---

# Évaluer la qualité de recherche dans Studio

La page **Évaluer** (`/evaluate`, ou `/evaluate/<index>`) mesure la qualité de
une à quatre stratégies de recherche sur un jeu de requêtes jugées. Tous les
chiffres viennent de [`whoosh_modern.evaluation`](evaluation) : la page les
met en forme, elle ne calcule jamais de métrique.

## Jeu de requêtes

Donnez un fichier de requêtes (`.jsonl` BEIR avec `_id` et `text`, ou TSV
`id<TAB>texte`) et un fichier de qrels (TREC ou BEIR), puis appuyez sur
**Charger le jeu**.

- **Téléversement** : chaque fichier jusqu'à 20 Mo.
- **Chemins serveur** : seulement si Studio démarre avec `--eval-root DIR`
  (répétable). Le chemin est d'abord résolu, puis doit se trouver dans une
  racine : `..` et les liens symboliques qui sortent d'une racine sont refusés.

Le résumé donne le nombre de requêtes, combien sont jugées (au moins un
document pertinent), combien sont ignorées, et combien d'ids de documents des
qrels manquent dans l'index (jusqu'à 2000 ids vérifiés, chacun cherché dans le
champ identifiant indexé (`id`, sinon le seul champ stocké unique) ; sans ce champ la vérification est omise et la page le
dit). Beaucoup d'ids absents indiquent en général un mapping d'ids différent
entre l'index et les qrels.

## Stratégies et lancement

Définissez de une à quatre stratégies avec les mêmes contrôles que la page de
comparaison (mode, groupement des termes, fusion hybride, reranking) et
choisissez K (1 à 100, 10 par défaut). Le calcul tourne en tâche de fond avec
une barre d'avancement. Chaque stratégie cherche `max(K, sa limite)` résultats
et les ids sont les `QueryHit.doc_id`.

## Résultats

- Un tableau des moyennes de précision, rappel, MRR, MAP et nDCG à K, avec la
  latence moyenne et p95 de chaque stratégie.
- À partir de deux stratégies, une comparaison appariée de chacune avec la
  stratégie A sur une métrique au choix (nDCG par défaut) : écart moyen,
  intervalle bootstrap à 95 %, p-value du test de randomisation, gains,
  égalités et pertes ([`paired_comparison`](evaluation#paired-comparison)).
- Un tableau par requête pour une stratégie contre A, régressions d'abord. Un
  clic sur une requête ouvre `/compare` avec cette requête et les deux
  stratégies déjà réglées.

**Exporter en JSON** donne les métadonnées, chaque rapport (`to_dict()`) et les
comparaisons appariées ; **Exporter en CSV** donne une ligne par stratégie et
par requête avec toutes les métriques.

## Runs enregistrés

Chaque run est enregistré dans
`<data-dir>/evaluations/<horodatage>-<index>.json` (`--data-dir`, défaut
`./.whoosh-ng-studio`). L'onglet **Historique** liste la date, l'index et le nDCG de
chaque stratégie ; **Ouvrir** recharge un run (`EvaluationReport.from_dict`) et
**Supprimer** l'efface. Studio n'écrit jamais hors du dossier de données.
