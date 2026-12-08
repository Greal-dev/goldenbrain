// Rôle : onglet « Skills » du volet gauche — l'arborescence des skills (rendu partagé : skills-vue.js) ; choisir un fichier l'ouvre, à droite, dans
//        l'écran « Consignes et skills » (contenu mis en forme, mêmes gardes et mêmes confirmations d'écriture).
// Frontières : GET /api/consignes seulement, à l'ouverture de l'onglet (arbre.js) ; poste seulement (INV-CONSIGNES-1) : l'appareil distant
//        reçoit le refus du serveur, affiché comme sur l'écran Consignes. N'écrit rien.
// INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { ouvrirVue, erreur } from './store.js';
import { t } from './langues.js';
import { arbreSkills } from './skills-vue.js';

async function ouvrir({ skill, fichier }) {
  try {
    const m = await import('./consignes.js');
    if (!m.fixerSkill(`${skill.nom}/${fichier.rel}`)) ouvrirVue('consignes');
  } catch (e) { erreur(e.message); }
}

export async function dessinerOngletSkills(zone) {
  try { remplacer(zone, h('div', { class: 'sk-onglet', 'data-id': 'sk-arbre' }, arbreSkills(await api('/consignes'), { pref: 'sk', ouvrir }).el)); }
  catch { remplacer(zone, h('p', { class: 'note' }, t('consignes.poste_seulement'))); }
}
