## ADDED Requirements

### Requirement: Lien vers un site rangé comme un fichier
Le système SHALL traiter un fichier `.url` comme un document : listé avec l'adresse du site, marqué favori, déplacé, supprimé. L'ouvrir SHALL ouvrir le site. Le système MUST NOT ouvrir une adresse autre que http ou https.

#### Scenario: Site en favori
- **WHEN** l'utilisateur crée un lien dans un projet, le marque favori, puis clique dessus dans la liste des favoris
- **THEN** le site s'ouvre dans le navigateur

#### Scenario: Adresse dangereuse
- **WHEN** un fichier `.url` désigne un fichier local ou une commande
- **THEN** rien ne s'ouvre et l'erreur le dit
