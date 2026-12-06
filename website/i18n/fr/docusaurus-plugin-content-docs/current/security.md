---
title: "Guide de sécurité"
sidebar_position: 2
---

# Guide de sécurité

## Les répertoires d'index sont une entrée de confiance

Whoosh stocke le schéma et la liste des segments (TOC) avec `pickle`, et les codecs utilisent aussi pickle. **N'ouvrez jamais un index issu d'une source non fiable** : désérialiser des octets contrôlés par un attaquant peut exécuter du code arbitraire.

### Désérialiseur restreint

`whoosh.util.safe_pickle` lit le schéma et le TOC via `RestrictedUnpickler`. Sa méthode `find_class` ne résout qu'une liste blanche : noms définis dans `whoosh` et `whoosh_modern`, un petit ensemble de types inoffensifs de la bibliothèque standard, et tout préfixe de module ajouté avec `register_safe_module` :

```python
from whoosh.util.safe_pickle import register_safe_module

register_safe_module("myapp.fields")  # classes de champs/analyseurs personnalisées dans le schéma
```

Tout le reste lève `UnsafePickleError`. L'écriture est inchangée (pickle standard).

Pour revenir au désérialiseur standard, définissez `WHOOSH_NG_UNSAFE_PICKLE=1` (aussi `true`, `yes`, `on`). Un avertissement est journalisé une fois. À réserver aux index auxquels vous faites entièrement confiance.

### Pickle brut restant

La liste blanche ne protège que le schéma et le TOC. D'autres parties d'un index utilisent encore pickle sans restriction :

- les champs stockés (`PickleColumn`, utilisé par `STORED_COLUMN` du codec W3) ;
- les informations de blocs de postings et de termes du codec W3.

Un schéma autorisé ne rend pas un index non fiable sûr.

### Données écrites sans pickle

- Le cache d'embeddings (`whoosh_modern.embeddings.embedding_cache`) est un fichier NumPy `.npz`.
- Les labels HNSW sont enregistrés en JSON dans `<path>.labels.json`. Un ancien fichier `<path>.labels` picklé est lu via le désérialiseur restreint (builtins uniquement).

## Surfaces HTTP

`whoosh_fastapi` et `whoosh_admin` n'authentifient aucune requête sauf si vous passez `auth`.

### `whoosh_fastapi`

`create_app(index, prefix="/api/v1", *, auth=None, max_limit=100, search_timeout=10.0)` et `mount(app, index, *, prefix, auth, max_limit, search_timeout)` :

- `auth` : dépendance FastAPI appliquée à toutes les routes sauf le contrôle de santé ; levez `HTTPException` pour refuser.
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

Utilisez le signalement privé de vulnérabilités de GitHub : <https://github.com/dorel14/whoosh-ng/security/advisories/new>. N'ouvrez pas d'issue publique. Voir aussi `SECURITY.md` à la racine du dépôt.
