---
title: "Search Studio"
sidebar_position: 280
---

# Search Studio

Search Studio est un atelier NiceGUI pour explorer les index whoosh-NG. C'est
une distribution séparée, `whoosh-ng-studio`, avec ses propres versions à
partir de 0.1.0 (qui requiert whoosh-NG 8.0.0). La page d'accueil liste chaque index
avec son nombre de documents et ses champs ; chaque carte ouvre l'explorateur
de l'index, à l'adresse `/index/<nom>`, organisé en trois onglets :

- **Schéma** : chaque champ avec son type, sa nature (texte, numérique,
  vecteur...), et s'il est indexé, stocké, unique, triable ou pondéré, ainsi
  que son analyseur.
- **Statistiques** : documents vivants et supprimés, segments et, pour chaque
  champ texte indexé, le nombre de termes distincts, le nombre total de
  termes et la longueur moyenne. Les termes les plus fréquents d'un champ
  sont lus à la demande avec son bouton **Calculer**, car cela parcourt le
  dictionnaire des termes du champ ; les identifiants et les clés uniques
  n'ont pas de bouton (chaque valeur est dans un seul document).
- **Documents** : les documents stockés, 20 par page, dans l'ordre de l'index.

La section **Datasets** (`/datasets`) liste les définitions de datasets d'un
`FileDatasetStore`, avec leur connecteur, leur champ identifiant, leur version
et les problèmes relevés par `Dataset.validate()` ; `/dataset/<nom>` montre la
source (les options ne contiennent que des références de secrets, jamais leur
valeur), les problèmes et le mapping des champs.

Le menu latéral regroupe les pages : **Explorer** (Index, Datasets),
**Rechercher** (Requête, Comparer, Évaluer) et **Administrer** (Opérations).
Depuis la page d'un index, les trois pages de recherche s'ouvrent sur ce même
index.

La page **Query Studio** (`/query`, ou `/query/<nom>` pour un index ; entrée
« Requête » du menu) lance des recherches. Ajoutez `?q=texte` à l'adresse pour
lancer une requête tout de suite. Les réglages moins courants sont repliés sous
**Options**, dont le libellé compte ceux que vous avez modifiés. Trois modes sont
proposés :

- **Lexicale** (BM25) : options pour les champs recherchés, tous les termes ou
  au moins un terme, et un tri par un champ triable, croissant ou décroissant.
- **Vectorielle** et **hybride** : elles nécessitent une `SearchApplication`
  avec un fournisseur de vecteurs et un fournisseur d'embeddings enregistrés
  dans le `SearchHub` (`LocalBackend(hub)`). L'hybride fusionne les deux canaux
  par RRF ou par fusion pondérée (`alpha`), avec un reranking facultatif. Sur un
  index simple, ces modes sont désactivés.

Chaque page affiche 10 résultats. Le tableau montre d'abord le rang,
l'identifiant, jusqu'à trois champs stockés parlants (le titre, puis les valeurs
courtes), le score qui classe les résultats et l'endroit où la requête a été
trouvée. **Colonnes** affiche ou masque tout autre champ stocké ou score, et votre
choix est conservé d'une page à l'autre. L'identifiant est le champ `id`, sinon le
seul champ stocké unique (`product_id`...), sinon le numéro de document. En
recherche lexicale, le total est affiché ; **Requête analysée** déplie la requête
telle que le moteur l'a comprise. En mode hybride, une étape qui n'a pas trouvé le
document affiche une cellule vide, et non 0. Les requêtes saisies sont bornées par
`STUDIO_LIMITS` (`QueryLimits()` : pas de joker en tête, nombre de clauses et
imbrication bornés) et par 100 résultats par page ; une requête trop coûteuse
affiche un message au lieu de s'exécuter.

