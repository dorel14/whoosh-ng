---
title: "Backends de cache"
sidebar_position: 72
---

# Backends de cache

Whoosh-NG propose un contrat de cache unique, `CacheBackend`, utilisé par le
pipeline d'embeddings. Aujourd'hui seule l'implémentation en mémoire existe ;
un backend distant (par exemple Redis) pourra implémenter le même protocole
sans changer les appelants.

> **Module :** `whoosh_modern.cache`

## Le protocole `CacheBackend`

| Méthode | Comportement |
|---|---|
| `get(key)` | Valeur, ou `None` si absente ou expirée |
| `set(key, value, ttl=None)` | Stocke ; `ttl` en secondes, `None` = sans expiration |
| `delete(key)` | Supprime ; pas d'erreur si absente |
| `clear()` | Vide le cache |
| `stats()` | `hits`, `misses`, `size`, `hit_rate` (pourcentage), `evictions` |

Les appelants préfixent leurs clés (par exemple `emb:<modèle>:<sha1>`). Les
valeurs destinées à un backend distant doivent être des données simples comme
`bytes` ; le backend mémoire stocke n'importe quel objet tel quel.

## `MemoryCacheBackend`

```python
from whoosh_modern.cache import MemoryCacheBackend

cache = MemoryCacheBackend(maxsize=8192, default_ttl=300.0)
cache.set("k", b"value")
cache.set("short", b"x", ttl=5)
cache.get("k")
```

- Thread-safe, éviction LRU au-delà de `maxsize` (`maxsize <= 0` lève `ValueError`).
- Une entrée expirée compte comme un échec (miss) et est supprimée à l'accès.
- `len(cache)` et `key in cache` sont disponibles ; `in` n'est pas une lecture (pas de stats).

## `CacheRegistry`

Partager un backend entre composants indépendants, par nom :

```python
from whoosh_modern.cache import CacheRegistry

cache = CacheRegistry.get("embeddings")            # créé au premier appel
CacheRegistry.get("embeddings") is cache           # True
CacheRegistry.register("remote", my_backend)
CacheRegistry.stats_all()
CacheRegistry.clear_all()
```

`reset()` oublie toutes les inscriptions (utile dans les tests).

## `RedisCacheBackend`

Partage un cache entre processus ou machines, par exemple les embeddings de requêtes de plusieurs workers d'API. Installez l'extra : `pip install whoosh-ng[redis]`.

```python
from whoosh_modern.cache import RedisCacheBackend

backend = RedisCacheBackend("redis://localhost:6379/0", prefix="myapp:", default_ttl=86400)
```

- Les valeurs doivent être des `bytes`, `str`, `int` ou `float` ; tout autre type lève `TypeError`. Rien n'est sérialisé avec pickle, car un Redis partagé n'est pas une entrée de confiance. `get()` renvoie des `bytes`.
- Chaque clé reçoit le préfixe (`"whoosh:"` par défaut). `clear()` ne supprime que les clés de ce préfixe, jamais toute la base.
- `ttl` et `default_ttl` sont en secondes. L'éviction est faite par le serveur Redis (`maxmemory-policy`), donc `stats()["evictions"]` vaut toujours 0. `stats()["size"]` parcourt le préfixe : ne l'appelez pas dans un chemin critique.
- Passez `client=` pour réutiliser un client `redis.Redis` existant.
- `get_many(keys)` et `set_many(items, ttl)` lisent ou écrivent un lot en un seul aller-retour (`MGET`, pipeline). `CachingEmbeddingProvider.embed_batch` les utilise quand le backend les fournit : ré-embedder 1000 documents inchangés via un Redis local passe de 0,61 s à 0,06 s.

## Mettre les embeddings en cache

`CachingEmbeddingProvider` enveloppe n'importe quel provider. Les vecteurs sont
stockés en octets float32 sous `emb:<namespace>:<sha1(texte)>` ; le namespace
vaut par défaut le `model_name` du provider, donc deux modèles ne se mélangent
jamais.

```python
from whoosh_modern.cache import MemoryCacheBackend
from whoosh_modern.embeddings.caching import CachingEmbeddingProvider
from whoosh_modern.indexing.embedding_writer import EmbeddingBatchWriter

backend = MemoryCacheBackend(maxsize=50_000)

# Recherche : embeddings des requêtes
query_provider = CachingEmbeddingProvider(provider, backend, ttl=3600)
vec = query_provider.embed("chaussures rouges")

# Indexation : le writer partage le même backend
writer = EmbeddingBatchWriter(index, embedding_provider=provider, cache_backend=backend)
```

`embed_batch` n'envoie au provider que les absents (dédupliqués), en un seul
appel. Les attributs inconnus (`dimension`, ...) sont transmis au provider
enveloppé.

Avec `cache_backend`, `EmbeddingBatchWriter` stocke ses vecteurs sous le
préfixe `embw:` et ignore `cache_size`. Sans lui, le comportement est inchangé.

## Ce qui n'est pas mis en cache ici

Les `Results` de recherche (`CacheMiddleware`) restent dans le processus : ils
sont liés à un searcher ouvert et ne peuvent pas passer par un backend partagé
ou distant.
