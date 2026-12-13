// Rôle : onglet « Skills » du volet gauche — l'arborescence des skills (rendu partagé : skills-vue.js) ; choisir un fichier l'ouvre, à droite, dans
//        l'écran « Consignes et skills » (contenu mis en forme, mêmes gardes et mêmes confirmations d'écriture).
//        Jamais de volet vide : « Chargement », puis l'arbre, ou la cause de l'échec avec « Réessayer ».
// Frontières : GET /api/consignes seulement, à l'ouverture de l'onglet (arbre.js) ; poste seulement (INV-CONSIGNES-1) : l'appareil distant
//        reçoit le refus du serveur (403), affiché comme sur l'écran Consignes. N'écrit rien.
// INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { ouvrirVue, erreur } from './store.js';
import { t } from './langues.js';
import { arbreSkills } from './skills-vue.js';

const LIMIT_MS = 20000; // une lecture à froid prend 1 à 5 s ; au-delà de 20 s, le serveur est saturé : le dire plutôt qu'attendre
let pending = null; // une seule lecture à la fois : rouvrir l'onglet pendant une lenteur n'ajoute pas de charge au serveur

async function ouvrir({ skill, fichier }) {
  try {
    const m = await import('./consignes.js');
    if (!m.fixerSkill(`${skill.nom}/${fichier.rel}`)) ouvrirVue('consignes');
  } catch (e) { erreur(e.message); }
}

export async function load() {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), LIMIT_MS);
  try { return await api('/consignes', { signal: stop.signal }); } finally { clearTimeout(timer); }
}

/** Cause de l'échec et « Réessayer » : partagé avec l'écran Consignes et la page Skills (consignes.js). */
export function failure(e, retry) {
  if (e.statut === 403) return h('p', { class: 'note' }, t('consignes.poste_seulement'));
  const reason = e.name === 'AbortError' ? t('consignes.skills_trop_long', { n: LIMIT_MS / 1000 }) : e.message;
  return h('div', { class: 'sk-onglet', 'data-id': 'sk-echec', role: 'alert' },
    h('p', { class: 'note' }, t('consignes.skills_echec', { motif: reason })),
    h('button', { class: 'btn petit', type: 'button', 'data-id': 'sk-reessayer', onclick: retry }, t('consignes.reessayer')));
}

async function draw(zone) {
  // Arbre déjà affiché : il reste visible pendant la relecture.
  if (!zone.querySelector('[data-id="sk-arbre"]')) remplacer(zone, h('p', { class: 'note', 'data-id': 'sk-chargement', role: 'status' }, t('consignes.skills_chargement')));
  try {
    const d = await load();
    const enlarge = h('button', { class: 'btn petit', type: 'button', 'data-id': 'sk-ouvrir-grand', onclick: () => ouvrirVue('skills') }, t('skills.ouvrir_en_grand'));
    remplacer(zone, h('div', { class: 'sk-onglet', 'data-id': 'sk-arbre' }, enlarge, arbreSkills(d, { pref: 'sk', ouvrir }).el));
  }
  catch (e) { remplacer(zone, failure(e, () => { remplacer(zone); dessinerOngletSkills(zone); })); }
}

export function dessinerOngletSkills(zone) {
  pending ||= draw(zone).finally(() => { pending = null; });
  return pending;
}
