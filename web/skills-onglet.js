// Rôle : onglet « Skills » du volet gauche — arborescence des skills par famille (rendu partagé : skills-vue.js) ; un clic ouvre le
//        SKILL.md du skill dans l'éditeur de l'écran « Consignes et skills » (mêmes gardes, mêmes confirmations d'écriture).
// Frontières : GET /api/consignes seulement, à l'ouverture de l'onglet (notes.js) ; poste seulement (INV-CONSIGNES-1) : l'appareil distant
//        reçoit le refus du serveur, affiché comme sur l'écran Consignes. N'écrit rien.
// INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { ouvrirVue, erreur } from './store.js';
import { t } from './langues.js';
import { skillsParFamille } from './skills-vue.js';

async function ouvrirSkill(s) {
  const f = s.fichiers.find((x) => x.rel === 'SKILL.md');
  if (!f) return;
  try {
    const m = await import('./consignes.js');
    if (!m.demander(f.chemin)) ouvrirVue('consignes');
  } catch (e) { erreur(e.message); }
}

const ligne = (s) => h('button', { type: 'button', class: 'sk-ligne', 'data-id': 'sk-skill', 'data-nom': s.nom, title: s.dossier, onclick: () => ouvrirSkill(s) },
  h('b', null, s.nom), s.role ? h('span', { class: 'note' }, s.role) : null,
  s.declencheur ? h('span', { class: 'note' }, `${t('consignes.declencheur')} : ${s.declencheur}`) : null);

export async function dessinerOngletSkills(zone) {
  try { remplacer(zone, h('div', { class: 'sk-arbre', 'data-id': 'sk-arbre' }, skillsParFamille(await api('/consignes'), ligne, 'sk'))); }
  catch { remplacer(zone, h('p', { class: 'note' }, t('consignes.poste_seulement'))); }
}
