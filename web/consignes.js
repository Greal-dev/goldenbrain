// Rôle : écran « Consignes et skills » (#consignes) — consignes de chaque assistant IA du poste (globales et règles), puis celles
//        du dossier de travail de chaque projet, puis les skills perso par famille (recherche instantanée) et leurs fichiers ; lecture, modification manuelle après
//        confirmation (copie de secours côté serveur), « Optimiser par IA » (tâche créée et lancée, suivie comme les autres).
//        En tête, la synchronisation de cette configuration entre vos postes (synchro.js, INV-SYNCCFG-1) ; « Versions » par fichier.
// Frontières : GET /api/consignes, GET|PUT /api/consignes/fichier, POST /api/consignes/optimiser (poste seulement, INV-CONSIGNES-1) ;
//        l'accès à un projet passe par sa vue existante (en-tête : Note, Dossier de travail), jamais dupliquée ici.
// INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur, ouvrir, ouvrirVue } from './store.js';
import { t } from './langues.js';
import { arbreSkills } from './skills-vue.js';
import { load, failure } from './skills-onglet.js';
import { vueMd } from './md-vue.js';

const enc = encodeURIComponent;
let editeur = null;
let panneau = null; // contenu du skill ouvert dans l'arbre (à droite) ; `editeur` reste le volet des consignes
let arbre = null;
let voulue = ''; // `<skill>/<fichier>` ouvert ou à ouvrir, reflété dans l'adresse (#consignes=…)
let branche = false; // poste branché sur le dépôt de configuration : chaque fichier montre ses versions

async function optimiser(chemin) {
  if (!confirm(t('consignes.optimiser_confirmer', { cible: chemin }))) return;
  try {
    const r = await post('/consignes/optimiser', { chemin });
    erreur(t('consignes.optimise', { titre: r.titre }), 'info', { libelle: t('consignes.voir_tache'), fn: () => ouvrir(r.id) });
  } catch (e) { erreur(e.message); }
}

const btnOptimiser = (chemin) => h('button', { class: 'btn petit', type: 'button', 'data-id': 'cs-optimiser', title: t('consignes.optimiser_titre'),
  onclick: (e) => { e.preventDefault(); optimiser(chemin); } }, t('consignes.optimiser'));

const ariane = (segments) => h('nav', { class: 'sk-ariane', 'data-id': 'sk-ariane', 'aria-label': t('consignes.ariane') },
  segments.map((g, i) => [i ? h('span', { 'aria-hidden': 'true' }, ' › ') : null,
    h('button', { class: 'b-lien', type: 'button', 'data-id': 'sk-ariane-seg', 'aria-current': i === segments.length - 1 ? 'page' : null,
      onclick: () => arbre.atteindre(g.noeud) }, g.libelle)]));

async function ouvrirFichier(chemin, skill = null, segments = null) {
  let d;
  try { d = await api(`/consignes/fichier?chemin=${enc(chemin)}`); } catch (e) { erreur(e.message); return; }
  const zone = h('textarea', { class: 'cs-texte', 'data-id': 'cs-texte', rows: 18, spellcheck: 'false', readonly: d.lecture_seule, 'aria-label': d.rel });
  zone.value = d.texte;
  const corps = /\.md$/i.test(d.chemin) ? vueMd({ cle: 'consignes', texte: () => zone.value, source: zone }).el : zone; // INV-MDVUE-1 : le textarea reste l'édition, le fichier est écrit entier
  const enregistrer = async () => {
    if (!confirm(t('consignes.confirmer', { fichier: d.chemin }))) return;
    try {
      const r = await api('/consignes/fichier', { methode: 'PUT', corps: { chemin: d.chemin, texte: zone.value } });
      erreur(t('consignes.enregistre', { copie: r.sauvegarde }), 'info');
    } catch (e) { erreur(e.message); }
  };
  const zoneEd = skill ? panneau : editeur;
  remplacer(zoneEd, skill ? [ariane(segments), btnOptimiser(skill.dossier)] : null, h(skill ? 'h4' : 'h3', null, d.rel), h('div', { class: 'note' }, d.chemin),
    d.motif ? h('p', { class: 'avertissement', 'data-id': 'cs-motif' }, d.motif) : null, corps,
    h('div', { class: 'ac-actions' },
      d.lecture_seule ? null : h('button', { class: 'btn primaire', type: 'button', 'data-id': 'cs-enregistrer', onclick: enregistrer }, t('consignes.enregistrer')),
      skill ? null : h('button', { class: 'btn', type: 'button', 'data-id': 'cs-fermer', onclick: () => { editeur.hidden = true; } }, t('consignes.fermer'))));
  if (skill) return;
  editeur.hidden = false;
  editeur.scrollIntoView({ block: 'nearest' });
}

const decouper = (v) => { const i = v.indexOf('/'); return i < 0 ? [v, 'SKILL.md'] : [v.slice(0, i), v.slice(i + 1)]; };
export const hashConsignes = () => (voulue ? `#consignes=${enc(voulue)}` : '#consignes');
function depuisArbre({ skill, fichier, segments }) {
  voulue = `${skill.nom}/${fichier.rel}`;
  if (location.hash.startsWith('#consignes')) history.replaceState(null, '', hashConsignes());
  ouvrirFichier(fichier.chemin, skill, segments);
}

