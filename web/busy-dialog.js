// Rôle : confirmation d'un geste refusé parce qu'un agent travaille la tâche (409 `occupee`, INV-VERROU-1), chargée au premier refus (INV-REACTIVITE-1).
// Frontières : branchée sur api.js par verrou.js ; rend vrai si l'utilisateur continue ; le serveur fait foi.
import { t } from './langues.js';
import { formulaire } from './dialogue.js';
import { heure } from './verrou.js';

export const confirmBusy = async (o) => (await formulaire({
  titre: o.terminal ? t('verrou.terminal') : t('verrou.agent'),
  texte: o.terminal ? (o.depuis ? t('verrou.texte_terminal_depuis', { titre: o.titre, heure: heure(o.depuis) }) : t('verrou.texte_terminal', { titre: o.titre }))
    : (o.depuis ? t('verrou.texte_agent_depuis', { titre: o.titre, heure: heure(o.depuis) }) : t('verrou.texte_agent', { titre: o.titre })),
  valider: t('verrou.continuer'), annuler: t('verrou.non'), focus: 'annuler',
})) !== null;
