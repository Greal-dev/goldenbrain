// Rôle : filtres, regroupement et tri de l'arbre des tâches (vue de base), dans un déroulant (INV-DEROULANT-1) + libellé court du statut.
// Frontières : calcul pur sur S.arbre (jamais d'écriture, pas d'API) ; l'état est gardé dans le navigateur
// (localStorage). Le classement de l'ordonnancement (INV-ORDO-2) porte sur des tours en file, pas sur
// l'arbre : ici, priorité puis échéance, comme son premier critère, sans le dupliquer.
import { libelleMain, infoMain } from './main.js';
import { t, tn, LOCALE } from './langues.js';
import { h, $, remplacer, pourMoi, cleHuit, ORDRE_STATUTS, libelleStatut } from './dom.js';
import { S, on, emit, erreur, cleNoeud, parcourir } from './store.js';
import { rangPriorite, libellePriorite, ecartJours } from './temps.js';
import { charger } from './paresseux.js';
import { badgeRoutine, libelleRoutine } from './routine-badge.js';
import { deroulant } from './deroulant.js';

const CLE = 'orch.filtres';
const VIDE = { statuts: [], priorite: '', echeance: '', portee: '', harnais: '', executant: '', nature: '', etiquette: '', ia: false, routines: false, attend: false, amoi: false, groupe: '', tri: 'arbre' };
let F = { ...VIDE, ...(() => { try { return JSON.parse(localStorage.getItem(CLE) || '{}'); } catch { return {}; } })() };
F.statuts = Array.isArray(F.statuts) ? F.statuts : [];
// Lien partageable : ?st=a-faire,bloque l'emporte sur la mémoire du poste (volet et vue principale partagent cet état).
const deLien = new URLSearchParams(location.search).get('st');
if (deLien !== null) F.statuts = deLien.split(',').filter(Boolean);
// INV-STATUT-1 : un filtre mémorisé ou un lien d'avant les huit statuts garde son sens (l'ancien nom devient le nouveau, sans doublon).
const ANCIENS = { fait: 'termine', cloture: 'valide', abandonne: 'annule', 'a-moi': 'en-attente', 'a-valider': 'termine', 'confier-agent': 'a-faire' };
F.statuts = [...new Set(F.statuts.map((k) => ANCIENS[k] || k))];
S.filtreAMoi = !!F.amoi;
export const filterState = () => F; // lu à chaque dessin : une remise à zéro remplace l'objet
function sauver() {
  F.amoi = S.filtreAMoi;
  localStorage.setItem(CLE, JSON.stringify(F));
  const u = new URL(location.href);
  if (F.statuts.length) u.searchParams.set('st', F.statuts.join(',')); else u.searchParams.delete('st');
  if (u.href !== location.href) history.replaceState(history.state, '', u);
}

// Statut lisible d'une tâche : clé, libellé court (pastille de la ligne), libellé du filtre.
export const STATUTS_COURTS = ORDRE_STATUTS.map((k) => [k, libelleStatut(k)]);
// INV-STATUT-1 : « à moi » et « à valider » (anciens filtres mémorisés ou liens) se lisent En attente et Terminé.
export const cleStatut = (n) => cleHuit(n);
export const libelleCourt = (n) => n.routine ? libelleRoutine(n) : STATUTS_COURTS.find(([k]) => k === cleStatut(n))?.[1] || n.statut || '—';
// Pastille de l'arbre : l'état réel de la tâche en clair ; « à qui la main » (INV-MAIN-1) ne reste qu'en infobulle, l'exécutant (IA / Moi) se lit dans la fiche (INV-EXECUTANT-1).
export const badgeStatut = (n) => n.routine ? badgeRoutine(n) : h('span', { class: `badge-st bs-${cleStatut(n)}`, 'data-statut': cleStatut(n), ...(n.main ? { title: `${libelleMain(n.main)} — ${infoMain(n.main)}` } : {}) }, libelleCourt(n));

