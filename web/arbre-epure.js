// Vue Arbre épurée (palier 3 « Arbre ») : une racine Manager, puis casquettes, projets et tâches en cascade
// repliable. INV-ARBRE-EPURE-1 : un seul rendu ; l'habillage Terminal ou Design ne change que la classe du
// conteneur, la structure DOM reste identique. Replis et habillage restent dans le navigateur (localStorage).
import { t } from './langues.js';
import { h, $ } from './dom.js';
import { api } from './api.js';
import { S, on, ouvrir, ouvrirVue, cleNoeud, erreur } from './store.js';
import { badgeStatut } from './filtres.js';
import { charger } from './paresseux.js';
import { palier } from './interface.js';

const CLE_REPLIS = 'orch.arbre_epure.ouverts';
const CLE_HABILLAGE = 'orch.arbre_epure.habillage';
const RACINE = 'manager';
const TYPES = new Set(['casquette', 'operation', 'conteneur', 'tache']); // les autres nœuds sont traversés sans ligne

let ouverts = lireReplis();
let synthesesOuvertes = new Set();
let synthesePrincipale = null; // dernier message du Manager, relu à l'ouverture de sa synthèse
let focus = RACINE;
let index = new Map();
let cont = null;

function lireReplis() {
  try { return JSON.parse(localStorage.getItem(CLE_REPLIS) || '{}'); } catch { return {}; }
}
const habillage = () => (localStorage.getItem(CLE_HABILLAGE) === 'design' ? 'design' : 'terminal');
const estOuvert = (k) => (k in ouverts ? ouverts[k] : k === RACINE);
const visibles = (noeuds) => noeuds.flatMap((n) => (TYPES.has(n.type) ? [n] : visibles(n.enfants || [])));
const synthese = (n) => (n.type === 'tache' ? n.situation || '' : null);

// Un bloc = une ligne + son groupe d'enfants (rendus seulement si la ligne est dépliée).
function bloc({ k, type, titre, n, enfants, guide, niveau, synth }) {
  const ouv = enfants.length > 0 && estOuvert(k);
  const sy = synthesesOuvertes.has(k);
  const tete = h('div', { class: 'ae-tete' },
    h('span', { class: 'ae-guide', 'aria-hidden': 'true' }, guide || ''),
    h('button', { class: 'ae-chev', type: 'button', tabindex: '-1', 'aria-hidden': 'true', 'data-action': 'replier' }, enfants.length ? (ouv ? '▾' : '▸') : ''),
    h('button', { class: 'ae-fleche', type: 'button', tabindex: '-1', 'data-action': 'synthese', 'aria-label': t('arbre.epure.synthese'), 'aria-expanded': String(sy), hidden: synth === null ? '' : null }, '‹'),
    n?.type === 'tache' ? badgeStatut(n) : null,
    h('button', { class: 'ae-titre', type: 'button', tabindex: '-1', 'data-action': 'ouvrir', title: titre }, titre));
  const corps = h('div', { class: 'ae-synthese', hidden: sy && synth !== null ? null : '' }, synth || t('arbre.epure.synthese_vide'));
  const ligne = h('div', { class: `ae-ligne t-${type}${n?.type === 'tache' && n.id === S.selection ? ' sel' : ''}`, role: 'treeitem', 'data-cle': k,
    'aria-level': niveau, 'aria-expanded': enfants.length ? String(ouv) : null, 'aria-selected': n?.type === 'tache' && n.id === S.selection ? 'true' : 'false',
    tabindex: k === focus ? '0' : '-1' }, tete, corps);
  const groupe = ouv ? h('div', { class: 'ae-groupe', role: 'group' }, ...enfants.map((e) => e)) : null;
  return h('div', { class: 'ae-noeud', role: 'none' }, ligne, groupe);
}

// Rend une liste de nœuds ; `prefixe` porte les caractères d'arborescence (habillage Terminal : └─ ├─ │).
// Les nœuds repliés ne sont ni rendus ni comptés : le rendu suit l'état d'ouverture.
function rendre(noeuds, prefixe, niveau) {
  return noeuds.map((n, i) => {
    const dernier = i === noeuds.length - 1;
    const k = cleNoeud(n);
    index.set(k, n);
    const enfants = visibles(n.enfants || []);
    const kids = estOuvert(k) && enfants.length ? rendre(enfants, prefixe + (dernier ? '   ' : '│  '), niveau + 1) : [];
    return bloc({ k, type: n.type, titre: n.titre, n, enfants: kids.length ? kids : enfants, guide: prefixe + (dernier ? '└─ ' : '├─ '), niveau, synth: synthese(n) });
  });
}

function construire() {
  index = new Map();
  index.set(RACINE, { type: 'racine', titre: t('arbre.epure.manager') });
  const enfants = rendre(visibles(S.arbre || []), '', 2);
  return bloc({ k: RACINE, type: 'racine', titre: t('arbre.epure.manager'), n: null, enfants, guide: null, niveau: 1, synth: synthesePrincipale ?? '' });
}

