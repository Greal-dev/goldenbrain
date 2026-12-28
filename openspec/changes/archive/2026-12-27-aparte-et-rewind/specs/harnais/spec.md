## ADDED Requirements

### Requirement: Question à part et retour en arrière
Le système SHALL traiter `/aparte <question>` sur une copie jetable de la session, sans modifier la session de la conversation, et `/rewind [n]` en faisant reprendre la session avant les n derniers échanges. Les fichiers modifiés MUST NOT être touchés par `/rewind`. Un harnais qui ne sait pas faire ces gestes SHALL le dire.

#### Scenario: Question à part
- **WHEN** l'utilisateur envoie `/aparte <question>` dans une conversation ouverte
- **THEN** la réponse s'affiche et le message suivant reprend la session sans cet échange

#### Scenario: Retour en arrière
- **WHEN** l'utilisateur envoie `/rewind` puis un message
- **THEN** l'agent reprend la session sans le dernier échange
