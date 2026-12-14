// Rôle : bandeau de premier usage du mode discussion, chargé à la première tâche ouverte sur un poste qui ne l'a jamais vu (INV-REACTIVITE-1).
// Frontières : appelé par discussion.js, qui vérifie qu'il n'a pas été vu (INV-DISCUSSION-2) ; DOM, localStorage et PUT /api/interface (marque « vu »).
import { $, h } from './dom.js';
import { t } from './langues.js';
import { changerInterface } from './interface.js';
import { VU } from './discussion.js';

// Premier usage : un bandeau dit où sont passés l'arbre, les notes et les autres boutons. Il prend sa place dans la pile des bandeaux
// (bandeaux.js : un seul à la fois, avant le corps), donc ne recouvre ni le titre ni le fil ; il ne s'affiche qu'une fois (marqué vu dès
// l'apparition) et se referme seul à la première interaction (clic, touche) ou après 20 s.
export function showTip() {
  if (document.querySelector('[data-id="bulle-discussion"]')) return;
  const ecoute = (e) => { if (!e.target.closest?.('.bulle-discussion')) fermer(); };
  const fermer = () => {
    document.querySelector('[data-id="bulle-discussion"]')?.remove();
    for (const ev of ['pointerdown', 'keydown']) document.removeEventListener(ev, ecoute, true);
  };
  try { localStorage.setItem(VU, '1'); } catch { /* sans effet */ }
  changerInterface({ vu: 'discussion' }).catch(() => { /* hors ligne : le navigateur s'en souvient déjà */ });
  $('#bandeaux').append(h('div', { class: 'bulle-discussion', role: 'status', 'data-id': 'bulle-discussion' },
    h('b', null, t('discussion.bulle_titre')), h('span', null, t('discussion.bulle_texte')),
    h('button', { type: 'button', class: 'btn petit primaire', 'data-id': 'bulle-compris', onclick: fermer }, t('discussion.compris'))));
  // L'interaction qui a ouvert la tâche est déjà passée : l'écoute commence après elle. Un clic sur le bandeau lui-même le déplie (bandeaux.js).
  setTimeout(() => { for (const ev of ['pointerdown', 'keydown']) document.addEventListener(ev, ecoute, true); }, 300);
  setTimeout(fermer, 20000);
}