const semaine = (n) => { if (!n.echeance) return false; const e = ecartJours(n.echeance); return e >= 0 && e <= 7; };
const filtresActifs = () => F.statuts.length + ['priorite', 'echeance', 'portee', 'harnais', 'executant', 'nature', 'etiquette'].filter((k) => F[k]).length + (F.ia ? 1 : 0) + (F.routines ? 1 : 0) + (F.attend ? 1 : 0) + (S.filtreAMoi ? 1 : 0);
// État de statut partagé par le volet, la vue principale et Aujourd'hui.
export const statutsActifs = () => F.statuts;
export const passeStatut = (n) => !F.statuts.length || F.statuts.includes(cleStatut(n));
export const basculerStatut = (k) => changer({ statuts: F.statuts.includes(k) ? F.statuts.filter((x) => x !== k) : [...F.statuts, k] });
export const effacerStatuts = () => changer({ statuts: [] });
export function comptesStatut(ns) {
  const c = {};
  for (const n of parcourir(ns)) if (n.type === 'tache') { const k = cleStatut(n); c[k] = (c[k] || 0) + 1; }
  return c;
}
export const actif = () => filtresActifs() > 0 || !!F.groupe || F.tri !== 'arbre';

function passe(n, chem) {
  if (S.filtreAMoi && !pourMoi(n)) return false;
  if (F.statuts.length && !F.statuts.includes(cleStatut(n))) return false;
  if (F.priorite && (n.priorite || 'aucune') !== F.priorite) return false;
  if (F.echeance === 'retard' && !n.retard) return false;
  if (F.echeance === 'semaine' && !semaine(n)) return false;
  if (F.portee && !chem.includes(F.portee)) return false;
  if (F.harnais && n.harnais !== F.harnais) return false;
  if (F.executant && (n.executant || 'ia') !== F.executant) return false; // INV-EXECUTANT-1
  if (F.nature && n.genre !== F.nature) return false; // INV-NATURE-1
  if (F.etiquette && !(n.etiquettes || []).includes(F.etiquette)) return false; // INV-ETIQUETTE-1
  if (F.ia && !(S.etat.occupees || {})[n.id]) return false;
  if (F.routines && !n.routine) return false; // INV-ROUTINE-5
  if (F.attend && !n.attend?.length) return false; // INV-ATTENTE-1
  return true;
}
// Tâche de rang : priorité (haute d'abord), puis échéance (sans échéance en dernier).
const cmp = (a, b) => rangPriorite(a.priorite) - rangPriorite(b.priorite) || (a.echeance || '9999').localeCompare(b.echeance || '9999');
const trier = (ns) => (F.tri === 'priorite' ? [...ns.filter((x) => x.type !== 'tache'), ...ns.filter((x) => x.type === 'tache').sort(cmp)] : ns);

