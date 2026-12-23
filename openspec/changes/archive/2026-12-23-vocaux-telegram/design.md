# Conception

- **Une file, un fil.** Les vocaux passent par une file unique traitée dans l'ordre d'arrivée par un seul fil : deux transcriptions simultanées satureraient le poste et des vocaux transférés d'un bloc arriveraient dans le désordre. La lecture des messages et les messages texte ne l'attendent pas.
- **Commande configurable.** `transcrire = ["…", "{fichier}"]` dans `[telegram]` : le texte est lu sur la sortie standard, un code non nul est un échec. Délai : `transcrire_max_minutes` (30 par défaut).
- **Jeton.** L'adresse de téléchargement le contient : aucune erreur ne cite d'adresse, ni dans la réponse, ni au journal.
- **Taille.** Un bot ne télécharge pas au-delà de 20 Mo : la taille annoncée est contrôlée avant l'appel, la lecture est bornée.
- **Audio.** Il vit dans un dossier temporaire du dossier d'état, effacé dans tous les cas. Après un échec, l'original reste dans la discussion Telegram : une copie locale n'apporterait rien.
- **Modèle.** Mesures du 23/12/2026 sur ce poste (sans CUDA, 6 fils, int8), 77 s de lecture française : `small` 45 s et 13,9 % de mots faux (phrase inventée en fin d'un extrait court) ; `medium` 102 s et 5,1 % ; `large-v3-turbo` 121 s et 1,4 %. Retenu : `large-v3-turbo`, car une erreur part à l'agent comme une consigne.
- **Limite connue.** Un arrêt brutal du service perd les vocaux en file (l'original reste dans la discussion) ; `gb redemarrer` attend donc que la file soit vide.
