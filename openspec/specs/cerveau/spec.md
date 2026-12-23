# cerveau Specification

## Purpose
Lire et écrire les fichiers du second cerveau en place, sans en sortir et sans toucher à plus que le geste demandé, quel que soit son plan de classement.

## Requirements

### Requirement: Confinement dans le cerveau
Le système SHALL refuser toute lecture ou écriture dont le chemin résolu sort de la racine du cerveau (ou d'une racine miroir pour un document), liens symboliques compris.

#### Scenario: Chemin remontant
- **WHEN** une lecture, une écriture ou une création vise `../secret.md` ou un chemin passant par un lien symbolique sortant
- **THEN** l'opération échoue avec « interdit » et le fichier visé reste inchangé

### Requirement: Écriture chirurgicale
Le système SHALL ne modifier, lors d'un changement de champ d'une tâche, que la ligne de ce champ dans le frontmatter ; le reste du fichier MUST rester identique à l'octet près, fins de ligne comprises.

#### Scenario: Changement de statut
- **WHEN** le statut d'une tâche passe de `a-faire` à `fait`
- **THEN** le fichier ne diffère de l'original que par la ligne `statut:`

#### Scenario: Modification du brief
- **WHEN** le brief d'une tâche est remplacé
- **THEN** le frontmatter et la section du registre sont conservés tels quels

### Requirement: Refus de l'écrasement concurrent
Le système SHALL refuser l'enregistrement d'un brief ou d'une note si le fichier a changé depuis sa lecture.

#### Scenario: Fichier modifié entre-temps
- **WHEN** un enregistrement présente un témoin de version périmé
- **THEN** il est refusé (conflit) et le contenu présent sur le disque est conservé

### Requirement: Adaptation au plan de classement
Le système SHALL lire les conventions du cerveau (dossiers de tâches, champ et valeurs de statut, fiche de contexte, dossiers ignorés, racines miroir) dans la configuration, sans imposer de structure.

#### Scenario: Autre vocabulaire de statuts
- **WHEN** la configuration déclare le champ `status` et les valeurs `todo` et `done`
- **THEN** les tâches sont lues et écrites avec ce champ et ces valeurs

### Requirement: Documents lus un dossier à la fois
Le système SHALL lister les documents d'un niveau un dossier par requête, sans parcours récursif, et SHALL rendre les sous-dossiers de documents à ouvrir ; un sous-dossier qui est un niveau du cerveau MUST NOT y figurer.

#### Scenario: Dossier de documents sur une racine miroir
- **WHEN** l'utilisateur ouvre les documents d'un niveau dont la racine miroir contient un dossier `Documents`
- **THEN** la réponse liste les fichiers du niveau et le dossier `Documents`, dont le contenu n'est lu qu'à son ouverture

### Requirement: Compteurs par type dans l'arbre
Le système SHALL fournir pour chaque niveau de l'arbre le nombre de tâches ouvertes, de notes et de documents présents dans le cerveau, propres au niveau et cumulés avec ses niveaux inférieurs ; la fiche de contexte d'un niveau MUST NOT être comptée comme une note.

#### Scenario: Filtre par notes
- **WHEN** la navigation est filtrée sur les notes
- **THEN** chaque niveau affiche son nombre cumulé de notes et les niveaux qui n'en ont aucune sont masqués

### Requirement: Index des documents des racines miroir
Le système SHALL relever en arrière-plan les noms des documents des racines miroir et SHALL servir listes et compteurs depuis cet index, sans relire la racine miroir à chaque consultation ; un document présent dans le cerveau et dans le miroir MUST être compté une seule fois.

#### Scenario: Miroir injoignable après relevé
- **WHEN** un dossier de documents est consulté alors que la racine miroir ne répond plus
- **THEN** la liste est servie depuis l'index

#### Scenario: Compteur d'un niveau
- **WHEN** un niveau a des documents dans un sous-dossier du miroir qui n'est pas un niveau
- **THEN** ces documents sont comptés dans ce niveau

### Requirement: Ouverture directe d'un document
Le système SHALL ouvrir un document dans l'application par défaut du poste, ou fournir son lien quand le miroir en définit un ; il MUST refuser d'ouvrir un fichier exécutable ou situé hors du cerveau.

#### Scenario: Fichier exécutable
- **WHEN** l'ouverture vise un fichier `.desktop` ou marqué exécutable
- **THEN** elle est refusée

### Requirement: Aperçu des documents
Le système SHALL fournir le début d'un fichier texte (borné), et un PDF d'aperçu d'un document bureautique converti hors du cerveau ; il MUST NOT écrire dans le cerveau pour produire un aperçu.

#### Scenario: Document Word
- **WHEN** l'aperçu d'un fichier `.docx` est demandé
- **THEN** un PDF est rendu, mis en cache dans le dossier d'état, et la liste des fichiers du cerveau est inchangée

#### Scenario: Fichier binaire demandé comme texte
- **WHEN** le texte d'un fichier binaire est demandé
- **THEN** la demande est refusée

### Requirement: Édition des fichiers texte
Le système SHALL permettre de modifier un fichier texte du cerveau ou d'une racine miroir, et SHALL refuser l'enregistrement si le fichier a changé depuis sa lecture ou s'il est trop volumineux pour avoir été lu en entier.

#### Scenario: Enregistrement concurrent
- **WHEN** un enregistrement présente un témoin de version périmé
- **THEN** il est refusé et le contenu présent sur le disque est conservé

### Requirement: Édition du texte des documents Word et PowerPoint
Le système SHALL permettre de modifier le texte d'un paragraphe d'un document `.docx` ou `.pptx` ; seuls les paragraphes modifiés MUST changer, toutes les autres parties du fichier restant identiques ; une copie du fichier d'avant modification SHALL être gardée hors du cerveau.

#### Scenario: Modification de deux paragraphes
- **WHEN** deux paragraphes d'un document Word sont modifiés
- **THEN** le XML du document ne diffère que par le texte de ces deux paragraphes, et les images et styles sont inchangés

#### Scenario: Diapositives
- **WHEN** un paragraphe de la deuxième diapositive est modifié
- **THEN** seule cette diapositive change

### Requirement: Donnée protégée confirmée
Le système SHALL exiger une confirmation explicite avant d'écrire dans un fichier qui correspond aux motifs de données protégées.

#### Scenario: Écriture sans confirmation
- **WHEN** l'enregistrement d'un fichier protégé arrive sans confirmation
- **THEN** il est refusé avec une demande de confirmation et le fichier est inchangé
