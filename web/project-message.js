// Rôle : saisie du premier message d'une conversation de projet, chargée au clic sur « Conversation » (INV-REACTIVITE-1).
// Frontières : appelé par pilotage.js ; POST /pilotage crée la tâche de conversation (INV-PILOTAGE-1). INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { post } from './api.js';
import { ouvrir, erreur } from './store.js';
import { t } from './langues.js';

export function fillMessage(zone, cible, created) {
  const ta = h('textarea', { rows: 2, 'aria-label': t('pilotage.message_aria'), placeholder: t('pilotage.message_invite') });
  const envoyer = async (e) => {
    e?.preventDefault();
    const texte = ta.value.trim();
    if (!texte) return;
    try {
      const r = await post('/pilotage', { noeud: cible, texte });
      created(r.tache); ta.value = ''; ouvrir(r.tache);
    } catch (x) { erreur(x.message); }
  };
  ta.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.ctrlKey) envoyer(e); });
  remplacer(zone, h('form', { class: 'composer', onsubmit: envoyer },
    h('div', { class: 'c-ligne' }, ta, h('div', { class: 'c-col' }, h('button', { class: 'btn', type: 'submit' }, t('pilotage.envoyer'))))));
}
