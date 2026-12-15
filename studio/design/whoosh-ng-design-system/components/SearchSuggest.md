# SearchSuggest

Barre de recherche avec propositions à la frappe : suggestions de requêtes, premiers résultats et recherches récentes, dans un panneau sous le champ, navigable au clavier.

**Le consommateur fournit** une fonction qui reçoit le texte saisi et renvoie les propositions (requêtes complétées, résultats avec titre, méta et score), la liste des recherches récentes, et les actions « lancer la recherche », « ouvrir un résultat », « oublier une recherche récente ».

Structure :
- `.wng-suggest` contient le `.wng-search` (l'`input` porte `role="combobox"`, `aria-expanded`, `aria-controls`, `aria-activedescendant`) et le `.wng-suggest__panel` (`role="listbox"`), posé 6px sous le champ, fond `surface`, contour `slate-700`, rayon `radius-lg`, sans ombre.
- Groupes `.wng-suggest__group`, dans cet ordre : « Suggestions » (4 au plus, icône loupe), « Résultats » (3 au plus, icône document, titre + `.wng-suggest__meta` « Type · date », score en `.wng-suggest__side`). Titre de groupe en style `eyebrow`.
- Champ vide et focalisé : seulement « Recherches récentes » (5 au plus, icône horloge, bouton × pour oublier).
- Le texte qui correspond à la saisie est surligné en `<mark>` : couleur `accent-2`, graisse 500, sans fond.
- Pied `.wng-suggest__footer` avec les touches en `.wng-kbd` : ↑ ↓ naviguer, ↵ ouvrir, Échap fermer.

Comportement :
- Interroger le moteur 200 ms après la dernière frappe (anti-rebond), à partir de 2 caractères ; ignorer une réponse arrivée après une frappe plus récente.
- ↑ / ↓ déplacent la proposition active (`.wng-suggest__item--active`, fond `slate-800`, icône `accent-2`) en boucle ; ↵ ouvre la proposition active, ou lance la recherche si aucune n'est active ; Échap ferme le panneau ; un clic en dehors aussi.
- Une suggestion choisie remplace le texte du champ et lance la recherche ; un résultat choisi ouvre directement le document.
- Sans proposition : « Aucune proposition pour « texte » » en `text-muted`. Pendant le chargement, garder les propositions précédentes plutôt qu'un panneau vide.
