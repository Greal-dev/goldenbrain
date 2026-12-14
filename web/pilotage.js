// Rôle : accès à la conversation d'un conteneur (chat de projet) depuis sa vue en cascade.
// Frontières : la conversation elle-même est le panneau d'une tâche (detail.js), ouverte par store.ouvrir ;
// ce module ne fait que la trouver, ou la faire créer au premier message (INV-PILOTAGE-1).
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { ouvrir, erreur } from './store.js';
import { t } from './langues.js';
import { charger } from './paresseux.js';

let noeud = null, tache = null;

export function boutonConversation(zone) {
  const b = h('button', { class: 'btn petit', type: 'button', hidden: true, 'data-pilotage': '' }, t('pilotage.conversation'));
  b.onclick = () => { if (tache) return ouvrir(tache);
    zone.hidden = !zone.hidden;
    if (zone.hidden) return;
    const cible = noeud; // la saisie arrive au premier clic (INV-REACTIVITE-1), sauf si la vue a changé de projet entre-temps
    charger('project-message').then((m) => {
      if (noeud !== cible) return;
      if (!zone.firstChild) m.fillMessage(zone, cible, (id) => { tache = id; });
      zone.querySelector('textarea').focus();
    }).catch((x) => erreur(x.message));
  };
  return b;
}

// INV-NATIF-1 : même geste que « Terminal » d'une tâche, sur la conversation du projet (créée au besoin).
export function boutonTerminal() {
  const b = h('button', { class: 'btn petit', type: 'button', hidden: true, 'data-pilotage-natif': '', title: t('pilotage.natif_titre') }, t('pilotage.natif'));
  b.onclick = async () => {
    try { const r = await post('/pilotage/natif', { noeud }); if (r.tache) tache = r.tache; erreur(t('detail.natif_ouvert', { harnais: r.harnais }), 'info'); } catch (x) { erreur(x.message); }
  };
  return b;
}

export async function majConversation(bouton, zone, cont, terminal) {
  const cible = cont ? cont.id : null;
  bouton.hidden = terminal.hidden = !cible;
  if (cible === noeud) return; // la vue se redessine souvent : on ne recherche qu'au changement de nœud
  noeud = cible; tache = null; zone.hidden = true; remplacer(zone);
  if (!cible) return;
  try {
    const r = await api(`/pilotage?noeud=${encodeURIComponent(cible)}`);
    if (noeud === cible) tache = r.tache;
  } catch (x) { erreur(x.message); }
  bouton.title = tache ? t('pilotage.ouvrir_titre') : t('pilotage.ecrire_titre');
}
