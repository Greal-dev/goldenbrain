Maquette validée et développement autorisé par l'utilisateur le 23/12/2026. Chaque lot s'essaie seul ; l'accès distant reste fermé jusqu'à son accord d'ouverture (1.5).

## 1. Accès privé et association

Essai : associer le téléphone, y ouvrir l'interface étroite actuelle, la révoquer, constater le refus.

- [x] 1.1 Porte distante, éteinte par défaut, refus sans jeton (pages, API, fichiers, flux)
- [x] 1.2 Association par code, révocation, expiration, journal ; `gb appareil`
- [x] 1.3 Table des gestes, fermée par défaut, confirmation exigée par le serveur
- [x] 1.4 Manifeste, service worker limité aux fichiers d'interface, écran « ne répond pas »
- [ ] 1.5 Revue de sécurité adversariale, puis accord de l'utilisateur
- [ ] 1.6 Activation et essai réel : flux, installation, certificat, retour de veille, message Telegram différé

## 2. Coquille mobile

Essai : retrouver une tâche par le tiroir, discuter, cocher une case dans sa fiche.

- [x] 2.1 Tiroir : arborescence, récents, recherche, création
- [x] 2.2 Accueil et conversation : saisie, envoi, mise en file, arrêt, brouillon, reprise au premier plan
- [x] 2.3 Page de projet et fiche de tâche
- [x] 2.4 Bouton Retour, glissement, appui long, thèmes, lecteur d'écran, contrôle à 360, 390 et 800 px

## 3. À traiter

Essai : répondre à une question et valider une tâche en moins de dix secondes.

- [x] 3.1 Tâches à valider dans `aujourdhui` et dans `gb aujourdhui`
- [x] 3.2 Écran filtré, carte de l'accueil, pastille
- [x] 3.3 Valider avec confirmation, renvoyer, relancer ou écarter une tâche interrompue

## 4. Fichiers de l'ordinateur

Essai : ouvrir un PDF de l'ordinateur, le joindre à une discussion ; constater qu'un fichier de clés n'apparaît pas.

- [x] 4.1 Dossiers cités par les tâches, lecture seule, exclusions, compte des éléments masqués
- [x] 4.2 Écran, aperçus, recherche par nom
- [x] 4.3 Joindre à une discussion, copier sur le téléphone

## 5. Notifications

Essai : téléphone verrouillé, une tâche passe à « attend ma réponse », la notification arrive et ouvre la tâche.

- [x] 5.1 Abonnement par appareil, effacé à la révocation
- [x] 5.2 Envoi sans contenu, signature par `openssl`, déclencheurs
- [ ] 5.3 Mesure sur le téléphone réel pendant une semaine ; sinon repli Telegram

## 6. Photo, fichier et vocal

Essai : photographier un document, dicter une consigne, envoyer les deux.

- [x] 6.1 Dépôt en flux, 20 Mo au plus, dans le dossier d'état
- [x] 6.2 Micro et transcription sur le poste, texte rendu dans la saisie
- [x] 6.3 Partage vers GoldenBrain depuis une autre application
