# Conception

- **Côte à côte.** `nouvelle.html` est servie par la même route que l'ancienne. Le choix est mémorisé par le navigateur (`gb0.interface`) ; `/` y conduit. Sous 928 px, l'interface du téléphone prend toujours la main.
- **Partagé, pas recopié** : `core.js` (requêtes, formats, Markdown sûr), `links.js` (liens cités), `appareils.js` et `Conversation` (`detail.js`) sont importés tels quels.
- **Fichiers à plat** : la porte ne sert que la racine de `gb/web/`, la compilation produit donc des noms simples et fixes, sans dossier.
- **Données** : un cache de lectures par adresse (`donnees.ts`), relu quand le flux signale un changement ; une réponse identique ne redessine rien.

## Charte

1. Police Figtree, 14 px ; titres 22, 17 px ; texte long 15 px sur 74 caractères au plus.
2. Grille de 4 px ; lignes de 32 px (arbre) et 52 px (listes).
3. L'or est réservé à ce qui attend l'utilisateur, et aux étoiles.
4. Le pétrole porte les actions et la sélection ; une seule action pleine par écran.
5. Rouge : retard, suppression, échec. Vert : validé.
6. Thèmes clair et sombre, suivant le système par défaut.
7. Vide : dire quoi faire. Chargement : lignes grises. Erreur : message du serveur et « Réessayer ».
8. Aucune animation d'ambiance ; 120 ms à l'ouverture d'un menu.
9. Une perte possible de saisie se confirme.
10. Tout au clavier, repère de focus visible.

La maquette validée est dans `~/Documents/Projets VS Code/goldenbrain-maquettes/`, hors du dépôt.
