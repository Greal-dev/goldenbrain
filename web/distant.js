// Rôle : écran d'une tâche pilotée depuis l'app Claude (`/remote-control`, INV-REMOTE-1) : libellé et bouton Arrêter.
// Frontières : l'occupation (`distant`, `nom`) vient du serveur (`S.etat.occupees`) ; l'arrêt est un geste humain, le serveur rend la main.
import { h } from './dom.js';
import { post } from './api.js';
import { t } from './langues.js';
import { S, erreur } from './store.js';

export function noteDistant(el, id) { // vrai si la tâche est pilotée à distance (la note est alors posée)
  const occ = (S.etat.occupees || {})[id];
  if (!occ?.distant) return false;
  const arreter = async () => { try { await post(`/taches/${encodeURIComponent(id)}/distant/arreter`); } catch (e) { erreur(e.message); } };
  el.replaceChildren(t('distant.libelle', { nom: occ.nom }), ' ',
    h('button', { class: 'btn petit', type: 'button', 'data-id': 'distant-arreter', onclick: arreter }, t('distant.arreter')));
  return true;
}
