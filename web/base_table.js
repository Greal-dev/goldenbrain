// Rôle : page « Base » du volet droit (#base=<dossier>) — un dossier du vault en tableau : une note par ligne, ses propriétés pour colonnes ;
// tri par en-tête, filtre par colonne, regroupement avec sous-totaux, calcul en pied choisi par colonne, colonnes visibles ; édition d'une cellule (double-clic ou Entrée), nouvelle ligne, nouvelle propriété.
// Frontières : lit GET /bases/table (filtre, tri, groupes et agrégats calculés par le serveur, INV-BASES-1) ; écrit une cellule par PUT /bases/cellule et crée une ligne par POST /bases/ligne (INV-BASES-2 : une propriété d’une note, 409 si elle a changé ailleurs) ;
// les réglages de vue vivent dans localStorage, par dossier ; ouvre une note par store.ouvrirNote, un wikilink par ponts.ouvrirLien.
// Chargé à la demande (app.js, INV-REACTIVITE-1).
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { ouvrirNote, erreur } from './store.js';
import { ouvrirLien } from './ponts.js';
import { t, LOCALE } from './langues.js';

const CLE = 'orch.base.', RECENTS = 'orch.bases.recents', WIKI = /^\[\[([^\]|#]+)[^\]|]*(?:\|([^\]]+))?\]\]$/;
let coque = null, dossier = '', reglages = null, donnees = null, version = 0, minuteur = 0, refocus = '';

const lireJson = (cle, defaut) => { try { return JSON.parse(localStorage.getItem(cle)) ?? defaut; } catch { return defaut; } };
const vierge = () => ({ tri: '', filtres: {}, groupe: '', agregats: {}, cachees: [], ajoutees: [] });
const sauver = () => localStorage.setItem(CLE + dossier, JSON.stringify(reglages));
const recents = () => lireJson(RECENTS, []);
function noterRecent(d) { localStorage.setItem(RECENTS, JSON.stringify([d, ...recents().filter((x) => x !== d)].slice(0, 8))); }

// Réglages d'interface → filtres du serveur (un champ vide ne filtre pas).
const OPS = { contient: 'contient', min: '>=', max: '<=', a: 'a' };
function filtresServeur() {
  const out = [];
  for (const [colonne, f] of Object.entries(reglages.filtres)) {
    for (const [k, op] of Object.entries(OPS)) if (f[k] !== undefined && f[k] !== '') out.push({ colonne, op, valeur: f[k] });
    if (f.est) out.push({ colonne, op: '=', valeur: f.est === 'oui' });
  }
  return out;
}

const nombre = (v) => (typeof v === 'number' ? v.toLocaleString(LOCALE, { maximumFractionDigits: 2 }) : v);
function lien(brut, depuis) {
  const m = WIKI.exec(brut);
  if (!m) return null;
  return h('a', { class: 'base-lien', href: '#', onclick: (e) => { e.preventDefault(); e.stopPropagation(); ouvrirLien(m[1].trim(), depuis); } }, (m[2] || m[1]).trim());
}
function cellule(v, type, depuis) {
  if (v == null || v === '') return null;
  if (type === 'case' || typeof v === 'boolean') return h('span', { class: `base-case${v === true ? ' coche' : ''}`, role: 'img', 'aria-label': t(v === true ? 'base.oui' : 'base.non') });
  if (Array.isArray(v)) return v.map((x) => h('span', { class: 'base-puce' }, typeof x === 'string' && lien(x, depuis) || String(x)));
  if (typeof v === 'string') return lien(v, depuis) || v;
  return typeof v === 'object' ? JSON.stringify(v) : String(nombre(v));
}

function changer(fn, immediat = true) {
  fn(); sauver();
  clearTimeout(minuteur);
  minuteur = setTimeout(charger, immediat ? 0 : 300);
}
const filtre = (col) => (reglages.filtres[col] ||= {});
function champ(col, cle, attrs) {
  const f = filtre(col);
  return h('input', { ...attrs, class: 'base-filtre', 'data-f': `${col}:${cle}`, value: f[cle] ?? '', 'aria-label': t('base.filtre_aria', { colonne: col }),
    oninput: (e) => changer(() => { f[cle] = e.target.value; }, false) });
}
function controleFiltre(c) {
  if (c.ajoutee) return null; // propriété sans valeur écrite : le serveur ne la connaît pas encore
  const f = filtre(c.nom);
  if (c.type === 'nombre') return [champ(c.nom, 'min', { type: 'number', step: 'any', placeholder: t('base.min') }), champ(c.nom, 'max', { type: 'number', step: 'any', placeholder: t('base.max') })];
  if (c.type === 'date') return [champ(c.nom, 'min', { type: 'date' }), champ(c.nom, 'max', { type: 'date' })];
  if (c.type === 'case' || c.type === 'liste') {
    const cle = c.type === 'case' ? 'est' : 'a', choix = c.type === 'case' ? [['oui', t('base.oui')], ['non', t('base.non')]] : (c.valeurs || []).map((x) => [x, x]);
    return h('select', { class: 'base-filtre', 'data-f': `${c.nom}:${cle}`, 'aria-label': t('base.filtre_aria', { colonne: c.nom }), onchange: (e) => changer(() => { f[cle] = e.target.value; }) },
      h('option', { value: '' }, t('base.tous')), choix.map(([v, l]) => h('option', { value: v, selected: f[cle] === v }, l)));
  }
  return champ(c.nom, 'contient', { type: 'search' });
}

function enTete(nom, libelle) {
  const sens = reglages.tri === nom ? 'ascending' : reglages.tri === `-${nom}` ? 'descending' : 'none';
  return h('th', { scope: 'col', 'aria-sort': sens }, h('button', { class: 'base-tri', type: 'button', 'data-col': nom,
    onclick: () => changer(() => { reglages.tri = reglages.tri === nom ? `-${nom}` : nom; }) }, libelle));
}
const valeurAgregat = (c, a) => { const fn = reglages.agregats[c.nom] ?? (c.type === 'nombre' ? 'somme' : ''); return fn ? nombre(a?.[c.nom]?.[fn]) ?? '—' : ''; };
function rangeeAgregats(cols, a, classe, premier) {
  return h('tr', { class: classe }, h('td', null, premier), cols.map((c) => h('td', { class: `base-agg t-${c.type}`, 'data-col': c.nom }, String(valeurAgregat(c, a)))));
}
function pied(cols) {
  return h('tfoot', null, h('tr', null, h('td', null, String(donnees.filtrees)), cols.map((c) => {
    const actuel = reglages.agregats[c.nom] ?? (c.type === 'nombre' ? 'somme' : '');
    return h('td', { class: `base-agg t-${c.type}`, 'data-col': c.nom },
      h('select', { class: 'base-choix-agg', 'aria-label': t('base.agregat_aria', { colonne: c.nom }), onchange: (e) => { reglages.agregats[c.nom] = e.target.value; sauver(); dessiner(); } },
        h('option', { value: '' }, t('base.agg.aucun')), c.agregats.map((fn) => h('option', { value: fn, selected: fn === actuel }, t(`base.agg.${fn}`)))),
      h('span', { class: 'base-valeur' }, String(valeurAgregat(c, donnees.agregats))));
  })));
}
// --- édition d'une cellule (INV-BASES-2) : une propriété d'une note, sous contrôle de version ---
const vide = (v) => v == null || v === '' || (Array.isArray(v) && !v.length);
const ISO = /^\d{4}-\d{2}-\d{2}$/;
function editeur(type, v) {
  if (type === 'case') return h('input', { type: 'checkbox', checked: v === true });
  if (type === 'nombre') return h('input', { type: 'number', step: 'any', value: v ?? '' });
  if (type === 'date') return h('input', { type: vide(v) || ISO.test(v) ? 'date' : 'text', value: v ?? '' });
  return h('input', { type: 'text', value: Array.isArray(v) ? v.join(', ') : v ?? '' });
}
function saisie(type, el) {
  if (type === 'case') return el.checked;
  if (type === 'nombre') return el.value === '' ? '' : Number(el.value);
  if (type === 'liste') return el.value.split(',').map((x) => x.trim()).filter(Boolean);
  const s = el.value.trim();
  return type === 'lien' && s && !s.startsWith('[[') ? `[[${s}]]` : type === 'date' ? s : el.value;
}
async function enregistrer(l, nom, valeur) {
  try {
    Object.assign(l, await api('/bases/cellule', { methode: 'PUT', corps: { chemin: l.chemin, propriete: nom, valeur, mtime_ns: l.mtime_ns } }));
  } catch (e) {
    // INV-NOTE-2 : la note a changé ailleurs, rien n'est écrit ; on propose de relire plutôt que d'écraser.
    if (e.statut === 409 && e.corps?.courante) erreur(t('base.conflit'), 'erreur', { libelle: t('base.relire'), fn: charger });
    else if (!e.annule) erreur(e.message);
    dessiner(); return;
  }
  dessiner(); charger();
}
function editer(td, l, c) {
  const v = l.valeurs[c.nom], type = Array.isArray(v) ? 'liste' : c.type;
  if (td.querySelector('.base-editeur') || (v !== null && typeof v === 'object' && !Array.isArray(v))) return;
  const el = editeur(type, v);
  let fini = false;
  const fin = (garder, clavier) => {
    if (fini) return;
    fini = true; if (clavier) refocus = `${l.chemin}\n${c.nom}`;
    const n = saisie(type, el), avant = vide(v) ? '' : v;
    // Une case vide laissée décochée n'écrit pas `false` : rien n'a été saisi.
    const apres = vide(n) || (n === false && avant === '') ? '' : n;
    td.replaceChildren();
    if (!garder || JSON.stringify(avant) === JSON.stringify(apres)) dessiner();
    else enregistrer(l, c.nom, n);
  };
  el.className = 'base-editeur';
  el.setAttribute('aria-label', t('base.editer_aria', { colonne: c.nom }));
  el.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); fin(e.key === 'Enter', true); }
  });
  el.addEventListener('blur', () => fin(true, false));
  td.replaceChildren(el);
  el.focus();
  el.select?.();
}
function ligne(l, cols) {
  const tache = l.valeurs.type === 'tache'; // INV-BASES-2 : frontmatter géré par le moteur
  return h('tr', { class: 'base-ligne', tabindex: '0', 'data-chemin': l.chemin, onkeydown: (e) => { if (e.key === 'Enter' && e.target === e.currentTarget) ouvrirNote(l.chemin); } },
    h('th', { scope: 'row', class: 'base-ouvrir', onclick: () => ouvrirNote(l.chemin) }, l.titre),
    cols.map((c) => {
      const td = h('td', { class: `t-${c.type}${tache ? ' base-lecture' : ''}`, 'data-col': c.nom, tabindex: '-1', title: tache ? t('base.tache_lecture') : null },
        cellule(l.valeurs[c.nom], c.type, l.chemin));
      if (!tache) {
        td.addEventListener('dblclick', () => editer(td, l, c));
        td.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target === td) { e.preventDefault(); e.stopPropagation(); editer(td, l, c); } });
      }
      return td;
    }));
}
function corps(cols) {
  if (!donnees.lignes.length) return h('tbody', null, h('tr', null, h('td', { colspan: cols.length + 1, class: 'vide' }, t('base.vide'))));
  if (!donnees.groupes) return h('tbody', null, donnees.lignes.map((l) => ligne(l, cols)));
  const typeGroupe = donnees.colonnes.find((c) => c.nom === reglages.groupe)?.type;
  return donnees.groupes.map((g) => h('tbody', { class: 'base-groupe' },
    h('tr', { class: 'base-groupe-titre' }, h('th', { colspan: cols.length + 1, scope: 'rowgroup' }, cellule(g.valeur, typeGroupe, '') ?? t('base.sans_valeur'), h('span', { class: 'n' }, g.lignes.length))),
    g.lignes.map((i) => ligne(donnees.lignes[i], cols)),
    rangeeAgregats(cols, g.agregats, 'base-sous-total', '')));
}

