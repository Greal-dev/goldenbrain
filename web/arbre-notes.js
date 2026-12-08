// Rôle : les notes et dossiers du vault dans l'arbre unique du volet gauche (onglet « Tâches »), à leur place réelle :
// sous le projet (conteneur) ou le dossier de casquette qui les porte, le reste sous « racine du vault ».
// Frontières : API /vault/dossier (un niveau par requête, cache) ; compose des nœuds `dossier`, `note` et `attente` que arbre.js
// aplatit et dessine ; ouvre une note ou un tableau par store.js, jamais le contenu d'une note ; aucun glisser-déposer sur ces nœuds.
// Invariants portés : INV-ARBRE-5 (arbre unique), INV-NOTE-1 (le serveur n'expose ni lien symbolique, ni jonction, ni dossier exclu), INV-BASES-1 (▦ ouvre un tableau en lecture seule).
import { h } from './dom.js';
import { S, on, emit, parcourir, cleNoeud, fixerVoir, fixerOnglet } from './store.js';
import { ouvert } from './interface.js';
import { api } from './api.js';
import { t, tn } from './langues.js';

const enc = encodeURIComponent;
const VIDE = { dossiers: [], notes: [] };
const cache = new Map(), enVol = new Map();
let courant = '', minuteur = 0;
const dirname = (c) => (c.includes('/') ? c.slice(0, c.lastIndexOf('/')) : '');
const ancetres = (c) => c.split('/').slice(0, -1).map((_, i, a) => a.slice(0, i + 1).join('/'));

export const notesActives = () => S.voir.notes && ouvert('notes');
export const dossierCourant = () => courant;
export function noterCourant(n) {
  if (n.type === 'conteneur' || n.type === 'dossier') courant = n.id;
  else if (n.type === 'note') courant = dirname(n.id);
}

// Un dossier n'est lu qu'une fois. Un échec n'est jamais une boucle : le dossier devient vide (retenté par ↻), ou, si c'était une relecture, redemandé une fois.
export function demander(chemin, force = false) {
  if (!ouvert('notes')) return Promise.resolve(VIDE); // la route répondrait 409
  if (!force && cache.has(chemin)) return Promise.resolve(cache.get(chemin));
  if (enVol.has(chemin)) return enVol.get(chemin);
  let change = true; // une relecture identique ne redessine pas l'arbre : sous un flux d'écritures, il se redessinerait sans cesse (INV-REACTIVITE-1)
  const p = api(`/vault/dossier?chemin=${enc(chemin)}`).then(
    (d) => { change = !cache.has(chemin) || JSON.stringify(cache.get(chemin)) !== JSON.stringify(d); cache.set(chemin, d); return d; },
    () => { if (force) cache.delete(chemin); else cache.set(chemin, VIDE); return VIDE; },
  ).finally(() => { enVol.delete(chemin); if (change) emit('notes-arbre'); });
  enVol.set(chemin, p);
  return p;
}

// « Casquettes » n'existe pas dans tous les vaults : on lit la racine avant, pour ne jamais provoquer un 404.
async function demanderCasquettes() {
  const racine = await demander('');
  if (racine.dossiers.some((d) => d.nom === 'Casquettes')) return demander('Casquettes');
  cache.set('Casquettes', VIDE);
  return VIDE;
}

const codeDe = (n) => String(n.id).replace(/^casquette:/, '');
// Projets (conteneurs) et dossiers de casquette : ces dossiers sont déjà des nœuds de l'arbre, on ne les redouble pas dans un dossier parent.
function lieux() {
  const conts = new Set(), casq = new Map(); // casq : clé du nœud casquette → entrée de son dossier « Casquettes/<code>… »
  const noeuds = [...parcourir(S.arbre)];
  for (const n of noeuds) if (n.type === 'conteneur') conts.add(n.id);
  for (const n of noeuds) {
    if (n.type !== 'casquette') continue;
    const code = codeDe(n);
    const f = cache.get('Casquettes')?.dossiers.find((d) => (d.nom === code || d.nom.startsWith(`${code}-`)) && !conts.has(d.chemin));
    if (f) casq.set(cleNoeud(n), f);
  }
  return { conts, casq, places: new Set([...conts, ...[...casq.values()].map((f) => f.chemin)]) };
}

// Greffe les notes sur l'arbre : `passif` (recherche en cours) ne déclenche aucune lecture, seules les notes déjà lues se cherchent.
export function composer(noeuds, passif = false) {
  if (!ouvert('notes')) return noeuds;
  if (!passif && !cache.has('Casquettes') && S.arbre.some((n) => n.type === 'casquette')) demanderCasquettes();
  const { casq, places } = lieux();
  const contenu = (chemin) => {
    const d = cache.get(chemin);
    if (!d) return passif ? [] : [{ type: 'attente', id: `attente:${chemin}`, pour: chemin, titre: '' }];
    return [
      ...d.dossiers.filter((f) => f.nom !== 'taches' && !places.has(f.chemin)).map(dossier),
      ...d.notes.map((x) => ({ type: 'note', id: x.chemin, titre: x.nom, detail: x.titre })),
    ];
  };
  const dossier = (f) => ({ type: 'dossier', id: f.chemin, titre: f.nom, notes: f.notes, enfants: contenu(f.chemin) });
  const greffer = (ns) => ns.map((n) => {
    const enf = greffer(n.enfants || []);
    if (n.type === 'conteneur') return { ...n, enfants: [...enf, ...contenu(n.id)] };
    if (n.type === 'casquette' && casq.has(cleNoeud(n))) return { ...n, enfants: [...enf, dossier(casq.get(cleNoeud(n)))] };
    return n.enfants ? { ...n, enfants: enf } : n;
  });
  return [...greffer(noeuds), { type: 'dossier', id: '', titre: t('notes.racine'), racine: true, enfants: contenu('') }];
}

