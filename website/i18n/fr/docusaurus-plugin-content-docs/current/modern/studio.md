---
title: "Search Studio"
sidebar_position: 280
---

# Search Studio

Search Studio est un atelier NiceGUI pour explorer les index whoosh-NG. C'est
un aperçu précoce de la ligne 8.0.0. Aujourd'hui, il propose une page
d'accueil qui liste chaque index avec son nombre de documents et ses champs.
Des pages schéma, requête, résultats et classement, sources et évaluation
sont prévues.

> **Module :** `whoosh_ng_studio` (distribution séparée `whoosh-ng-studio`, dossier `studio/`)

## Installation et lancement

```bash
pip install whoosh-ng-studio
whoosh-ng-studio PATH [PATH ...] [--port N] [--no-browser]
```

| Option | Comportement |
|---|---|
| `PATH` | Un répertoire contenant un index est enregistré sous le nom de ce répertoire. Tout autre répertoire est parcouru : un index par sous-répertoire. |
| `--port N` | Port TCP (`8080` par défaut). |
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
| `LocalBackend.from_paths(paths)` | Ouvre les index trouvés dans `paths` (règles ci-dessus). Lève `NotADirectoryError` si un chemin n'est pas un répertoire. |
| `LocalBackend(hub)` | Backend en processus au-dessus d'un `whoosh_modern.searching.hub.SearchHub` ; ses cibles peuvent être un `Index` ou une `SearchApplication`. |
| `StudioBackend` | Protocole utilisé par les pages : `indexes() -> list[IndexSummary]` (ordre d'enregistrement) et `close()`. |
| `IndexSummary` | Dataclass figée : `name`, `doc_count`, `fields` (ordre du schéma). |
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