Les résultats lexicaux et hybrides ont une colonne **Trouvé dans** : pour chaque
champ, les termes de la requête trouvés dans ce champ (`title : python`). Elle
vient des termes trouvés par le moteur ; elle fonctionne donc même quand les
champs ne sont pas stockés. Un résultat hybride trouvé seulement par la
recherche vectorielle la laisse vide. Une
note indique si l'index ne stocke aucun champ : les champs stockés ne peuvent
alors pas être affichés, mais l'identifiant, les scores et les termes trouvés
le sont.

Les facettes, dans le panneau latéral sous le menu (le bouton **Facettes** l'ouvre sur un écran étroit), listent les valeurs des champs
`KEYWORD` et `BOOLEAN`, et des champs `ID` dont plusieurs documents partagent les
valeurs (une classe, un chemin de catégorie : 1000 valeurs au plus), avec le nombre de documents correspondants compté par le
moteur. Chaque champ affiche ses 5 valeurs les plus fréquentes ; **Afficher plus**
ouvre la liste complète (jusqu'à 20) dans une zone défilante, et **Afficher
moins** revient aux 5 premières, sans relancer la recherche. Un clic sur une
valeur filtre les résultats. Les valeurs d'un même champ sont des alternatives,
et des champs différents doivent tous correspondre. Les filtres actifs
apparaissent sous forme de puces supprimables au-dessus des résultats, avec **Tout effacer**. Les
facettes ne s'appliquent qu'à la recherche lexicale et hybride (la recherche
vectorielle n'en prend aucune), et les compteurs suivent les filtres actifs.
Les compteurs d'un champ appliquent les filtres des autres champs mais pas le
sien : après le choix d'une valeur, les autres valeurs du champ restent listées,
avec le nombre de documents que chacune ajouterait.

Quand l'application déclare des langues (`EcommerceSearchApplication(languages=...)`),
une liste **Langue** cherche dans les noms d'une seule langue, parmi les documents qui l'ont.
Elle s'applique à la recherche lexicale et hybride ; la recherche vectorielle couvre toutes
les langues, la liste y est donc masquée. Votre propre application peut la proposer avec la
propriété `languages` et `language_scope()`.

**Accepter les fautes**, dans les Options, trouve aussi les orthographes proches de chaque
mot (voir la [tolérance aux fautes](search-application#tolérance-aux-fautes)).

La barre de recherche aide pendant la frappe, dès deux lettres : jusqu'à 4 complétions du
dernier mot, prises dans les champs qui nomment un document (`title`, `product_name`...), et les
3 premiers documents. ↑ ↓ et Entrée en choisissent une ; un document s'ouvre dans sa fiche. La
barre vide montre les 5 dernières recherches de l'onglet sur cet index. Quand une recherche ne
trouve rien à cause d'un mot inconnu, **Essayez avec** propose la requête corrigée, seulement si
elle trouve quelque chose.

### Recherches prêtes à l'emploi

Donnez à `run()` les recherches à proposer pour chaque index. Elles sont listées sur la page
avant la première recherche, puis restent sous **Exemples** :

```python
from whoosh_ng_studio import LocalBackend, Scenario, run

run(
    LocalBackend(hub),
    scenarios={
        "open-facts": [
            Scenario("En français", "shampooings cheveux secs", language="fr"),
            Scenario("Par le sens", "quelque chose pour laver mon chien", mode="vector",
                     hint="Aucun mot commun"),
        ]
    },
)
```

Un scénario remet les options et les filtres à zéro, puis se lance avec ses propres réglages.
Ceux que l'index ne peut pas lancer (pas de vecteurs, langue inconnue) ne sont pas proposés.

Les valeurs des index et des
datasets viennent de `whoosh_modern.introspection`.

> **Module :** `whoosh_ng_studio` (distribution séparée `whoosh-ng-studio`, dossier `studio/`)

### Noms des champs

Donnez à `run()` les noms à afficher à la place de ceux des champs, pour chaque index :

```python
run(
    LocalBackend(hub),
    labels={"open-facts": {"product_name": "Nom", "brands": "Marque", "brands_text": "Marque"}},
)
```

Ils apparaissent dans le tableau, les facettes, les options et la fiche d'un résultat. Les champs
nommés viennent d'abord, dans l'ordre donné ; ceux qui partagent un nom font une seule entrée dans
**Trouvé dans**. Un préfixe saisi (`brands:`) utilise toujours le nom du champ.

## Détail du résultat et comparaison

Cliquez sur une ligne, ou sur son identifiant, pour ouvrir la fiche du résultat à
côté du tableau. Ses flèches mènent au résultat précédent et au suivant. Elle
contient :

- un résumé en français courant : pour chaque champ, les termes trouvés et leur part
  du score, les termes qui se distinguent parce que rares ou très courants, les étapes d'une recherche hybride, et le déplacement dû au reranking
  lorsqu'un reranker a déplacé le résultat ;
- un tableau des étapes : score, rang dans cette étape (à partir de 1), et
  `hors des premiers` pour une étape lexicale ou vectorielle dont les premiers résultats, ceux que le mode hybride
  fusionne, ne contiennent pas le document ;
- tous les champs stockés, en entier, avec des liens pour les adresses https ; avec `run(..., images=True)`, la photo à l'adresse stockée dans `image_url` (désactivé par défaut : le navigateur la demande alors au site qui l'héberge) ;
- sous **Détail technique**, l'arbre de score BM25 sous forme d'arbre dépliable
  (chaque nœud : score, rôle, valeurs BM25), puis sous **Texte brut** l'explication brute du moteur (`SearchExplanation` : requête analysée, termes,
  arbre de scores BM25, vecteur, fusion et reranking). Un résultat lexical
  reçoit l'arbre BM25 ; un résultat hybride reçoit toutes les étapes. Un
  résultat vectoriel n'a pas d'explication, seulement la similarité donnée par
  le fournisseur.

La page **Comparer** (`/compare`, ou `/compare/<nom>`) lance une seule requête
avec deux stratégies, A et B, chacune avec son mode, tous les termes ou au moins
un terme, sa fusion (RRF ou pondérée, avec `alpha`) et son reranking. Les deux
classements apparaissent côte à côte. La colonne **Rang en face** donne le rang
de chaque document dans l'autre classement, ou `absent` si celui-ci ne le
renvoie pas. Sans fournisseurs vectoriels ni embedder, les deux stratégies sont
lexicales : on compare alors tous les termes et au moins un terme.

Studio ne calcule aucun score : toutes les valeurs viennent du moteur.

## Créer un dataset à partir d'un fichier

```bash
whoosh-ng-studio --workspace mes-donnees
```

**Datasets > Nouveau dataset** transforme un fichier en index, sur une seule page :

1. **Fichier** : déposez un fichier CSV, TSV, JSON, JSON Lines ou Parquet (500 Mo au plus), ou indiquez un fichier d'un dossier `--source-root`. Le séparateur, l'encodage (UTF-8, UTF-16 ou Windows-1252) et la virgule décimale sont détectés ; le format des dates est un réglage, car `03/04/2026` se lit de deux façons.
2. **Champs** : Studio lit 1 000 lignes et propose l'usage de chaque champ : texte, valeurs (une facette), nombre, date, vrai/faux, affiché seulement, ou ignoré. Changez ce qui ne va pas. Les adresses e-mail et web, téléphones, EAN, codes postaux, UUID et adresses IP sont reconnus : ils restent du texte, gardent leurs zéros et se [retrouvent quelle que soit leur écriture](./structured-identifiers.md). Une case ajoute une facette par domaine ou par département, et le pays des téléphones et codes postaux se change. **Identifiant** : chaque ligne en a besoin d'un. Studio propose la clé de la table, une colonne unique, ou sinon le plus petit groupe de deux ou trois colonnes uniques ensemble, comme commande et ligne ; le document s'appelle alors `1001|2`. Il indique combien de lignes lues partagent un identifiant ou n'en ont pas, et vous gardez le dernier mot.
3. **Nom** : choisissez la langue des textes si « chaises » doit trouver « chaise » et si les accents doivent être facultatifs, puis **Créer et indexer**.

Ce qui n'a pas été indexé tel quel est dit à la fin : lignes refusées, lignes de même identifiant (la dernière est gardée) et valeurs illisibles. Une telle valeur est laissée de côté, sa ligne est gardée. Si la création échoue, rien n'est gardé et le nom reste libre.

Le dossier de travail contient les définitions, les index et une copie de chaque fichier déposé. Relancez Studio avec le même `--workspace` pour les retrouver. Pour prendre en compte une nouvelle version d'un fichier d'un dossier `--source-root`, lancez une synchronisation complète dans **Opérations** : les lignes sont ajoutées ou mises à jour, jamais supprimées.

### Indexer une table de base de données

```bash
pip install 'whoosh-ng[sql]' 'psycopg[binary]'    # et le pilote de votre base
whoosh-ng-studio --workspace my-data --connection erp=env:ERP_URL
```

Chaque `--connection NOM=URL` donne une base à Studio, sous forme d'URL SQLAlchemy. Personne ne tape d'URL ni de requête dans le navigateur : **Nouveau dataset > Base de données** propose ces noms, puis leurs tables. Un mot de passe en clair est refusé : mettez l'URL entière dans une variable d'environnement (`env:ERP_URL`), ou seulement le mot de passe (`'erp=postgresql+psycopg://app:${env:ERP_PASSWORD}@host/shop'`, entre apostrophes pour que le shell n'y touche pas). Le dataset garde la référence, jamais la valeur.

- La session est en lecture seule et chaque page de lignes dispose d'une minute au plus. Utilisez un compte qui ne peut lire que les tables à indexer : Studio propose toutes les tables que ce compte voit.
- La clé de la table sert d'identifiant, même quand elle a plusieurs colonnes. Si la table n'en déclare pas, choisissez les colonnes qui distinguent deux lignes : la base les vérifie sur toutes les lignes avant l'indexation, qui est refusée si certaines sont vides ou répétées. Un index sur ces colonnes accélère la lecture.
- Les vues ne sont pas proposées.
- **Date de modification** est une colonne qui augmente à chaque changement d'une ligne. Avec elle, une synchronisation incrémentale ne lit que les nouveautés. Les lignes où elle est vide demandent une synchronisation complète, et les lignes supprimées de la table restent dans l'index jusqu'à **Enregistrer et réindexer**.

### Indexer une API web

```bash
export CRM_TOKEN=...
whoosh-ng-studio --workspace my-data --api crm=https://crm.example.com/v1 --api-auth crm=bearer:env:CRM_TOKEN
```

Chaque `--api NOM=URL` donne à Studio l'adresse d'une API. Dans **Nouveau dataset > API web**, choisissez le nom, puis tapez un chemin sous cette adresse, comme `products?active=1`. Un chemin qui sort de l'adresse est refusé, tout comme une redirection ou une page suivante sur un autre serveur : la clé n'est envoyée nulle part ailleurs. `--api-auth` accepte `NOM=bearer:env:TOKEN`, `NOM=basic:UTILISATEUR:env:PASSWORD` ou `NOM=header:X-API-Key:env:KEY` ; une clé en clair est refusée.

Studio lit la première réponse avec une requête `GET`, puis affiche :

- **Liste de documents**, quand la réponse contient plusieurs listes d'objets.
- **Pagination** : un lien vers la page suivante ou un curseur est reconnu. Un numéro de page ou un décalage ne se devine pas : choisissez-le, et donnez les noms que l'API utilise (`page`, `size`, `offset`, `limit`...). Studio prévient quand l'API annonce plus de documents que ce qui est lu.

Les objets imbriqués deviennent des champs (`brand.name` s'appelle `brand_name`). L'API est lue en entier à chaque synchronisation ; les documents qui en ont disparu restent dans l'index jusqu'à **Enregistrer et réindexer**.

### Décrire vos propres codes

Références produit, emplacements d'entrepôt, numéros de lot : **Codes métier** les décrit une fois, et Studio les reconnaît ensuite dans vos données. Dans un nouveau dataset, **Décrire un nouveau code…**, à la fin des utilisations d'un champ, fait de même avec les valeurs de la colonne. Il faut un espace de travail (`--workspace`).

- **Simple** : collez quelques exemples. Studio propose les parties (texte fixe, chiffres, lettres, longueurs) ; nommez-les, dites lesquelles se cherchent seules et choisissez une facette.
- **Expert** : les étapes de nettoyage dans l'ordre, l'expression régulière de tout le code, d'autres parties avec leur propre expression, longueurs, caractères, clé de contrôle, et le JSON à copier ou à coller. Une expression qui pourrait bloquer la recherche est refusée.

Les deux écrivent la même description, et les exemples sont essayés à chaque changement. Une description qui va plus loin que le mode simple reste en expert. Un index garde la description avec laquelle il a été créé : après un changement, modifiez et réindexez son dataset. Un code utilisé par un dataset ne peut pas être supprimé.

Les descriptions sont des fichiers JSON dans le dossier `codes/` de l'espace de travail. Une application les charge avec [`DefinitionStore`](custom-identifiers.md#depuis-des-exemples-et-depuis-studio).

### Modifier ou supprimer un dataset

Sur la page d'un dataset créé dans ce dossier de travail :

- **Modifier** ouvre la même page avec ses choix actuels. Changez l'utilisation, le nom ou la langue d'un champ, ou donnez un autre fichier : les champs présents dans les deux gardent leurs réglages, et la page cite ceux qui apparaissent ou disparaissent. **Enregistrer et réindexer** construit un nouvel index à côté de l'actuel, qui répond aux recherches jusqu'à ce que le nouveau soit complet. Si l'indexation échoue, le dataset reste comme avant. Le nouvel index contient les lignes du fichier et rien d'autre : c'est aussi le moyen de faire sortir de l'index les lignes retirées d'un fichier.
- **Supprimer** demande une confirmation, puis efface la définition, l'index, l'historique et le fichier déposé, définitivement. Un fichier d'un dossier `--source-root` et les sauvegardes de l'index sont conservés.

Ni l'un ni l'autre n'est possible pendant une synchronisation du dataset, ni pour les datasets donnés avec `--datasets`.

Depuis Python : `LocalBackend(hub, workspace=Workspace("mes-donnees", source_roots=[...]))`.

## Opérations

La page **Opérations** (`/operations`, entrée « Opérations » du menu) pilote les
services donnés à `LocalBackend`, un onglet chacun. Un onglet n'apparaît que si son
service a été fourni ; sans aucun, la page le signale :

- **Synchronisation** (nécessite `sync=SyncManager`) : choisissez un dataset et
  lancez une synchronisation incrémentale ou complète (`Incrémentale` ou
  `Complète`). L'historique liste les dernières exécutions : début, fin, mode,
  déclencheur, statut (en cours, réussie, partielle ou échec), lignes lues,
  créées, mises à jour et supprimées, et erreurs. Les exemples d'erreurs de la
  dernière exécution s'affichent sous le tableau.
- **Enrichissement** (nécessite `enrichment=SqliteEnrichmentStore`) : chaque file
  (identifiant d'index et nature) avec ses tâches en attente, en échec et au
  total, sa progression, et si elle est en pause ou active. Mettez une file en
  pause ou reprenez-la, ou actualisez la liste.
- **Sauvegardes** (nécessite `backups=<répertoire>`, un sous-répertoire par index) :
  sauvegardez un index maintenant (une `SearchApplication` sauvegarde aussi son
  état), listez ses sauvegardes (date, génération, fichiers, signée,
  identifiant) et vérifiez n'importe laquelle de bout en bout.

Studio ne restaure et ne supprime jamais de sauvegarde : utilisez pour cela
`SearchApplication.restore` ou la commande de sauvegarde. La synchronisation, la
sauvegarde et la vérification s'exécutent hors de la boucle d'événements de
l'interface.

Ce sont des opérations d'écriture. Comme pour l'ensemble de Studio, `auth` est
obligatoire hors de localhost.

```python
from whoosh_modern.data_sources.checkpoint import FileCheckpointStore
from whoosh_modern.datasets import FileDatasetStore
from whoosh_modern.enrichment import SqliteEnrichmentStore
from whoosh_modern.sync import FileJobStore, SyncManager
from whoosh_ng_studio import LocalBackend

backend = LocalBackend(
    hub,
    FileDatasetStore("datasets"),
    sync=SyncManager(store, index, FileJobStore("jobs"), FileCheckpointStore("checkpoints")),
    enrichment=SqliteEnrichmentStore("enrichment.sqlite"),
    backups="backups",
)
```

Voir [Évaluer la qualité de recherche dans Studio](studio-evaluation) pour la page **Évaluer**.

## Installation et lancement

```bash
pip install whoosh-ng-studio
whoosh-ng-studio [PATH ...] [--workspace DIR] [--source-root DIR] [--connection NAME=URL] [--api NAME=URL] [--api-auth NAME=AUTH] [--datasets DIR] [--eval-root DIR] [--data-dir DIR] [--port N] [--no-browser]
```

| Option | Comportement |
|---|---|
| `PATH` | Un répertoire contenant un index est enregistré sous le nom de ce répertoire. Tout autre répertoire est parcouru : un index par sous-répertoire. |
| `--port N` | Port TCP (`8080` par défaut). |
| `--workspace DIR` | Dossier où Studio crée les datasets et leurs index. Sans lui, la création est désactivée. |
| `--source-root DIR` | Dossier dont les fichiers peuvent être indexés sur place (répétable, avec `--workspace`). |
| `--connection NAME=URL` | Base dont les tables peuvent être indexées (répétable, avec `--workspace`). Aucun mot de passe en clair. |
| `--api NAME=URL` | API web dont les documents JSON peuvent être indexés (répétable, avec `--workspace`). |
| `--api-auth NAME=AUTH` | Comment se connecter à cette API. Aucune clé en clair. |
| `--datasets DIR` | Dossier d'un `FileDatasetStore` (définitions de datasets). |
| `--eval-root DIR` | Dossier d'où les fichiers de requêtes d'évaluation peuvent être lus sur le serveur (répétable). Sans lui, seul le téléversement est proposé. |
| `--data-dir DIR` | Où Studio garde ses données, comme les runs d'évaluation (défaut `./.whoosh-ng-studio`). |
| `--no-browser` | N'ouvre pas d'onglet de navigateur. |

## Sécurité

- La commande écoute sur `127.0.0.1`.
- `run(..., host=<non-loopback>)` lève `ValueError` si `auth` n'est pas fourni.
- `auth` est un appelable synchrone et rapide `(HTTPConnection starlette) -> bool`. Il est exécuté à chaque requête HTTP (en cas d'échec, réponse 401) et à chaque requête WebSocket (la connexion est fermée avec le code 1008).
- Les fichiers d'index utilisent pickle : n'ouvrez que des répertoires de confiance.

```python
from whoosh_ng_studio import LocalBackend, run

run(
    LocalBackend.from_paths(["indexes/"]),
    host="0.0.0.0",
    auth=lambda conn: conn.headers.get("authorization") == "Bearer <token>",
)
```

## API Python

| Nom | Comportement |
|---|---|
| `LocalBackend.from_paths(paths, datasets=None)` | Ouvre les index trouvés dans `paths` (règles ci-dessus) et, avec `datasets`, le `FileDatasetStore` de ce dossier. Lève `NotADirectoryError` si un chemin n'est pas un répertoire. |
| `LocalBackend(hub, datasets=None, *, sync=None, enrichment=None, backups=None)` | Idem, à partir d'un `SearchHub` et de n'importe quel `DatasetStore`. Les services, passés en arguments nommés, activent les opérations : `sync` un `SyncManager`, `enrichment` un `SqliteEnrichmentStore`, `backups` le répertoire des sauvegardes (un sous-répertoire par index). |
| `LocalBackend(hub)` | Backend en processus au-dessus d'un `whoosh_modern.searching.hub.SearchHub` ; ses cibles peuvent être un `Index` ou une `SearchApplication`. |
| `StudioBackend` | Protocole utilisé par les pages : `indexes() -> list[IndexSummary]` (ordre d'enregistrement), `schema(name)`, `stats(name, top_terms=10)`, `browse(name, offset=0, limit=20)`, `datasets()`, `dataset(name)`, `dataset_issues(name)`, `capabilities(name)`, `query(name, request)`, `explain(name, request, hit)` (un `SearchExplanation`, ou `None`) et `close()`. Les méthodes par index lèvent `UnknownIndexError`, et celles par dataset `UnknownDatasetError`, pour un nom inconnu. Opérations : `operations() -> Operations`, `sync_history(dataset, limit=20)` (plus récente d'abord), `sync(dataset, mode="incremental")` (renvoie un `SyncRun`), `enrichment_status()`, `set_enrichment_paused(index_id, kind, paused)`, `backups(name)` (plus ancienne d'abord), `backup(name)` et `verify_backup(name, backup_id)` (renvoient tous deux un `BackupManifest`). |
| `IndexSummary` | Dataclass figée : `name`, `doc_count`, `fields` (ordre du schéma). |
| `Operations` | Dataclass figée de booléens `sync`, `enrichment` et `backups` : vrai quand le service correspondant a été donné à `LocalBackend`. |
| `OperationUnavailableError` (`RuntimeError`) | Levée par une méthode d'opération dont le service n'a pas été donné à `LocalBackend`. |
| `QueryRequest`, `QueryResults`, `QueryHit` (module `whoosh_ng_studio.query`) | La requête envoyée par la page (`text`, `mode`, `fields`, `group`, `limit`, `offset`, tri, `method` et `alpha` de la fusion, `rerank`), la page de résultats (`hits`, `total` pour la recherche lexicale seulement, `parsed`) et un résultat (`rank`, `doc_id`, `scores`, `fields`, `ranks` (étape vers rang 0-based, hybride) et `docnum` (numéro de document, lexical)). |
| `explain_hit(target, request, hit)` (module `whoosh_ng_studio.query`) | L'explication d'un résultat renvoyé par `run_query` : un `SearchExplanation`, ou `None` pour un résultat vectoriel. Lève `QueryTooCostlyError` au-delà des limites de Studio. |
| `build_root(backend)` | Renvoie la fonction racine pour `ui.run` ou `user_simulation`. |
| `run(backend, *, host="127.0.0.1", port=8080, auth=None, show=True)` | Démarre le serveur et bloque. Le backend est fermé à l'arrêt. |

## Tester vos propres pages

L'utilisateur simulé de NiceGUI se passe de navigateur. Avec pytest-asyncio
(`asyncio_mode = "auto"`) :

```python
from nicegui.testing import user_simulation
from whoosh_ng_studio import build_root

async def test_home(backend):
    async with user_simulation(build_root(backend)) as user:
        await user.open("/")
        await user.should_see(marker="index-books")
```

## Frontière

Le moteur n'importe jamais Studio ni NiceGUI. Studio n'utilise que l'API
publique de whoosh-NG, et les pages accèdent au moteur via `StudioBackend`.
