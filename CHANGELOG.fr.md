<!-- CHANGELOG FRANÇAIS - Traduit automatiquement par Gemini -->

# Journal des modifications

Tous les changements notables apportés à Whoosh-NG sont documentés dans ce fichier.

Le format est basé sur [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
et ce projet respecte le [Versionnage Sémantique](https://semver.org/spec/v2.0.0.html).

<!-- version list -->

## [5.1.0] - Non publié

### Ajouts

**[Plages de valeurs (Embeddings)]**
- **LibEmbeddingProvider** (`src/whoosh_modern/embeddings/libembedding_provider.py`) :
  Nouveau fournisseur d'embeddings propulsé par `libembedding-ng` (uniquement CPU, zéro PyTorch,
  ~2x plus rapide que FastEmbed). Prend en charge les préréglages `"fast"`, `"balanced"`, `"quality"`
  via `TextEmbedding.from_mode()` avec sélection automatique du modèle.
- **ProviderPool** (`src/whoosh_modern/embeddings/provider_pool.py`) :
  Pool sécurisé pour les threads d'instances de fournisseurs d'embeddings pour l'inférence parallèle.
  Distribue les appels `embed_batch()` en mode tourniquet (round-robin) sur N instances avec
  `ThreadPoolExecutor` pour un parallélisme réel (+150 % de débit par rapport à un fournisseur unique).
- **EmbeddingBatchWriter** (`src/whoosh_modern/indexing/embedding_writer.py`) :
  Écrivain par lots haute performance avec regroupement de fournisseurs, cache LRU sécurisé pour les threads,
  cache disque NPZ persistant, gestion stricte des erreurs, validation des dimensions,
  et mutation de documents en place (-40 % de mémoire, -17 % de surcharge de copie de dictionnaires).
- **EmbeddingMiddleware v4** (`src/whoosh_modern/middleware/embedding.py`) :
  Mode d'accumulation par lots (+33 % de débit via `embed_batch()`), correction de
  la file d'attente de retour des documents (tous les documents du lot sont maintenant indexés, et non plus seulement le premier),
  mode strict et vidage via `on_commit()`.
- **Préchargement des modèles** (`src/whoosh_modern/embeddings/model_preload.py`) :
  `preload_embedding_model_async()` / `preload_embedding_model()` pour
  un échauffement asynchrone/synchrone au démarrage ; `preload_embedding_provider_pool()` pour les pools.
- **Cache d'embeddings persistant** (`src/whoosh_modern/embeddings/embedding_cache.py`) :
  Cache sur disque au format NPZ pour la réutilisation des embeddings d'une exécution à l'autre.
- **Améliorations d'ONNXEmbeddingProvider** : Prise en charge de CUDAExecutionProvider avec
  un ordre correct des fournisseurs (GPU testé en premier), threads intra/inter-op configurables,
  niveaux d'optimisation de graphe et préréglages de quantification.
- **Améliorations de FastEmbedProvider** : Le préréglage `"fast"` sélectionne automatiquement le meilleur
  modèle disponible (384 dimensions privilégiées), paramètres natifs `parallel`/`batch_size`/
  `lazy_load`, nombre de threads via le constructeur (pas de mutation globale de l'environnement).

**[Wiktionnaire]**
- **Fournisseur de synonymes du Wiktionnaire** (`src/whoosh_modern/linguistics/synonyms/wiktionary_provider.py`) :
  `WiktionarySynonymProvider` charge des dictionnaires de synonymes multilingues à grande échelle
  à partir de fichiers JSON Lines de kaikki.org, avec filtrage par catégorie grammaticale (POS) et exclusion
  des espaces dans les mots.
- **Script de mise à jour du dictionnaire Wiktionnaire** (`scripts/update_wiktionary_dictionaries.py`) :
  télécharge `kaikki.org-dictionary-all.jsonl`, extrait les synonymes par langue et
  écrit des fichiers JSON Lines compacts par langue dans
  `src/whoosh_modern/linguistics/dictionaries/wiktionary/`.
- **Dictionnaires pré-générés** : dictionnaires d'exemple `fr.json`, `en.json`, `de.json`, `es.json`,
  `it.json` et `manifest.json` pour le fournisseur Wiktionnaire.
- **SynonymManager.import_wiktionary()** : importe des synonymes à partir d'un fichier de dictionnaire JSON Lines
  du Wiktionnaire via `SynonymManager.import_wiktionary(path)`.
- **Indexeur de dictionnaire Wiktionnaire** (`src/whoosh_modern/linguistics/wiktionary_indexer.py`) :
  `WiktionaryIndexer` construit un index texte intégral Whoosh-NG à partir de n'importe quel `DataSource`
  (par ex. `JSONSource`), avec un schéma fixe exposant les champs `word`, `definition`,
  `synonyms`, `antonyms`, `forms`, `pos` et `language`, ainsi que
  `build_index(source, language)` et `search(query, language, limit)`.
- **SynonymManager.import_wiktionary_index**, intégration de `SearchApplication` :
  `SynonymManager` peut désormais importer des synonymes à partir d'un `WiktionaryIndexer` construit,
  et `SearchApplication` expose une propriété `synonym_manager` initialisée paresseusement
  lorsqu'un `WiktionaryIndexer` est fourni, prêt pour le câblage de `SynonymExpansionMiddleware`.
- **Format de dictionnaire étendu** : `update_wiktionary_dictionaries.py` écrit
  `definition`, `n` (antonymes) et `forms` en plus des synonymes, produisant
  des dictionnaires JSON Lines plus riches pour l'indexeur.
- **Dictionnaires d'exemple mis à jour** : `fr.json`, `en.json`, `de.json`, `es.json`,
  `it.json` incluent désormais des définitions, des antonymes et des formes.
- **Documentation** (`website/docs/modern/synonyms.md`) : guide dédié aux synonymes
  couvrant tous les fournisseurs, le flux de mise à jour du Wiktionnaire et des exemples d'intégration.
- **Tests** (`tests/linguistics/test_wiktionary_indexer.py`) : 5 tests couvrant
  la construction et la recherche, le filtrage par langue, les métadonnées renvoyées, les résultats vides
  et l'indexation de toutes les langues.

**[Langue & Multilingue]**
- **Détection automatique de la langue** (`whoosh_modern.linguistics.detection`) :
  `StopwordDetector` et `LangDetectProvider` pour la détection automatique de la langue
  avec des langues prises en charge configurables.
- **Registre des langues** (`whoosh_modern.linguistics.registry`) :
  `LanguageRegistry`, `StemmerRegistry` et `LanguageProfile` pour une résolution centralisée
  langue/analyseur/racinisateur avec `get_default_registry()`.
- **Analyseur multilingue** (`whoosh_modern.linguistics.analyzers`) :
  `MultiLanguageAnalyzer` applique plusieurs analyseurs de langues simultanément
  pour l'indexation multilingue.
- **Préréglages d'analyseur** (`whoosh_modern.analysis.stemmer_presets`) :
  `AnalyzerPresets.documentation()`, `.ecommerce()`, `.blog()`, `.multilingual()`
  pour les scénarios de recherche courants.
- **Analyseur d'explication** (`whoosh_modern.linguistics.explain`) :
  `ExplainAnalyzer`, `AnalysisExplanation` et `TokenExplanation` exposent le pipeline
  de tokenisation/racinisation pour la visualisation dans Search Studio.
- **Analyseur de racinisation avec cache** (`whoosh_modern.analysis.cached_stemming_analyzer`) :
  `CachedStemmingAnalyzer` enveloppe les analyseurs de langues avec un cache LRU
  (`cache_size=50000`) pour les jetons répétés.
- **Remplacement de la racinisation par dictionnaire** (`whoosh_modern.linguistics.dictionary_stem_override`) :
  `DictionaryStemOverride` permet de contourner la racinisation Snowball avec des dictionnaires métier
  (JSON/Wiktionnaire).
- **Profileur de racinisation** (`whoosh_modern.profiling.stemmer_profiler`) :
  `StemmerProfiler` et `StemmerProfilerReport` mesurent la réduction du vocabulaire,
  la réduction estimée de la taille de l'index et le temps moyen de racinisation par jeton.
- **SearchApplication multilingue** (`whoosh_modern.application`) :
  `SearchApplication` accepte désormais les paramètres `language_detector` et
  `dictionary_stem_overrides` ; `FieldConfig` prend en charge `language="auto"`
  avec résolution par le détecteur.
- **Configuration du moteur de recherche** (`whoosh_modern.config`) :
  `SearchConfig` inclut désormais un bloc `searcher` avec `SearcherConfig(weighting)`,
  `SearcherEngine` le construit à partir de la configuration, et `SearchApplication` accepte un
  paramètre `searcher` utilisé dans `search()` pour ouvrir l'index avec le modèle de pondération configuré
  (`BM25F`, `BM25`, `TF_IDF`, `PL2`, `DFree`, `Frequency`).
- **Performances des embeddings v4.0** (`whoosh_modern.embeddings`,
  `whoosh_modern.indexing`, `whoosh_modern.vector`) :
  - **FastEmbedProvider** : ajout du préréglage `"fast"` pour la sélection automatique du
    modèle le plus rapide disponible (`bge-small-en-v1.5` ou `snowflake-arctic-embed-s`) ;
    ajout du paramètre `threads` pour ajuster le nombre de threads d'ONNX Runtime via
    `OMP_NUM_THREADS`/`ORT_NUM_THREADS` ; ajout de préréglages de modèles pour le multilingue
    (`paraphrase-multilingual-MiniLM-L12-v2`) et d'autres variantes.
  - **ProviderPool** (`whoosh_modern.embeddings.provider_pool`) : pool sécurisé pour les threads
    d'instances de fournisseurs d'embeddings avec distribution round-robin et
    `embed_batch()` parallèle basé sur `ThreadPoolExecutor` entre les instances.
  - **EmbeddingBatchWriter v4.0** (`whoosh_modern.indexing.embedding_writer`) :
    cache LRU sécurisé pour les threads (`ThreadSafeLRUCache`), gestion stricte des erreurs
    (`strict_errors=True`), validation des dimensions, mutation de documents en place,
    déduplication de lots et métriques de performance via `get_stats()`.
  - **EmbeddingMiddleware v4.0** (`whoosh_modern.middleware.embedding`) :
    mode d'accumulation par lots avec `batch_size` configurable (par défaut 32) qui
    appelle `embed_batch()` au lieu de `embed()` par document pour un gain de débit de +33 %.
  - **ONNXEmbeddingProvider** : ajout de `use_cuda=True` pour la détection automatique de CUDA
    avec repli sur le CPU ; ajout de `intra_op_num_threads`, `inter_op_num_threads`
    et `graph_optimization_level` pour l'optimisation à l'exécution.
  - **NumpyProvider v4.0** (`whoosh_modern.vector.numpy_provider`) : similarité cosinus vectorisée
    via `matrix @ query` avec `np.argpartition` pour une sélection top-k en O(N) ;
    consolidation paresseuse de la matrice ; stockage en float32 pour une utilisation mémoire réduite de -50 %.
  - **Préchargement des modèles** (`whoosh_modern.embeddings.model_preload`) :
    `preload_embedding_model_async()` et `preload_embedding_model()` pour
    un échauffement de modèle asynchrone/synchrone au démarrage.

**[Autres]**
- **Documentation** (`website/docs/modern/synonyms.md`) : ajout de la section sur l'intégration
  de l'indexation du Wiktionnaire couvrant `import_wiktionary_index()`,
  l'intégration de `SearchApplication` et le câblage du middleware.

### Changements majeurs (Breaking Changes)

- **Modification du fournisseur d'embeddings par défaut** : Le fournisseur d'embeddings par défaut dans
  `EmbeddingConfig` est désormais `"libembedding"` (nécessite l'option supplémentaire `libembedding-ng`).
  Auparavant, il s'agissait de `None` (aucun embedding par défaut). Pour utiliser FastEmbed ou
  ONNX à la place, définissez explicitement `provider: "fastembed"` ou `provider: "onnx"`
  dans votre configuration d'embeddings. L'option supplémentaire `embeddings` n'inclut plus
  `sentence-transformers` (dépendance PyTorch) ; utilisez l'option supplémentaire `embeddings-sentence-transformers`
  si nécessaire.

- **Modification du chemin d'importation** : Le projet a été renommé de `whoosh-reloaded` à
  `whoosh-ng`. Les modules d'extension modernes auparavant disponibles sous
  `whoosh_reloaded` sont désormais importables sous `whoosh_modern`. Le code existant
  utilisant `whoosh_reloaded` doit être mis à jour vers `whoosh_modern`. Les composants principaux de Whoosh
  restent disponibles sous l'espace de noms `whoosh`.

### Modifications

- **Distribution renommée** : De `whoosh-reloaded` à **`whoosh-ng`**.
- **Moteur de configuration** (`src/whoosh_modern/config/engines.py`) : ajout
  des sous-moteurs `SchemaEngine`, `AnalyzerEngine`, `DataSourceEngine`,
  `StorageEngine`, `SearchModelEngine`, `FacetEngine`, `PluginEngine` et
  `APIEngine` pour construire des composants Whoosh-NG concrets à partir d'un `WhooshNGConfig` fusionné.
- **Recherche vectorielle** (`src/whoosh_modern/vector/`) : ajout de `HnswlibProvider` pour
  la recherche de plus proches voisins approximatifs HNSW, complétant le `NumpyProvider` existant.
- **Framework d'embeddings** (`src/whoosh_modern/embeddings/`) : ajout
  du protocole `EmbeddingProvider`, `SentenceTransformersProvider`,
  `FastEmbedProvider` (moteur CPU par défaut via `fastembed`),
  `ONNXEmbeddingProvider` (convivial pour le CPU, zéro dépendance PyTorch),
  `EmbeddingModelRegistry` avec des modèles ONNX pré-enregistrés,
  `EmbeddingModelManager` pour le téléchargement/le cache/la vérification de somme de contrôle dans
  `~/.whoosh-ng/models/`, de la CLI `whoosh-ng-models`
  (`list|install|info|verify|remove|update`), et de `EmbeddingEngine`
  (`src/whoosh_modern/config/engines/embedding.py`) pour l'intégration de `ConfigEngine`
  (bloc YAML/JSON `embedding:`).
- **Documentation des embeddings** (`website/docs/modern/embeddings.md`) :
  guide dédié couvrant FastEmbed, ONNX, le gestionnaire/registre de modèles, la CLI,
  l'intégration de ConfigEngine, le protocole et un exemple exécutable.
- **Framework N-Gram moderne** (`src/whoosh_modern/analysis/`) : ajout de
  `AutoCompleteAnalyzer`, `EdgeNgramAnalyzer`, du type de champ `SEARCH_AS_YOU_TYPE`
  et de nouveaux `AnalyzerPresets` (autocomplete, partial_match, fuzzy,
  code_search, documentation, ecommerce, blog, multilingual).
- **Profileur N-Gram** (`src/whoosh_modern/profiling/ngram_profiler.py`) :
  ajout de `NgramProfiler` et `NgramProfilerReport` pour mesurer les performances
  de génération de n-grammes.
- **Autocomplétion WebSocket FastAPI** : ajout d'un point de terminaison persistant
  `WS /api/v1/autocomplete/ws` acceptant les messages `{"q":"..."}`
  et renvoyant `{"suggestions":[...}]`.
- **CoreStorageAdapter** (`src/whoosh_modern/storage/core_adapter.py`) : fait le pont entre
  le stockage principal `whoosh.filedb.filestore.FileStorage` et l'interface moderne `SyncStorageProvider`,
  exporté depuis `whoosh_modern.storage`.
- **Site de documentation** déplacé vers GitHub Pages : https://dorel14.github.io/Whoosh-NG/
- **La version de Python requise** est désormais `>=3.11`.
- **Nettoyage de la distribution** : suppression des fichiers `requirements*.txt` redondants ; consolidation des options
  (`dev`, `docs`, `metrics`, `vector`, `admin`, `linguistics`).

### Corrections

- **Régression SnapshotStorage** : suppression de l'appel dupliqué à `_safe_local_path()`
  et de la lecture S3 redondante dans `SnapshotStorage.read()` qui faisaient en sorte que la validation
  de traversée de chemin s'exécutait deux fois et que l'objet distant était récupéré deux fois par lecture.
- **Docstring de BatchAnalyzer** : corrigée pour refléter que le cache stocke
  les documents filtrés et non les résultats d'analyse.
- **Hiérarchie des exceptions** : `DataSourceError` hérite désormais de `WhooshError`
  (`src/whoosh/__init__.py`), fournissant une racine commune pour les erreurs principales et modernes.
- **ModernIndexBuilder** : le paramètre inutilisé `merge_policy` est désormais relié à
  `writer.commit(mergetype=...)` dans `_build_parallel()`.
- **Résolution du modèle ONNX par EmbeddingEngine** (`src/whoosh_modern/config/engines/embedding.py`) :
  Lorsque `provider: onnx` est configuré avec un `model` (un nom de modèle enregistré) mais
  sans `model_path`, le moteur utilise désormais `EmbeddingModelManager` pour télécharger et
  mettre en cache le modèle, puis dérive `model_path` et `tokenizer_dir` du cache local.
  Auparavant, le nom du modèle était transmis à tort comme `model_path`, ce qui
  échouait car `ONNXEmbeddingProvider` attend un chemin de fichier réel.
  Les paramètres explicites `model_path` / `tokenizer_dir` restent prioritaires lorsqu'ils sont fournis.
  Ajout du champ `expected_sha256` à `EmbeddingConfig` pour la vérification de la somme de contrôle
  durant le téléchargement du modèle.

### Modifications

- **Documentation des embeddings** (`website/docs/modern/embeddings.md`,
  `website/i18n/fr/docusaurus-plugin-content-docs/current/modern/embeddings.md`) :
  - Ajout de la section `Provider Model Naming` précisant que `FastEmbedProvider`
    utilise les noms de modèles HuggingFace téléchargés automatiquement par `fastembed`, tandis que
    `ONNXEmbeddingProvider` utilise des noms de modèles enregistrés téléchargés via
    `EmbeddingModelManager` ou des chemins de fichiers locaux explicites.
  - Mise à jour de l'exemple ONNX pour utiliser `EmbeddingModelManager.download()` au lieu de
    chemins de fichiers bruts.
  - Mise à jour de l'exemple YAML de vectorisation multi-champ pour omettre `source_field` /
    `target_field` au niveau racine lorsque `embedding_fields` est présent, avec une
    note de précédence claire.
  - Déplacement de la documentation sur la gestion des erreurs des fournisseurs de la section "Notes" vers une
    section dédiée `Error Handling` couvrant la configuration de la journalisation et le choix de conception.
- **Exemples d'embeddings** (`website/docs/examples/embeddings-fastembed.md`,
  `website/docs/examples/embeddings-onnx.md`) : mis à jour pour refléter le
  flux de travail `EmbeddingModelManager` pour les modèles ONNX et les règles de précédence de la vectorisation multi-champ.
- **EmbeddingMiddleware** (`src/whoosh_modern/middleware/embedding.py`) : Amélioration
  des messages de journalisation des avertissements pour inclure le nom du champ source et un aperçu tronqué
  du texte d'entrée pour un diagnostic plus facile. Mise à jour de la version du module à 3.1.0.

### Ajouts

- **LibEmbeddingProvider** (`src/whoosh_modern/embeddings/libembedding_provider.py`) :
  nouveau fournisseur d'embeddings par défaut enveloppant `libembedding.TextEmbedding` (uniquement CPU,
  zéro PyTorch). Prend en charge les préréglages `"fast"`, `"balanced"`, `"quality"` résolus
  via `TextEmbedding.from_mode()`, ainsi que des identifiants de modèles HF explicites.
- **Fournisseur par défaut** : `EmbeddingConfig.provider` utilise désormais `"libembedding"` par défaut.
- **EmbeddingEngine** (`src/whoosh_modern/config/engines/embedding.py`) : ajout
  de la branche `provider_type == "libembedding"` avec la propagation de `model`, `pooling`,
  `batch_size`, `cache_size`.
- **Options de packaging supplémentaires** : ajout de `libembedding = ["libembedding-ng>=1.5"]` et élargissement
  de l'option `embeddings` pour inclure `sentence-transformers` et `libembedding-ng>=1.5`.
- **Exemples** : `examples/embeddings_libembedding.py`, `examples/embeddings_onnx.py`.
- **Enrichissement de ModelInfo** (`src/whoosh_modern/embeddings/registry.py`) : ajout
  des champs `size_mb` et `license`.

### Modifications

- **ONNXEmbeddingProvider** (`src/whoosh_modern/embeddings/onnx_provider.py`) :
  `__repr__` affiche désormais `quantization` au lieu de `pooling`.
- **EmbeddingMiddleware** (`src/whoosh_modern/middleware/embedding.py`) : renommage
  du paramètre `strict_errors` en `strict` pour correspondre à la convention du plan.
- **EmbeddingModelManager** (`src/whoosh_modern/embeddings/model_manager.py`) :
  les URL de téléchargement direct incluent désormais `?download=true`.

### Corrections

- **Résolution du modèle ONNX par EmbeddingEngine** : déjà corrigé dans la version 5.1.0.

### En cours (suivi dans `.kilo/plans/1786003980063-whoosh-ng-roadmap.md`)
- Sprint F : Admin Studio (NiceGUI) + Gestionnaire de synonymes restants.

[5.1.0]: https://github.com/dorel14/whoosh-NG/releases/tag/v5.1.0
