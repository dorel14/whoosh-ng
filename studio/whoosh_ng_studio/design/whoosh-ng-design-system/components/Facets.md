# Facets

Panneau de facettes à gauche d'une page de résultats : il affiche les filtres actifs, puis une carte par champ facetté (termes, plage numérique, plage de dates ou date) avec le nombre de résultats de chaque valeur.

**Le consommateur fournit** les facettes renvoyées par la recherche (pour chaque champ : son libellé, son type `terms`, `range`, `slider`, `date_range` ou `date`, ses valeurs et leurs comptes), les valeurs sélectionnées, et les actions « cocher / décocher », « retirer un filtre », « tout effacer », « voir plus ».

Structure :
- `aside.wng-facets` (264px de large) contient `.wng-active` puis une `section.wng-facet` par champ.
- Filtres actifs : titre en style `eyebrow` avec le lien « Tout effacer » (`accent-2`), puis un `.wng-filter` par valeur sélectionnée, sous la forme « Champ : valeur », avec un bouton × qui porte un `aria-label`. Masquer le bloc quand aucun filtre n'est actif.
- Facette de termes : `.wng-facet__head` (nom du champ en Space Grotesk, résumé à droite en `text-muted`, `aria-expanded`), puis la liste `.wng-facet__opt` : case à cocher, libellé, compte en `code-sm` aligné à droite.
- Facette de plage numérique : boutons radio pour les plages prédéfinies, puis `.wng-facet__range` avec deux champs min / max.
- Facette de plage de valeurs à curseur : `.wng-slider` (piste `slate-700`, portion choisie en `gradient-primary`, poignées blanches cerclées d'`accent`), bornes du champ sous le curseur (`.wng-slider__scale`), puis les deux champs min / max reliés au curseur et le nombre de résultats dans la plage (`.wng-facet__hint`). L'unité va dans le résumé de l'en-tête (« Ko »). Le consommateur fournit min, max et pas du champ, et la plage choisie.
- Histogramme `.wng-histo` (optionnel, au-dessus du curseur) : une barre `.wng-histo__bar` par intervalle égal entre min et max, hauteur proportionnelle au nombre de résultats ; barres dans la plage en `accent` (`.wng-histo__bar--in`), hors plage en `slate-700`, survol en `sky-400`. Chaque barre est un bouton : un clic sélectionne son intervalle, Maj+clic étend la plage jusqu'à elle ; son `aria-label` et son infobulle donnent l'intervalle et le compte. Le consommateur fournit les comptes par intervalle (10 à 30 intervalles).
- Facette de plage de dates : boutons radio pour les plages prédéfinies (7 derniers jours, 30 derniers jours, Cette année, Personnalisée), chacune avec son compte, puis `.wng-facet__dates` avec deux `.wng-facet__field` « Du » / « Au » (`input type=date`). Les champs ne s'activent que sur « Personnalisée ».
- Facette de date : un seul `.wng-facet__field--wide` « Date » pour filtrer un jour précis.

Règles :
- Trier les valeurs par compte décroissant ; en afficher 5 au plus, puis « Voir plus (n) ».
- Dates affichées au format JJ/MM/AAAA, plage écrite « 01/01/2024 – 15/12/2026 » (tiret demi-cadratin entouré d'espaces) ; « Au » ne peut pas précéder « Du ». Les plages prédéfinies se calculent à la date du jour, bornes incluses.
- Les comptes sont toujours affichés, avec séparateur de milliers (`1 284`). Une valeur à 0 résultat reste visible mais désactivée (`.wng-facet__opt--empty`).
- Une valeur sélectionnée apparaît à la fois cochée dans sa facette et dans les filtres actifs.
- Curseur : la poignée min ne dépasse jamais la poignée max ; lancer la recherche au relâchement de la poignée, pas pendant le glissement.
- Recalculer les comptes après chaque sélection ; ne pas recharger la page entière.
- Sur mobile, le panneau passe dans un tiroir ouvert par un bouton secondaire « Filtres (n) ».