function ligne(f, optimisable) {
  const garde = f.secret ? t('consignes.secret') : f.sortant ? t('consignes.sortant') : '';
  return h('li', { class: 'cs-fichier', 'data-id': 'cs-fichier', 'data-rel': f.rel },
    h('code', { title: f.chemin }, f.rel), ' ',
    garde ? h('span', { class: 'note' }, garde) : h('button', { class: 'btn petit', type: 'button', 'data-id': 'cs-ouvrir', onclick: () => ouvrirFichier(f.chemin) }, t('consignes.ouvrir')),
    !garde && optimisable ? [' ', btnOptimiser(f.chemin)] : null,
    !garde && branche ? [' ', h('button', { class: 'btn petit', type: 'button', 'data-id': 'cs-versions', onclick: () => import('./synchro.js').then((m) => m.montrerVersions(f.chemin, editeur)) }, t('synchro.versions'))] : null);
}

const liste = (fichiers, optimisable) => (fichiers.length ? h('ul', { class: 'cs-liste' }, fichiers.map((f) => ligne(f, optimisable)))
  : h('p', { class: 'note' }, t('consignes.aucun_fichier')));

function projet(p) {
  return h('li', { class: 'cs-projet', 'data-id': 'cs-projet' },
    h('button', { class: 'b-lien', type: 'button', 'data-id': 'cs-voir-projet', title: t('consignes.voir_projet'),
      onclick: () => ouvrirVue('cascade', `conteneur:${p.conteneur}`) }, p.titre),
    h('div', { class: 'note' }, p.racine), liste(p.fichiers, true));
}

// Arborescence (à gauche) et fichier choisi (à droite) : partagés par l'écran Consignes et la page Skills plein écran (dessinerSkillsPleine).
function disposition(d) {
  panneau = h('section', { class: 'sk-contenu', 'data-id': 'sk-contenu', 'aria-live': 'polite' }, h('p', { class: 'note' }, t('consignes.choisir_skill')));
  arbre = arbreSkills(d, { pref: 'cs', ouvrir: depuisArbre });
  return h('div', { class: 'sk-disposition', 'data-id': 'sk-disposition' }, arbre.el, panneau);
}

function dessiner(corps, d) {
  remplacer(corps,
    h('h3', null, t('consignes.globales')),
    d.assistants.length ? d.assistants.map((a) => h('section', { class: 'cs-assistant', 'data-id': `cs-assistant-${a.id}` },
      h('h4', null, a.libelle), h('div', { class: 'note' }, a.racine), liste(a.fichiers, true)))
      : h('p', { class: 'note' }, t('consignes.aucun_assistant')),
    h('h3', null, t('consignes.projets')), h('p', { class: 'note' }, t('consignes.projets_aide')),
    d.projets.length ? h('ul', { class: 'cs-liste' }, d.projets.map(projet)) : h('p', { class: 'note' }, t('consignes.aucun_projet')),
    h('h3', null, t('consignes.skills')),
    disposition(d));
}

export async function dessinerConsignes(zone) {
  editeur = h('section', { class: 'cs-editeur', 'data-id': 'cs-editeur', hidden: true });
  const corps = h('div', null, h('p', { class: 'note' }, t('consignes.lecture')));
  const synchro = h('div');
  remplacer(zone, h('div', { class: 'consignes', 'data-id': 'consignes' },
    h('h2', null, t('consignes.titre')), h('p', { class: 'note' }, t('consignes.aide')),
    h('details', { class: 'cs-synchro', 'data-id': 'cs-synchro', ontoggle: (e) => { if (e.target.open && !synchro.childNodes.length) import('./synchro.js').then((m) => m.dessinerSynchro(synchro)); } },
      h('summary', null, h('b', null, t('synchro.titre'))), synchro), editeur, corps));
  try { branche = !!(await api('/consignes/synchro')).branche; } catch { branche = false; }
  try { dessiner(corps, await load()); } catch (e) { remplacer(corps, failure(e, () => dessinerConsignes(zone))); return; }
  if (voulue) { arbre.aller(...decouper(voulue)); arbre.el.scrollIntoView({ block: 'start' }); }
}
/** Page Skills plein écran (#skills) : les seuls skills, arbre et fichier, sur toute la largeur. */
export async function dessinerSkillsPleine(zone) {
  const body = h('div', null, h('p', { class: 'note', role: 'status' }, t('consignes.skills_chargement')));
  remplacer(zone, h('div', { class: 'consignes skills-page', 'data-id': 'skills-page' }, h('h2', null, t('skills.titre')),
    h('p', { class: 'note' }, t('skills.aide')), body));
  try { remplacer(body, disposition(await load())); } catch (e) { remplacer(body, failure(e, () => dessinerSkillsPleine(zone))); }
}
// L'onglet « Skills » (skills-onglet.js) et l'adresse (#consignes=<skill>/<fichier>) désignent un fichier : ouvert tout de suite si l'écran est
// affiché, sinon à son prochain dessin.
export function fixerSkill(v) {
  voulue = v || '';
  if (!voulue || !arbre?.el.isConnected) return false;
  arbre.aller(...decouper(voulue));
  return true;
}