function elaguer(ns, chem) {
  const r = [];
  for (const n of ns) {
    const c = [...chem, cleNoeud(n)];
    const enf = elaguer(n.enfants || [], c);
    if (n.type === 'tache' ? passe(n, chem) || enf.length : enf.length) r.push({ ...n, enfants: trier(enf) });
  }
  return trier(r);
}
const nomProjet = (chem, arbre) => {
  const k = [...chem].reverse().find((c) => c.startsWith('conteneur:')) || chem[0];
  for (const x of parcourir(arbre)) if (cleNoeud(x) === k) return x.titre;
  return t('filtres.sans_projet');
};
const GROUPEURS = {
  statut: (n) => [STATUTS_COURTS.findIndex(([c]) => c === cleStatut(n)), libelleCourt(n)],
  priorite: (n) => [rangPriorite(n.priorite), n.priorite ? libellePriorite(n.priorite) : t('filtres.sans_priorite')],
  echeance: (n) => (n.retard ? [0, t('filtres.en_retard')] : !n.echeance ? [4, t('filtres.sans_echeance')] : ecartJours(n.echeance) === 0 ? [1, t('filtres.aujourdhui')] : semaine(n) ? [2, t('filtres.cette_semaine')] : [3, t('filtres.plus_tard')]),
};
function grouper(arbre) {
  const taches = [];
  (function aller(ns, chem) {
    for (const n of ns) {
      const c = [...chem, cleNoeud(n)];
      if (n.type === 'tache') taches.push({ n: { ...n, enfants: [] }, chem });
      aller(n.enfants || [], c);
    }
  })(arbre, []);
  const groupes = new Map();
  const poser = (ordre, titre, n, mot = null) => {
    if (!groupes.has(titre)) groupes.set(titre, { ordre, noeud: { id: `${F.groupe}:${titre}`, type: 'groupe', titre, mot, enfants: [], ouvertes: 0 } });
    groupes.get(titre).noeud.enfants.push(n);
  };
  for (const { n, chem } of taches) {
    // INV-ETIQUETTE-4 : chaque étiquette a son groupe (une tâche paraît sous chacune) ; `mot` : un clic ouvre sa vue.
    if (F.groupe === 'etiquette') {
      if (n.etiquettes?.length) for (const m of n.etiquettes) poser(0, `#${m}`, n, m);
      else poser(1, t('filtres.sans_etiquette'), n);
    } else poser(...(F.groupe === 'projet' ? [0, nomProjet(chem, S.arbre)] : GROUPEURS[F.groupe](n)), n);
  }
  return [...groupes.values()].sort((a, b) => a.ordre - b.ordre || a.noeud.titre.localeCompare(b.noeud.titre, LOCALE))
    .map(({ noeud }) => ({ ...noeud, enfants: noeud.enfants.sort(F.tri === 'priorite' ? cmp : () => 0), ouvertes: noeud.enfants.length }));
}

export const compter = (ns) => { let k = 0; for (const x of parcourir(ns)) if (x.type === 'tache') k += 1; return k; };
// Arbre tel que le volet le montre : filtré, puis groupé ou trié.
export function appliquer(arbre) {
  const a = actif() ? elaguer(arbre, []) : arbre;
  return F.groupe ? grouper(a) : a;
}

export function razFiltres() { F = { ...VIDE }; S.filtreAMoi = false; sauver(); emit('filtre'); }
export const changer = (patch) => { Object.assign(F, patch); sauver(); emit('filtre'); };

let dernier = 0, der = null;
// INV-DEROULANT-1 : « Filtres et regroupement (n) » est une pastille ; le panneau flotte au-dessus de l'arbre, sans le pousser.
// INV-REACTIVITE-1 : son contenu (filter-panel.js) arrive juste après l'arbre.
function monter(zone) {
  const bouton = h('button', { type: 'button', class: 'f-pastille', id: 'btn-filtres' });
  const panneau = h('div', { class: 'panneau f-panneau', id: 'panneau-filtres', hidden: true });
  remplacer(zone, bouton, panneau);
  der = deroulant({ bouton, panneau, titre: t('filtres.titre'), remplir: (corps) => charger('filter-panel').then((m) => m.fillFilters(corps)).catch((e) => erreur(e.message)) });
}
export function dessinerBarre() {
  const zone = $('#filtres');
  if (!zone) return;
  sauver(); // « À moi » peut aussi être basculé depuis le bandeau
  if (!der || !zone.contains(der.bouton)) monter(zone);
  const n = filtresActifs();
  // Jamais invisible : la pastille dit le nombre de filtres actifs et combien de tâches restent affichées.
  remplacer(der.bouton, h('span', null, t('filtres.titre')), n ? h('span', { class: 'compte', title: tn('filtres.actifs', n) }, n) : null,
    h('span', { class: 'f-compte', id: 'f-compte', role: 'status', 'aria-live': 'polite' }));
  der.bouton.classList.toggle('actif', actif());
  der.redessiner();
  compteur(dernier);
}
export function compteur(k) {
  dernier = k;
  const e = $('#f-compte');
  if (!e) return;
  const total = compter(S.arbre);
  e.textContent = actif() && k !== total ? t('filtres.n_sur_n', { n: k, total }) : tn('filtres.n_taches', k);
}
export function initFiltres() {
  on('filtre', dessinerBarre);
  on('arbre', () => { if (!$('#filtres').contains(document.activeElement)) dessinerBarre(); });
  dessinerBarre();
}