// Sans les tâches : les projets et casquettes restent, ils portent les notes.
export const sansTaches = (ns) => ns.filter((n) => ['casquette', 'operation', 'conteneur'].includes(n.type)).map((n) => ({ ...n, enfants: sansTaches(n.enfants || []) }));

export function ligneNote(n, { niveau, ouvert: o, enfants, focus }) {
  const k = cleNoeud(n);
  const pad = `padding-left:${6 + niveau * 14}px`;
  if (n.type === 'attente') return h('div', { class: 'arbre-attente', role: 'none', style: pad }, t('notes.chargement'));
  const chev = h('span', { class: `chev${enfants ? (o ? ' ouvert' : '') : ' vide'}`, 'aria-hidden': 'true' });
  const base = { role: 'treeitem', 'data-cle': k, 'data-niveau': niveau, 'aria-level': niveau + 1, tabindex: focus ? '0' : '-1', style: pad };
  if (n.type === 'dossier') {
    return h('div', { ...base, class: `ligne t-dossier${n.id === courant ? ' courant' : ''}`, 'aria-selected': 'false', 'aria-expanded': enfants ? String(o) : null,
      'aria-label': tn('notes.dossier_aria', n.notes ?? 0, { nom: n.titre }) },
    chev,
    h('span', { class: 'titre', title: n.racine ? t('notes.racine_titre') : n.id }, n.titre),
    n.notes != null ? h('span', { class: 'compte', title: tn('notes.compte_titre', n.notes) }, n.notes) : null,
    n.racine ? null : h('button', { class: 't-base', type: 'button', tabindex: '-1', 'data-id': 'voir-tableau', title: t('base.voir'), 'aria-label': t('base.voir_aria', { nom: n.titre }) }, '▦'));
  }
  const sel = S.vue === 'note' && !S.selection && S.note === n.id;
  return h('div', { ...base, class: `ligne t-note${sel ? ' sel' : ''}`, 'aria-selected': String(sel), 'aria-label': t('arbre.etiquette_note', { titre: n.titre }) },
    chev,
    h('span', { class: 'ico-note', 'aria-hidden': 'true', title: t('arbre.note_titre') }, '▤'),
    h('span', { class: 'titre', title: `${n.detail || n.titre}\n${n.id}` }, n.titre));
}

// Charge, un à un, les dossiers qui mènent à `dossier` et rend les clés à déplier (celle du projet ou de la casquette porteuse comprise).
export async function chemineVers(dossier) {
  if (!ouvert('notes')) return null;
  if (S.arbre.some((n) => n.type === 'casquette')) await demanderCasquettes();
  const { conts, casq, places } = lieux();
  let ancre = '';
  for (const p of places) if ((dossier === p || dossier.startsWith(`${p}/`)) && p.length > ancre.length) ancre = p;
  const cles = [];
  let cleAncre = null;
  if (!ancre) cles.push('dossier:');
  else if (conts.has(ancre)) { cleAncre = `conteneur:${ancre}`; cles.push(cleAncre); }
  else { cleAncre = [...casq].find(([, f]) => f.chemin === ancre)[0]; cles.push(cleAncre, `dossier:${ancre}`); }
  const lire = [ancre];
  let acc = ancre;
  for (const seg of dossier.slice(ancre.length).split('/').filter(Boolean)) { acc = acc ? `${acc}/${seg}` : seg; cles.push(`dossier:${acc}`); lire.push(acc); }
  for (const c of lire) await demander(c);
  return { cles, ancre: cleAncre };
}

export function voirDossier(chemin) {
  courant = chemin;
  fixerVoir({ notes: true });
  fixerOnglet('taches');
  emit('notes-reveler', { chemin, dossier: true });
}

// Après une écriture (SSE `note`) : seuls les dossiers déjà lus et ancêtres de la note sont relus.
export function evtNote(e) {
  const touches = ['', ...ancetres(e.chemin || '')].filter((c) => cache.has(c));
  clearTimeout(minuteur);
  minuteur = setTimeout(() => touches.forEach((c) => demander(c, true)), 300);
}
// « Casquettes » absent du vault y figure comme dossier vide factice (demanderCasquettes) : le relire provoquerait un 404.
export function actualiser() {
  const casquettes = cache.get('')?.dossiers.some((d) => d.nom === 'Casquettes');
  [...cache.keys()].filter((c) => c !== 'Casquettes' || casquettes).forEach((c) => demander(c, true));
}

export function initNotesArbre() {
  on('note-ecrite', (chemin) => evtNote({ chemin }));
  on('selection', () => { if (S.vue === 'note' && !S.selection && S.note) courant = dirname(S.note); });
}
