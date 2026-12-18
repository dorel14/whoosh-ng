# Button

Déclenche une action ; `wng-btn--primary` pour l'action principale d'une vue, `wng-btn--secondary` pour les autres.

- Le consommateur fournit un `<button class="wng-btn wng-btn--primary|secondary">` et son libellé.
- Un seul bouton principal par vue. Libellé court, verbe à l'infinitif (« Installer », « Lancer la recherche »).
- Principal : fond `accent`, texte `on-accent`, survol `blue-800`. Secondaire : transparent, contour `border-control`, survol `surface`.
- Rayon `radius-md`, padding `space-2` × `space-4`, style `label`. Focus : 2px `focus-ring`.
- Ne pas mettre de dégradé sur un bouton.