// Colonnes de la vue : celles du serveur, puis les propriétés ajoutées sans valeur encore écrite (aucune écriture de masse).
const toutes = () => [...donnees.colonnes, ...reglages.ajoutees.filter((a) => !donnees.colonnes.some((c) => c.nom === a.nom))
  .map((a) => ({ nom: a.nom, type: a.type, agregats: ['compte', 'distincts'], ajoutee: true }))];
const TYPES = ['texte', 'nombre', 'date', 'case', 'liste', 'lien'];
// Saisie en cours d'un formulaire d'ajout : survit à un redessin (rechargement d'après une écriture, événement).
let brouillons = {};
function formulaire(id, onsubmit, ...champs) {
  return h('form', { class: 'base-ajout', 'data-id': id, onsubmit: (e) => { e.preventDefault(); onsubmit(e.target.elements); } }, ...champs);
}
const champNom = (id, libelle) => h('input', { name: 'nom', 'data-f': `ajout:${id}`, value: brouillons[id] ?? '', placeholder: libelle, 'aria-label': libelle,
  oninput: (e) => { brouillons[id] = e.target.value; } });
async function creerLigne(nom) {
  try { await api('/bases/ligne', { methode: 'POST', corps: { dossier, nom, proprietes: toutes().filter((c) => !reglages.cachees.includes(c.nom) && c.nom !== 'titre').map((c) => c.nom) } }); }
  catch (e) { erreur(e.message); return; }
  delete brouillons['base-nouvelle-ligne'];
  charger();
}
function ajouterPropriete(nom, type) {
  if (!nom) return;
  if (/^[:#-]|: | #|\n/.test(nom) || nom === 'titre') { erreur(t('base.propriete_invalide', { nom })); return; }
  if (toutes().some((c) => c.nom === nom)) { erreur(t('base.propriete_existe', { nom })); return; }
  delete brouillons['base-propriete'];
  reglages.ajoutees = [...reglages.ajoutees, { nom, type }]; sauver(); dessiner();
}
function ajouts() {
  const taches = dossier.split('/').pop() === 'taches'; // INV-BASES-2 : une note posée là deviendrait une fiche de tâche
  return [
    taches ? null : formulaire('base-nouvelle-ligne', (f) => { const n = f.nom.value.trim(); if (n) creerLigne(n); },
      champNom('base-nouvelle-ligne', t('base.nouvelle_ligne_ph')),
      h('button', { class: 'btn-discret', type: 'submit' }, t('base.nouvelle_ligne'))),
    formulaire('base-propriete', (f) => ajouterPropriete(f.nom.value.trim(), f.type.value),
      champNom('base-propriete', t('base.propriete_ph')),
      h('select', { name: 'type', 'aria-label': t('base.propriete_type') }, TYPES.map((x) => h('option', { value: x }, t(`base.type.${x}`)))),
      h('button', { class: 'btn-discret', type: 'submit' }, t('base.propriete'))),
  ];
}

function outils() {
  const cols = donnees.colonnes;
  return h('div', { class: 'base-outils' },
    h('label', null, t('base.regrouper'), ' ', h('select', { 'data-id': 'base-groupe', onchange: (e) => changer(() => { reglages.groupe = e.target.value; }) },
      h('option', { value: '' }, t('base.aucun')), cols.map((c) => h('option', { value: c.nom, selected: c.nom === reglages.groupe }, c.nom)))),
    h('details', { class: 'base-colonnes' }, h('summary', null, t('base.colonnes')), toutes().map((c) => h('label', null,
      h('input', { type: 'checkbox', checked: !reglages.cachees.includes(c.nom), 'data-col': c.nom,
        onchange: (e) => { reglages.cachees = e.target.checked ? reglages.cachees.filter((x) => x !== c.nom) : [...reglages.cachees, c.nom]; sauver(); dessiner(); } }), ' ', c.nom))),
    h('button', { class: 'btn-discret', type: 'button', onclick: () => changer(() => { reglages.filtres = {}; }) }, t('base.effacer')),
    ajouts());
}

function dessiner() {
  // Un rechargement (événement, autre geste) n'emporte jamais une saisie en cours : elle redessine à sa fin.
  if (!coque?.isConnected || !donnees || coque.querySelector('.base-editeur')) return;
  const actif = document.activeElement?.dataset?.f, ouvert = coque.querySelector('.base-colonnes')?.open;
  const td = document.activeElement?.closest?.('td[data-col]'), cel = refocus || (td && coque.contains(td) ? `${td.parentNode.dataset.chemin}\n${td.dataset.col}` : '');
  refocus = '';
  const cols = toutes().filter((c) => !reglages.cachees.includes(c.nom));
  remplacer(coque, h('h2', { class: 'casc-titre' }, t('base.titre', { dossier: dossier || t('base.racine') })),
    h('p', { class: 'base-info' }, t('base.compte', { n: donnees.filtrees, total: donnees.total }), donnees.tronque ? ` ${t('base.tronque', { plafond: donnees.plafond })}` : ''),
    outils(),
    h('div', { class: 'base-defile' }, h('table', { class: 'base-table' },
      h('thead', null, h('tr', null, enTete('titre', t('base.col_titre')), cols.map((c) => enTete(c.nom, c.nom))),
        h('tr', { class: 'base-filtres' }, h('td'), cols.map((c) => h('td', null, controleFiltre(c))))),
      corps(cols), pied(cols))));
  if (ouvert) coque.querySelector('.base-colonnes').open = true;
  if (actif) { const el = coque.querySelector(`[data-f="${CSS.escape(actif)}"]`); el?.focus(); if (['search', 'text'].includes(el?.type)) el.setSelectionRange(el.value.length, el.value.length); }
  if (cel) { // la cellule éditée ou choisie garde le focus : Entrée la rouvre aussitôt
    const [chemin, col] = cel.split('\n');
    coque.querySelector(`tr[data-chemin="${CSS.escape(chemin)}"] td[data-col="${CSS.escape(col)}"]`)?.focus();
  }
}

async function charger() {
  const moi = ++version, pour = dossier;
  const q = new URLSearchParams({ dossier, filtres: JSON.stringify(filtresServeur()), tri: reglages.tri, groupe: reglages.groupe });
  try {
    const d = await api(`/bases/table?${q}`);
    if (moi === version && pour === dossier) { donnees = d; dessiner(); }
  } catch (e) {
    // Réglages mémorisés devenus caducs (colonne disparue) : on repart d'une vue vierge plutôt que de rester bloqué.
    if (moi === version && (reglages.groupe || filtresServeur().length)) { reglages = vierge(); sauver(); charger(); } else erreur(e.message);
  }
}

export function dessinerBase(zone, d) {
  if (!coque || coque.parentNode !== zone || d !== dossier) {
    dossier = d ?? ''; donnees = null; brouillons = {};
    reglages = { ...vierge(), ...lireJson(CLE + dossier, {}) };
    coque = h('div', { class: 'base', 'data-id': 'base' }, h('p', { class: 'vide' }, t('base.chargement')));
    remplacer(zone, coque);
  }
  noterRecent(dossier);
  charger();
}
