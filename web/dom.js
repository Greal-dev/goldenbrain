// Rôle : fabrique de nœuds DOM sûre (jamais d'innerHTML ici), libellés et temps relatif.
import { t, LOCALE } from './langues.js';
export function h(tag, attrs, ...enfants) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const e of enfants.flat(Infinity)) {
    if (e == null || e === false) continue;
    el.append(e.nodeType ? e : document.createTextNode(String(e)));
  }
  return el;
}
// append()/replaceChildren() natifs écrivent « null » pour un null : tout passe par ces deux fonctions.
const noeuds = (l) => l.flat(Infinity).filter((e) => e != null && e !== false);
export const remplacer = (el, ...enfants) => el.replaceChildren(...noeuds(enfants));
export const ajouter = (el, ...enfants) => el.append(...noeuds(enfants));
export const $ = (s, r = document) => r.querySelector(s);
export const dossierDe = (c) => (c.includes('/') ? c.slice(0, c.lastIndexOf('/')) : '');
export const nomDe = (c) => c.slice(c.lastIndexOf('/') + 1);

// INV-STATUT-1 : huit statuts (À faire … Annulé). La table d'alias (clé lue sur la fiche → statut) vient du serveur
// (`statuts.table`, une seule source) ; une clé inconnue reste affichée telle quelle. Deux vocabulaires à ne pas mêler :
// la clé HUIT (« bloque » = Bloqué) et la clé DISQUE de la fiche (« bloque » = En attente par défaut). `libelleStatut`
// et `pastilleCle` prennent une clé huit ; `libelleBrut`, `pastille` et `groupeStatut` une clé disque ; un nœud ou un
// détail porte sa clé huit calculée (`statut8`, `cleHuit`).
export const ORDRE_STATUTS = ['a-faire', 'en-cours', 'pause', 'en-attente', 'bloque', 'termine', 'valide', 'annule'];
const LIBELLES = {
  'a-faire': t('statut.a_faire'), 'en-cours': t('statut.en_cours'), pause: t('statut.pause'), 'en-attente': t('statut.retour'),
  bloque: t('statut.bloque'), termine: t('statut.fait'), valide: t('statut.cloture'), annule: t('statut.abandonne'),
};
let ALIAS = {};
export const reglerStatuts = (table) => { ALIAS = table?.alias || {}; };
export const groupeStatut = (s) => ALIAS[s] || s;
export const libelleStatut = (k) => LIBELLES[k] || k || '—';
export const libelleBrut = (s) => libelleStatut(groupeStatut(s));
export const cleHuit = (n) => n.statut8 || groupeStatut(n.statut);
// Audit L4 (A5) : « ? » (casquette inconnue) et « _meta » (dossier technique) ne s'affichent jamais tels quels.
export const nomLisible = (s) => (s === 'Assistant Telegram' ? t('interface.assistant_telegram') : s === '?' ? t('interface.sans_casquette') : s === '_meta' ? t('arbre.interne') : /^_./.test(s || '') ? s.slice(1) : s);
export const filLisible = (fil) => (fil || []).filter((s) => s !== '?').map(nomLisible);
// Audit L4 (A6) : une tâche terminée qui attend la validation porte le même mot partout.
// « À moi » = en attente + terminée à valider.
export const pourMoi = (n) => (n.main ? n.main.cle === 'humain' && n.main.categorie !== 'confier' : cleHuit(n) === 'en-attente' || !!n.a_valider); // INV-MAIN-4 : « À moi » = Action humaine nécessaire, hors « à confier »
export const pastilleCle = (k) => h('span', { class: `pastille st-${k || 'inconnu'}`, title: libelleStatut(k), role: 'img', 'aria-label': libelleStatut(k) });
export const pastille = (s) => pastilleCle(groupeStatut(s));
// INV-RECENT-2 : état lisible d'une tâche de la vue « Récent » (calculé par le serveur), pastille et libellé en langage courant.
const ETATS = { terminee: ['termine', 'statut.fait'], attend: ['bloque', 'recent.etat_attend'], en_cours: ['en-cours', 'statut.en_cours'], bloquee: ['en-attente', 'statut.retour'], a_faire: ['a-faire', 'statut.a_faire'] };
export const libelleEtat = (e) => t((ETATS[e] || ETATS.a_faire)[1]);
// Statut (pastille et libellé, clé huit) et état d'exécution : partagés par les épingles (travail.js) et le bandeau (urgences.js).
export const etatTexte = (n) => ({ en_cours: t('travail.au_travail'), en_file: t('encours.en_file'), en_pause: t('encours.en_pause') })[n.etat_execution] || t('travail.inactif');
export const statutEtat = (n) => [pastilleCle(cleHuit(n)), h('span', { class: 'tr-statut-libelle' }, libelleStatut(cleHuit(n))), h('span', { class: 'co-meta' }, etatTexte(n))];
export const pastilleEtat = (e) => h('span', { class: `pastille st-${(ETATS[e] || ETATS.a_faire)[0]}`, title: libelleEtat(e), role: 'img', 'aria-label': libelleEtat(e) });

export function depuis(iso) {
  const ms = Date.parse(iso);
  if (!ms) return '';
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
  if (s < 60) return t('duree.s', { n: s });
  if (s < 3600) return t('duree.min', { n: Math.floor(s / 60) });
  if (s < 86400) return t('duree.h', { n: Math.floor(s / 3600) });
  return t('duree.j', { n: Math.floor(s / 86400) });
}
// `updated` du vault : date seule (jj/mm) ou horodatage ISO (temps relatif).
export function majCourt(v) {
  if (!v) return '';
  const s = String(v);
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return `${s.slice(8)}/${s.slice(5, 7)}`;
  return depuis(s) || s;
}
export function heure(iso) {
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleString(LOCALE, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}
