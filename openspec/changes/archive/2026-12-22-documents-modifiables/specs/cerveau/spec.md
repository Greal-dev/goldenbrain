## ADDED Requirements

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
