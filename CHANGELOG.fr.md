<!-- CHANGELOG FRANÇAIS - Traduit automatiquement par Gemini -->

# Journal des modifications

Tous les changements notables apportés à Whoosh-NG sont documentés dans ce fichier.

Le format est basé sur [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
et ce projet adhère au [Versionnage Sémantique](https://semver.org/spec/v2.0.0.html).

<!-- version list -->

## [5.1.0] - Non publié

### Ajouté

**[Plages de valeurs / Embeddings]**
- **LibEmbeddingProvider** (`src/whoosh_modern/embeddings/libembedding_provider.py`) :
  Nouveau fournisseur d'embeddings propulsé par `libembedding-ng` (uniquement CPU, zéro PyTorch,
  ~2x plus rapide que FastEmbed). Prend en charge les préréglages `"fast"`, `"balanced"`, `"quality"`
  via `TextEmbedding.from_mode()` avec sélection automatique du modèle.
- **ProviderPool** (`src/whoosh_modern/embeddings/provider_pool.py`) :
  Pool d'instances de fournisseurs d'embeddings thread-safe pour l'inférence parallèle.
  Distribue les appels `embed_batch()` en round-robin sur N instances avec
  `ThreadPoolExecutor` pour un véritable parallélisme (+150% de débit par rapport à un fournisseur unique).
- **EmbeddingBatchWriter** (`src/whoosh_modern/indexing/embedding_writer.py`) :
  Écrivain par lots haute performance avec regroupement de fournisseurs, cache LRU thread-safe,
  cache persistant sur disque NPZ, gestion stricte des erreurs, validation des dimensions,
  et mutation de documents en place (-40% de mémoire, -17% de surcharge de copie de dictionnaires).
- **EmbeddingMiddleware v4** (`src/whoosh_modern/middleware/embedding.py`) :
  Mode d'accumulation par lots (+33% de débit via `embed_batch()`), correction
  de la file d'attente de retour des documents (tous les documents du lot sont désormais indexés, pas seulement le premier),
  mode strict et vidage via `on_commit()`.
- **Préchargement des modèles** (`src/whoosh_modern/embeddings/model_preload.py`) :
  `preload_embedding_model_async()` / `preload_embedding_model()` pour un
  préchauffage asynchrone/synchrone au démarrage ; `preload_embedding_provider_pool()` pour les pools.
- **Cache d'embeddings persistant** (`src/whoosh_modern/embeddings/embedding_cache.py`) :
  Cache sur disque au format NPZ pour la réutilisation des embeddings entre les exécutions.
- **Améliorations d'ONNXEmbeddingProvider** : Prise en charge de CUDAExecutionProvider avec
  un ordre correct des fournisseurs (le GPU est testé en premier), threads intra/inter-op configurables,
  niveaux d'optimisation de graphe et préréglages de quantification.
- **Améliorations de FastEmbedProvider** : Le