function barre() {
  const bouton = (v, libelle) => h('button', { type: 'button', class: 'ae-bascule', 'data-action': 'habillage', 'data-habillage': v, 'aria-pressed': String(habillage() === v) }, libelle);
  return h('div', { class: 'ae-barre' },
    h('span', { class: 'ae-titre-vue' }, t('arbre.epure.titre')),
    h('div', { class: 'ae-habillage', role: 'group', 'aria-label': t('arbre.epure.habillage') }, bouton('terminal', t('arbre.epure.terminal')), bouton('design', t('arbre.epure.design'))));
}

export function dessiner() {
  if (!cont || palier() !== 'tree') return;
  const avait = cont.contains(document.activeElement);
  cont.className = `ae-racine ae-${habillage()}`;
  const arbre = h('div', { class: 'ae-arbre', role: 'tree', 'aria-label': t('arbre.epure.titre') }, construire());
  cont.replaceChildren(barre(), arbre);
  if (avait) cont.querySelector(`[data-cle="${CSS.escape(focus)}"]`)?.focus();
}

function ouvrirCible(k) {
  if (k === RACINE) return charger('manager', (m) => m.initManager()).then((m) => m.ouvrirManager(true), (e) => erreur(e.message));
  const n = index.get(k);
  if (n?.type === 'tache') return ouvrir(n.id);
  ouvrirVue('cascade', k);
  return null;
}

function basculerRepli(k) {
  ouverts[k] = !estOuvert(k);
  localStorage.setItem(CLE_REPLIS, JSON.stringify(ouverts));
  dessiner();
}

function basculerSynthese(k) {
  if (synthesesOuvertes.has(k)) synthesesOuvertes.delete(k); else synthesesOuvertes.add(k);
  if (k === RACINE && synthesePrincipale === null) {
    api('/manager').then((r) => {
      synthesePrincipale = (r.messages || []).filter((x) => x.de === 'manager').at(-1)?.texte || '';
      dessiner();
    }, (e) => erreur(e.message));
  }
  dessiner();
}

function poserFocus(el) {
  cont.querySelectorAll('[role="treeitem"][tabindex="0"]').forEach((x) => { x.tabIndex = -1; });
  el.tabIndex = 0;
  el.focus();
  focus = el.dataset.cle;
}

const niveauDe = (el) => Number(el.getAttribute('aria-level'));

function clavier(e) {
  const ligne = e.target.closest('[role="treeitem"]');
  if (!ligne) return;
  const lignes = [...cont.querySelectorAll('[role="treeitem"]')];
  const i = lignes.indexOf(ligne);
  const k = ligne.dataset.cle;
  const ouvre = ligne.getAttribute('aria-expanded') === 'true';
  const ferme = ligne.getAttribute('aria-expanded') === 'false';
  const aller = (el) => { if (el) { e.preventDefault(); poserFocus(el); } };
  switch (e.key) {
    case 'ArrowDown': return aller(lignes[i + 1]);
    case 'ArrowUp': return aller(lignes[i - 1]);
    case 'ArrowRight':
      if (ferme) { e.preventDefault(); return basculerRepli(k); }
      if (ouvre && lignes[i + 1] && niveauDe(lignes[i + 1]) > niveauDe(ligne)) return aller(lignes[i + 1]);
      return null;
    case 'ArrowLeft':
      if (ouvre) { e.preventDefault(); return basculerRepli(k); }
      for (let j = i - 1; j >= 0; j -= 1) if (niveauDe(lignes[j]) < niveauDe(ligne)) return aller(lignes[j]);
      return null;
    case 'Enter': e.preventDefault(); return ouvrirCible(k);
    case ' ': e.preventDefault(); return basculerSynthese(k);
    default: return null;
  }
}

function surClic(e) {
  const b = e.target.closest('button[data-action]');
  if (!b) return;
  if (b.dataset.action === 'habillage') {
    localStorage.setItem(CLE_HABILLAGE, b.dataset.habillage);
    return dessiner();
  }
  const ligne = b.closest('[role="treeitem"]');
  const k = ligne?.dataset.cle;
  if (!k) return;
  focus = k;
  if (b.dataset.action === 'replier') basculerRepli(k);
  else if (b.dataset.action === 'synthese') basculerSynthese(k);
  else ouvrirCible(k);
}

// Monte la vue dans la colonne gauche ; visible seulement au palier « Arbre » (manager.css, body.palier-tree).
export function initArbreEpure() {
  cont = h('div', { id: 'arbre-epure', class: 'ae-racine' });
  $('#volet-gauche-corps').append(cont);
  cont.addEventListener('click', surClic);
  cont.addEventListener('keydown', clavier);
  on('arbre', dessiner);
  on('selection', dessiner);
  on('interface', dessiner);
}
