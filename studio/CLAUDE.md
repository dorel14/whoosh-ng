## Design system (interface NiceGUI)

Ce dossier deviendra la distribution séparée `whoosh-ng-studio` (module `whoosh_ng_studio`) (versions propres, à partir de 0.1.0, qui requiert whoosh-ng 8.0.0). Le Studio n'utilise que l'API publique de whoosh-ng (`whoosh_modern`, FastAPI) ; le core ne l'importe jamais.

Toute interface de ce projet est en NiceGUI et suit le design system whoosh-ng, dans `whoosh_ng_studio/design/whoosh-ng-design-system/`.
- Lis `whoosh_ng_studio/design/whoosh-ng-design-system/README.md` avant tout travail d'interface (couleurs, typographie, ton, logo), puis le guide du composant concerné dans `components/`.
- Le thème est dans `whoosh_ng_studio/theme.py` (`from whoosh_ng_studio import theme`) : appelle `theme.apply()` une fois avant `ui.run(dark=True)`. Thème sombre uniquement.
- Construis les écrans avec ses helpers : `header()`, `logo()`, `icon()`, `primary_button()` (une seule action principale par vue), `secondary_button()`, `search_field()`, `tag()`, `eyebrow()`, `code_block()`.
- Barre de recherche principale : `search_suggest(fetch, on_search, on_open, recent=..., on_forget=...)` (propositions à la frappe, anti-rebond 200 ms, clavier ↑ ↓ ↵ Échap) ; `fetch(texte)` interroge whoosh-ng et renvoie `{'queries': [...], 'results': [{'id', 'title', 'meta', 'score'}]}` ; règles dans `components/SearchSuggest.md`. `search_field()` reste pour les champs de filtre simples.
- Pages de résultats : panneau de facettes à gauche, avec `facets_panel()` contenant `active_filters()`, puis `terms_facet()`, `range_facet()` (curseur min / max pour les valeurs numériques : taille, score, prix… ; avec `buckets=`, les comptes par intervalle, un histogramme cliquable s'affiche au-dessus), `date_range_facet()` (plages prédéfinies + plage personnalisée) et `date_facet()` ; règles dans `components/Facets.md`. Les dates restent en ISO (AAAA-MM-JJ) dans le code et s'affichent en JJ/MM/AAAA (`fr_date()`). Recalcule les comptes après chaque sélection avec `@ui.refreshable`, comme dans `demo.py`. Un composant qui manque s'ajoute dans `whoosh_ng_studio/theme.py`, pas en style local dans une page.
- Couleurs Quasar disponibles : `primary` (bleu), `secondary` (cyan), `accent` (sky), `positive`, `negative`, `warning`, `muted`. Jamais de couleur hexadécimale en dur dans `.style()` : utilise ces couleurs ou les variables CSS (`var(--surface)`, `var(--space-4)`, `var(--radius-xl)`…).
- Styles de texte : classes `display`, `h1` à `h4`, `subtitle`, `body`, `body-sm`, `label`, `caption`, `eyebrow`, `code` (par ex. `ui.label('…').classes('h1')`).
- Logo : `theme.logo()` ou `icon()` — ne jamais le redessiner. Pas d'emoji dans l'interface.
- Démo de référence : `demo.py`.
