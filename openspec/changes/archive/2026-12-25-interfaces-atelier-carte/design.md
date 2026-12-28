# Conception

Socle commun (`socle.ts`) : route, sélection, niveaux, thème, garde de saisie. Fiches, discussion, édition, création et paramètres sont partagés ; seules la navigation et la charte changent. Charte : jetons CSS sous `[data-coque=…]`, dans `style.css`.

## Atelier
- Densité : pas de 3,4 px, corps 13 px, lignes de 26 px. IBM Plex Sans ; IBM Plex Mono pour le filtre, les chemins et les compteurs.
- Gris neutres, un bleu pour l'actif, or réservé à ce qui attend l'utilisateur, rouge aux retards.
- Onglets : un clic ouvre un aperçu remplacé par le suivant ; double-clic ou saisie en cours le gardent. Fermer un onglet non enregistré demande confirmation.
- Filtre : mots libres, `est:`, `statut:`, `projet:`, `prio:`, `-` pour exclure ; un qualificatif inconnu est signalé.
- Le changement par lot ne propose pas « Validé » : valider reste un geste par tâche.

## Carte
- Pavage « squarifié » ; poids = tâches^0,65 + 0,8, pour que les petits lieux restent lisibles.
- Teintes d'altitude selon la dernière activité (un jour, une semaine, un mois, avant). Un rouge de balise, réservé à ce qui attend l'utilisateur. Bricolage Grotesque.
- Chaque région montre autant de titres que possible, les plus pressants d'abord ; les autres tâches sont des points cliquables. Un titre se glisse sur une région pour changer de lieu.
- Une question (rouge) bloque un agent ; une tâche terminée à valider (coche, petit point) n'est comptée qu'à part. Quand un seul lieu contient tout, la carte montre directement son contenu.
- Décisions rangées par genre : questions, interrompues, à valider, fichiers à trier.
- Zoom de 300 ms, supprimé si le système demande moins d'animations.
- Ligne de commande : Entrée ouvre le premier résultat, sinon crée. Envoyer à un agent exige Ctrl+Entrée ou un choix explicite.

## Mesures du 25/12/2026 (processeur à 1,4 GHz)
Premier affichage, 237 tâches : Volets 430 ms, Atelier 500 ms, Carte 470 ms. 5 000 tâches : Atelier 660 à 810 ms, Carte 570 à 610 ms ; tri du tableau 20 à 60 ms. Contraste minimal de la Carte : 4,8 le jour, 5,4 la nuit.
