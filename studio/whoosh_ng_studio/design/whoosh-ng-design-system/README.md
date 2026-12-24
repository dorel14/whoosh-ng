whoosh-ng est une bibliothèque Python open source de recherche full-text et vectorielle, rapide, modulaire et extensible. Elle s'adresse aux développeurs et aux équipes qui veulent une solution de recherche puissante, flexible et ouverte. L'identité est sombre, technique et précise : un fond Deep Navy, deux accents bleu et cyan, et le mouvement du « W » qui file vers la droite.

## Ton et contenu

- **Tonalité** : moderne, technique, fiable, ouvert, performant. Phrases courtes, verbes d'action, faits vérifiables plutôt que superlatifs.
- **Le nom** s'écrit `whoosh-ng`, en minuscules, avec le trait d'union : dans le logo, les commandes (`pip install whoosh-ng`) et le texte. Les modules Python s'écrivent `whoosh` (cœur) et `whoosh_modern` (API moderne).
- **La devise** est en anglais et en capitales espacées : `FAST. MODULAR. EXTENSIBLE.` — trois mots, trois points, le dernier point en `accent-2`. Ne pas la traduire.
- **Les quatre piliers** de la marque, dans cet ordre : Rapide (performance optimisée), Modulaire (architecture à composants), Extensible (plugins et middlewares), Ouvert (open source et collaboratif).
- **Le vocabulaire produit** : Index, Plugin, Provider, Middleware — avec une majuscule quand ils désignent un concept de l'API.
- Pas d'emoji. Montrer du vrai code plutôt que le décrire :

```python
from whoosh_modern import SearchApplication, SQLSource
from whoosh_modern.storage import FileStorage

app = SearchApplication(
    source=SQLSource(query="SELECT * FROM docs", connection=db, allow_free_query=True),
    storage=FileStorage("indexdir"),
)
app.build()
results = app.search("python search engine")
```

## Couleurs

- Poser chaque page sur `bg` (deep-navy, `#020815`, le bleu nuit presque noir du logo) ; les cartes, champs et blocs de code sur `surface` (navy-900). Un seul thème : sombre. Ne pas éclaircir le fond vers du gris ardoise : l'identité est très sombre et ce sont les accents bleu et cyan qui portent la lumière.
- Texte principal en `text` (white), secondaire en `text-muted` (slate-400), sur `bg` comme sur `surface`.
- `accent` (blue-600) porte l'action principale, avec `on-accent` (white). Ne jamais écrire en blue-600 en petit texte : utiliser `accent-2` (cyan-500) pour les liens et les mots mis en avant.
- `accent-2` (cyan-500) marque l'actif et le « -ng » ; texte posé dessus en `on-accent-2` (deep-navy), jamais en blanc.
- `sky-400` sert aux surlignages et au `focus-ring`.
- États : `success`, `warning`, `danger`, toujours accompagnés d'un mot ou d'une icône — le vert et le rouge de la charte ne se distinguent que par la teinte. `danger` est lisible en texte sur `bg` et `surface`.
- Dégradés : `gradient-primary` (blue-600 → cyan-500) est celui du logo ; `gradient-sky` pour les états actifs. `gradient-deep` (bleu → violet) reste réservé aux illustrations.

## Typographie

- Titres en Space Grotesk SemiBold (`display`, `h1`–`h4`), sous-titres en Inter Medium (`subtitle`), corps en Inter Regular (`body`, `body-sm`), libellés en `label`.
- Code et commandes en JetBrains Mono (`code`, `code-sm`).
- Surtitres et devise en `eyebrow` : Montserrat Medium 12px, capitales, espacement 0,2em — la police la plus proche de la devise du logo.
- Toutes les familles sont servies par Google Fonts.
- Le wordmark du logo est une sans grasse italique, « whoosh » en `text` et « -ng » en `accent-2` : utiliser les fichiers du logo. Pour un titre de bannière qui doit l'évoquer, le style `wordmark` (Urbanist ExtraBold italique, la plus proche trouvée) en reprend l'allure, sans remplacer le logo.

## Espacement, rayons, bordures

- Grille de 4px : `space-2` entre les tags, `space-4` dans les blocs de code, `space-6` dans les cartes, `space-12` entre les sections.
- Rayons : `radius-md` pour boutons, tags et champs ; `radius-lg` pour les blocs de code ; `radius-xl` pour les cartes ; `radius-full` pour les pastilles.
- Séparer par des bordures et des surfaces plutôt que par des ombres : `border` (slate-800) pour les séparateurs, `border-control` (slate-500) pour le contour des contrôles.
- Focus clavier : anneau plein de 2px en `focus-ring`, décalé de 2px.

## Logo

- Utiliser `whoosh-ng-logo.png` (logo complet avec devise, sur fond sombre) et, aux petites tailles, `whoosh-ng-icon.png` (le W seul dans sa tuile, pour favicon et avatar).
- Le W symbolise la vitesse et le mouvement ; l'orbite (swoosh) représente la recherche et l'ouverture ; les lignes à gauche incarnent la performance.
- Respecter la zone de protection : aucun élément ne doit empiéter sur l'espace autour du logo, marqué par les croix de la charte.
- Ne pas recolorer, étirer, ni dessiner le logo en CSS. Sur fond clair, la charte prévoit une variante dont le W et « whoosh » passent en deep-navy (`whoosh-ng-logo-light-ref.png`, référence basse définition uniquement).

## Iconographie

- Icônes au trait (contour fin, coins arrondis), en `accent-2` ou `accent`, jamais en aplat : recherche, index, modulaire, plugin, stockage, vecteur, analytics, sécurité, performance, intégration.
- Aucun fichier d'icône n'est fourni avec la charte : le style correspond à Lucide (lucide.dev), à utiliser en attendant un jeu propre.

## Applications

- Terminal et documentation : fond `bg`, logo en tête, commandes en `code`.
- Supports (t-shirt, visuels) : logo blanc et cyan sur fond noir ou deep-navy.
- Motifs graphiques : les lignes de vitesse (traits arrondis en `gradient-primary`, de longueurs variées, qui filent vers la droite) et l'orbite (arc en `gradient-primary`). Pas d'aplats géométriques ni de blocs de couleur.

## Fichiers

- `tokens.css` : toutes les variables (`--bg`, `--accent`, `--space-4`, `--radius-md`…), les polices Google et une classe par style de texte (`.h1`, `.body`, `.eyebrow`…). À charger en premier.
- `components.css` : classes `wng-*` des composants (à charger après `tokens.css`). Guides d'usage dans `components/`.
- `tokens.json` : les mêmes valeurs en JSON, avec une note d'usage par token.
- `nicegui.css` : adaptation des composants Quasar/NiceGUI (boutons sans capitales, cartes, champs, chips, tables, couleurs du code).
- `assets/` : logo complet (`whoosh-ng-logo.png`), logo recadré pour l'interface (`whoosh-ng-logo-tight.png`) et icône (PNG sur fond sombre).
- Côté NiceGUI, tout se charge avec `whoosh_theme.apply()` (fichier `whoosh_theme.py` à la racine du projet).
