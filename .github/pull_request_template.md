## Ce que change cette demande

Ticket : Fixes #

## Comment l'essayer

## Vérifications
- [ ] `python scripts/check.py` est vert (tests, structure, carte du code, garde de publication)
- [ ] Aucune donnée personnelle ni réelle (INV-PUB-1) ; données de test fictives
- [ ] Documentation mise à jour dans le même commit
- [ ] Chaque commit est signé (`git commit -s`, DCO)

## Après l'envoi
Un mainteneur rejoue la porte sur sa CI locale (Linux et Windows) et contrôle la signature DCO à la main ; une revue automatique (IA) commente ensuite en P1 (bloquant), P2 (à reprendre), P3 (facultatif). La décision de fusion reste celle d'un mainteneur (voir CONTRIBUTING).
