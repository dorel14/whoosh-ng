---
title: "Guide de sécurité"
sidebar_position: 2
---

# Guide de sécurité

## Les répertoires d'index sont une entrée de confiance

Whoosh stocke le schéma et la liste des segments (TOC) avec `pickle`, et les codecs utilisent aussi pickle. **N'ouvrez jamais un index issu d'une source non fiable** : désérialiser des octets contrôlés par un attaquant peut exécuter du code arbitraire.

### Désérialiseur restreint

`whoosh.util.safe_pickle` lit toutes les parties picklées d'un index via `RestrictedUnpickler` : schéma et TOC, blocs de postings et informations de termes inline du codec W3, champs stockés (`PickleColumn`), et les anciens codecs W2/plaintext. Sa méthode `find_class` ne résout qu'une liste blanche : noms définis dans `whoosh` et `whoosh_modern`, un petit ensemble de types inoffensifs de la bibliothèque standard, les reconstructeurs de tableaux et scalaires NumPy, et tout préfixe de module ajouté avec `register_safe_module` :

```python
from whoosh.util.safe_pickle import register_safe_module

register_safe_module("myapp.fields")  # classes de champs/analyseurs, objets personnalisés dans les champs STORED
```

Tout le reste lève `UnsafePickleError`. L'écriture est inchangée (pickle standard).

Pour revenir au désérialiseur standard, définissez `WHOOSH_NG_UNSAFE_PICKLE=1` (aussi `true`, `yes`, `on`). Un avertissement est journalisé une fois. À réserver aux index auxquels vous faites entièrement confiance.

### Limites

- Les valeurs stockées de vos propres types (objets d'une classe de votre paquet dans un champ `STORED`) lèvent `UnsafePickleError` à la lecture tant que vous n'appelez pas `register_safe_module` pour ce paquet.
- `register_safe_module` élargit aussi un paquet que la liste blanche couvre déjà en partie : `register_safe_module("numpy")` fait confiance à tout NumPy, pas seulement à ses reconstructeurs de tableaux et de scalaires.
- Les index avec un champ `VECTOR` créés par whoosh-ng 7.0.x contiennent `numpy.float32` ou `numpy.float16` dans leur schéma. Les deux sont dans la liste blanche, donc ces index s'ouvrent avec les vérifications par défaut. Les versions suivantes ne les picklent plus.
- La liste blanche bloque l'exécution de code via `find_class`. Elle ne borne pas la mémoire : un index forgé peut encore l'épuiser. Continuez à traiter les répertoires d'index comme des entrées de confiance.
- `externalsort` et `multiproc` utilisent pickle standard pour des fichiers temporaires écrits par le même processus ; ils ne lisent jamais de fichiers d'index.

### Données écrites sans pickle

- Le cache d'embeddings (`whoosh_modern.embeddings.embedding_cache`) est un fichier NumPy `.npz`.
- Les labels HNSW sont enregistrés en JSON dans `<path>.labels.json`. Un ancien fichier `<path>.labels` picklé est lu via le désérialiseur restreint (builtins uniquement).

## Surfaces HTTP

`whoosh_fastapi` et `whoosh_admin` n'authentifient aucune requête sauf si vous passez `auth`.

### `whoosh_fastapi`

`create_app(index, prefix="/api/v1", *, auth=None, max_limit=100, search_timeout=10.0)` et `mount(app, index, *, prefix, auth, max_limit, search_timeout)` :

- `auth` : dépendance FastAPI appliquée à toutes les routes sauf le contrôle de santé ; levez `HTTPException` pour refuser. Elle protège aussi le WebSocket d'autocomplétion : typez son argument en `HTTPConnection`, pas en `Request`, sinon le WebSocket échoue.

```python
from fastapi import HTTPException
from fastapi.requests import HTTPConnection

def require_key(conn: HTTPConnection) -> None:
    if conn.headers.get("x-api-key") != API_KEY:
        raise HTTPException(status_code=401)

app = create_app(ix, auth=require_key)
```
- `max_limit` : un `limit` hors de `1..max_limit` est rejeté (HTTP 422).
- `search_timeout` : secondes allouées par recherche (`None` la désactive). À l'expiration, réponse HTTP 504 `search_timeout`.

### `whoosh_admin`

`create_admin_app(index, prefix="/admin", *, auth=None, allow_write=False, ...)` :

- `auth` : dépendance appliquée à chaque route d'administration. Sans elle, un `UserWarning` est émis : l'interface est ouverte. Dans ce cas, écoutez sur `127.0.0.1`.
- `allow_write` : les endpoints modifiant l'état répondent HTTP 403 sauf si `True`.

```python
from whoosh_admin import create_admin_app

app = create_admin_app(ix, auth=require_admin, allow_write=False)
```

## Signaler une vulnérabilité

Utilisez le signalement privé de vulnérabilités de GitHub : [https://github.com/dorel14/whoosh-ng/security/advisories/new](https://github.com/dorel14/whoosh-ng/security/advisories/new). N'ouvrez pas d'issue publique. Voir aussi `SECURITY.md` à la racine du dépôt.
