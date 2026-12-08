// Rôle : volet gauche — onglets Tâches / Mails / Skills, arbre repliable, filtres, clavier, glisser-déposer.
// Pied de liste : « ＋ Nouveau projet » (casquette, projet) et « ＋ Nouvelle tâche » (projet, tâche-groupe), INV-ARBRE-3.
// Frontières : lit S.arbre ; les déplacements et créations passent par l'API, appelée au clic
// seulement (aucune requête au premier affichage) ; la tâche passe par le dialogue « Nouvelle tâche » (bandeau.js, évènement `nouvelle`).
// Notes et dossiers du vault : mêmes lignes, composées par arbre-notes.js ; les boutons Tâches / Notes choisissent ce qu'on voit.
// Invariants portés : INV-ARBRE-2, INV-ARBRE-3.
import { t, tn } from './langues.js';
import { h, $, remplacer, ajouter, nomLisible } from './dom.js';
import { S, on, emit, ouvrir, ouvrirVue, ouvrirNote, ouvrirGraphe, fixerToutes, fixerVoir, fixerOnglet, chemin, cleNoeud, erreur, parcourir } from './store.js';
import { brancher, actionsLigne } from './glisser.js';
import { repereIA, compteIA, surOccupees } from './verrou.js';
import { rendreChangeable } from './statut.js';
import { pastilleMoi } from './executant.js';
import { pastilleNature, compteLignes } from './lignes.js';
import { pastilleRetard } from './integration.js';
import { fixerTerme } from './recherche.js';
import { appliquer, razFiltres, actif as filtreActif, badgeStatut, libelleCourt, compteur, initFiltres } from './filtres.js';
import { api, post } from './api.js';
import { formulaire } from './dialogue.js';
import { ouvert as fonction } from './interface.js';
import { nouvelleNote } from './note-gestes.js';
import { charger as chargerEcran } from './paresseux.js';
import { composer, sansTaches, ligneNote, demander, chemineVers, noterCourant, dossierCourant, notesActives, actualiser, initNotesArbre } from './arbre-notes.js';

// Les deux premières étiquettes en puces, le reste en « +n » : arbre et listes.
function puces(mots, max = 2) {
  if (!mots?.length) return null;
  const reste = mots.slice(max);
  return h('span', { class: 'etiq-puces' }, mots.slice(0, max).map((m) => h('span', { class: 'etiq', 'data-etiquette': m, title: t('vue_etiquette.puce_titre', { mot: m }) }, `#${m}`)),
    reste.length ? h('span', { class: 'etiq plus', title: reste.map((m) => `#${m}`).join(' ') }, `+${reste.length}`) : null);
}

const CLE = 'orch.arbre.ouverts';
let ouverts = (() => { try { return JSON.parse(localStorage.getItem(CLE) || '{}'); } catch { return {}; } })();
// Ancien onglet « Notes » : ses dossiers dépliés (chemin → vrai) deviennent des clés `dossier:<chemin>` de l'arbre unique.
try {
  const anciens = JSON.parse(localStorage.getItem('orch.notes.ouverts') || 'null');
  if (anciens) { for (const [c, v] of Object.entries(anciens)) if (v) ouverts[`dossier:${c}`] = true; localStorage.setItem(CLE, JSON.stringify(ouverts)); }
  localStorage.removeItem('orch.notes.ouverts');
} catch { /* ancien réglage illisible : on l'oublie */ }
let visibles = [];
const peres = new Map(); // clé d'un nœud → clé de la liste qui le porte (null : casquette)
let liste = null; // INV-ARBRE-3 : liste survolée ou focalisée, dont le pied se montre
const gardes = new Set(); // INV-ARBRE-3 : listes dont le pied a paru durant ce survol ; leur place reste réservée (invisible) jusqu'à la sortie de l'arbre
let basculeAt = -1e9; // instant de la dernière bascule au mousedown : le click qui suit ne rebascule pas
let cleFocus = null;
let cont;

const cle = cleNoeud;
const norm = (s) => (s || '').normalize('NFD').replace(/\p{M}/g, '').toLowerCase();
const filtreTaches = () => S.voir.taches && filtreActif(); // les filtres ne portent que sur les tâches
const forcer = () => filtreTaches() || !!S.recherche.trim();
// Sous un filtre de tâches, tout est déplié d'office : composer les notes lancerait une requête par dossier ; elles reviennent filtre levé.
// Tant que /arbre n'est pas arrivé, rien n'est greffé : la seule « racine du vault » apparaîtrait seule, puis les tâches la rejoindraient.
const avecNotes = () => S.arbreCharge && notesActives() && !filtreTaches();
// INV-ARBRE-3 : sous un filtre ou une recherche tout est déplié d'office, mais le chevron replie quand même ; ces replis
// vivent en mémoire seulement (incident 30/11 : un filtre mémorisé rendait les chevrons inertes sans le moindre signe).
const replisFiltre = new Set();
const estOuvert = (n) => (forcer() ? !replisFiltre.has(cle(n)) : (cle(n) in ouverts ? ouverts[cle(n)] : n.type === 'casquette' || n.type === 'operation' || n.type === 'groupe'));

function filtrer(ns, match, complet) {
  const r = [];
  for (const n of ns) {
    if (complet && match(n)) { r.push(n); continue; }
    const enf = filtrer(n.enfants || [], match, complet);
    if (enf.length || (match(n) && n.type === 'tache')) r.push({ ...n, enfants: enf });
  }
  return r;
}
function arbreFiltre() {
  const q = norm(S.recherche.trim());
  let a = S.voir.taches ? appliquer(S.arbre) : sansTaches(S.arbre);
  if (avecNotes()) a = composer(a, !!q);
  if (q) a = filtrer(a, (n) => norm(`${n.titre} ${(n.etiquettes || []).map((m) => `#${m}`).join(' ')}`).includes(q), true);
  return a;
}
// INV-ARBRE-3 : le pied d'une liste est une ligne à part (`pied`), hors des nœuds (navigation, compteurs, glisser).
function aplatir(ns, niveau, out, pere = null) {
  for (const n of ns) {
    out.push({ n, niveau });
    peres.set(cle(n), pere);
    if ((n.enfants || []).length && estOuvert(n)) {
      aplatir(n.enfants, niveau + 1, out, cle(n));
      out.push({ n, niveau: niveau + 1, pied: true }); // même sous un filtre (incident 30/11) ; un nœud de regroupement n'a pas de GESTES, donc pas de pied
    }
  }
  return out;
}
function montrerPied(el) {
  const p = el?.closest?.('.pied');
  const r = el?.closest?.('.ligne');
  const k = p ? p.dataset.pour : r ? (peres.get(r.dataset.cle) ?? r.dataset.cle) : null;
  if (k === liste) return;
  liste = k;
  cont.querySelector('.pied.vu')?.classList.remove('vu');
  // INV-ARBRE-3 : un pied qui se retire garde sa place (jamais de ligne qui saute sous le pointeur) ; un pied qui paraît
  // s'ouvre sous les lignes de sa liste, donc sous le pointeur.
  if (k) { gardes.add(k); cont.querySelector(`.pied[data-pour="${CSS.escape(k)}"]`)?.classList.add('vu', 'garde'); }
}
function libererPieds() {
  gardes.clear();
  cont.querySelectorAll('.pied.garde').forEach((p) => p.classList.remove('garde'));
}
const compterTaches = (ns) => ns.reduce((k, n) => k + (n.type === 'tache' ? 1 : 0) + compterTaches(n.enfants || []), 0);
const sauver = () => localStorage.setItem(CLE, JSON.stringify(ouverts));

function indicateur(n) {
  if (n.etat_execution === 'en_cours') return h('span', { class: 'tourne', title: t('arbre.seance_titre') });
  if (n.etat_execution === 'en_file') return h('span', { class: 'file', title: t('arbre.file_titre') });
  if (n.etat_execution === 'interrompu') return h('span', { class: 'interrompu', title: t(n.reprise_auto ? 'arbre.reprise_auto_titre' : 'arbre.interrompu_titre') }, '!');
  if (n.etat_execution === 'en_pause') return h('span', { class: 'echec', title: S.etat.pauses?.[n.id] || t('arbre.pause_titre') }, '⏸');
  if (n.echec) return h('span', { class: 'echec', title: t('arbre.echec_titre', { motif: n.echec }) }, '!');
  return null;
}

// INV-ATTENTE-1 : « ⏳ n » = n prérequis non terminés ; un prérequis introuvable est un lien cassé, pas une attente.
function badgeAttend(n) {
  if (n.attend?.length) return h('span', { class: 'badge-attend', 'data-attend': String(n.attend.length), title: t('arbre.attend_titre', { titres: n.attend.map((p) => p.titre).join(', ') }) }, `⏳ ${n.attend.length}`);
  return n.liens_casses ? h('span', { class: 'badge-attend casse', 'data-casse': String(n.liens_casses), title: t('arbre.attend_casse_titre') }, '⚠') : null;
}

function ligne({ n, niveau }) {
  const enfants = (n.enfants || []).length > 0;
  const ouvert = enfants && estOuvert(n);
  const k = cle(n);
  if (n.type === 'note' || n.type === 'dossier' || n.type === 'attente') return ligneNote(n, { niveau, ouvert, enfants, focus: k === cleFocus });
  const sel = n.type === 'tache' ? n.id === S.selection : (!S.selection && S.vue === 'cascade' && S.portee === k);
  const nl = n.type === 'tache' ? n.liens || 0 : 0;
  const lib = tn('arbre.liens', nl);
  const etiquette = n.type === 'tache' ? (nl ? t('arbre.etiquette_tache_liens', { titre: n.titre, statut: libelleCourt(n), liens: lib }) : t('arbre.etiquette_tache', { titre: n.titre, statut: libelleCourt(n) }))
    : n.type === 'conteneur' ? t(n.logique ? 'arbre.etiquette_projet_logique' : 'arbre.etiquette_projet', { titre: n.titre }) : n.titre;
  return h('div', {
    class: `ligne t-${n.type}${sel ? ' sel' : ''}${k === S.marque ? ' marque' : ''}`, role: 'treeitem', 'data-cle': k, 'data-niveau': niveau,
    'aria-level': niveau + 1, 'aria-selected': sel ? 'true' : 'false', 'aria-expanded': enfants ? String(ouvert) : null,
    'aria-label': etiquette, tabindex: k === cleFocus ? '0' : '-1', style: `padding-left:${6 + niveau * 14}px`,
    draggable: n.deplacable ? 'true' : null,
  },
  h('span', { class: `chev${enfants ? (ouvert ? ' ouvert' : '') : ' vide'}`, 'aria-hidden': 'true' }),
  n.type === 'tache' ? (n.routine ? badgeStatut(n) : rendreChangeable(badgeStatut(n), n)) : null, // la pastille d'une routine montre son échéance, pas un statut
  n.type === 'conteneur' ? h('span', { class: 'ico-projet', 'aria-hidden': 'true', title: t('arbre.projet') }) : null,
  h('span', { class: 'titre', title: nomLisible(n.titre) }, nomLisible(n.titre)),
  n.type === 'tache' ? pastilleRetard(n) : null,
  n.type === 'tache' ? puces(n.etiquettes) : null, // INV-ETIQUETTE-1 : les deux premières, le reste en « +n »
  nl ? h('span', { class: 'repere-liens', title: lib, 'aria-hidden': 'true' }, '⇄') : null,
  n.type === 'tache' ? badgeAttend(n) : null, // INV-ATTENTE-1
  // INV-ARBRE-2 : placé par sa clé parent:, pas par son dossier (écart à aligner, ou dossier non déplaçable).
  n.logique ? h('span', { class: 'repere-liens', title: t('arbre.logique_titre') }, '⛓') : null,
  indicateur(n),
  n.type === 'tache' ? repereIA(n.id) : null,
  n.type === 'tache' ? pastilleMoi(n) : null, // INV-EXECUTANT-1
  n.type === 'tache' ? pastilleNature(n) : null, // INV-NATURE-1
  n.type === 'tache' ? compteLignes(n) : null, // INV-LIGNES-1
  compteIA(n),
  S.voir.taches && (enfants || n.type !== 'tache') && n.ouvertes > 0 ? h('span', { class: 'compte', title: t('arbre.ouvertes_titre', { n: n.ouvertes }) }, n.ouvertes) : null,
  n.type === 'groupe' ? null : actionsLigne(n));
}

const GESTES = { casquette: ['projet'], conteneur: ['projet', 'tache'], tache: ['tache'] };

function pied(n, niveau, vu) {
  const gestes = GESTES[n.type];
  if (!gestes) return null;
  return h('div', { class: `pied${vu ? ' vu' : ''}${gardes.has(cleNoeud(n)) ? ' garde' : ''}`, 'data-pour': cleNoeud(n), style: `padding-left:${26 + niveau * 14}px` },
    gestes.map((g) => h('button', { type: 'button', class: 'btn-pied', 'data-ajout': g,
      onclick: () => ajouterEnfant(n, g) }, t(`arbre.ajout_${g}`))));
}

// Chemin unique de création en enfant : pied de l'arbre et en-tête de la vue (`verrou` : le conteneur n'est plus modifiable).
export function ajouterEnfant(n, g, verrou = false) { return g === 'projet' ? nouveauProjet(n) : nouvelleTache(n, verrou); }
export const gestesEnfant = (n) => GESTES[n?.type] || [];

function nouvelleTache(n, verrou = false) {
  emit('nouvelle', n.type === 'tache' ? { parent: { id: n.id, titre: nomLisible(n.titre) } } : { conteneur: n.id, ...(verrou && { verrou }) });
}

// Où naît un projet de casquette : là où vivent déjà ses voisins. Rend le corps `{dans, prefixe?}` de POST /conteneurs.
// ponytail: dossier le plus fréquent ; sans aucun projet nulle part, le dossier propre de la casquette s'il est un conteneur.
async function lieuCasquette(n) {
  const code = n.id.replace(/^casquette:/, '');
  const conts = await api('/conteneurs');
  const ids = new Set(conts.map((c) => c.id));
  const siens = conts.filter((c) => c.casquette === code);
  const plus = (m) => [...m].sort((x, y) => y[1] - x[1])[0]?.[0];
  const sous = new Map(), racine = new Map();
  for (const c of siens) {
    const s = c.id.split('/');
    const d = s.slice(0, 2).join('/');
    if (s.length > 2 && !ids.has(d)) sous.set(d, (sous.get(d) || 0) + 1); // « Casquettes/<dossier non-conteneur>/<projet> »
    else if (s.length === 2 && !c.id.startsWith('Casquettes/') && s[1].startsWith(`${code}-`) && !ids.has(s[0])) racine.set(s[0], (racine.get(s[0]) || 0) + 1); // « Projets/C5-<projet> »
  }
  if (plus(sous)) return { dans: plus(sous) };
  if (plus(racine)) return { dans: plus(racine), prefixe: code };
  const propre = siens.find((c) => c.id.split('/').length === 2 && c.id.startsWith('Casquettes/'))?.id;
  if (!propre) throw new Error(t('arbre.casquette_sans_dossier'));
  return { dans: propre };
}

async function nouveauProjet(n) {
  const v = await formulaire({ titre: t('arbre.projet_titre', { lieu: nomLisible(n.titre) }), valider: t('bandeau.creer'),
    champs: [{ nom: 'nom', label: t('bandeau.groupe_nom'), requis: true }] });
  const nom = v?.nom.trim();
  if (!nom) return;
  try {
    const { id } = await post('/conteneurs', { nom, ...(n.type === 'casquette' ? await lieuCasquette(n) : { dans: n.id }) });
    await montrer(`conteneur:${id}`);
  } catch (e) {
    if (e.statut !== 409 || !e.corps?.existant) erreur(e.message);
    else if (await formulaire({ titre: nom, texte: e.message, valider: t('arbre.ouvrir_existant') })) await montrer(`conteneur:${e.corps.existant}`);
  }
}

// INV-ARBRE-4 : le projet neuf (ou l'existant d'un refus) se déplie, se sélectionne et se fait défiler dans l'arbre relu.
async function montrer(k) {
  S.arbre = (await api(`/arbre?toutes=${S.toutes ? 1 : 0}`)).noeuds;
  ouvrirVue('cascade', k);
}

export function dessiner() {
  const top = cont.scrollTop;
  const actif = cont.contains(document.activeElement) ? document.activeElement.dataset.cle : null;
  const vu = arbreFiltre();
  compteur(compterTaches(vu));
  peres.clear();
  const rangs = aplatir(vu, 0, []);
  visibles = rangs.filter((r) => !r.pied && r.n.type !== 'attente');
  for (const r of rangs) if (r.n.type === 'attente') demander(r.n.pour); // dossier ouvert pas encore lu : lecture, puis redessin
  if (!visibles.some((v) => cle(v.n) === cleFocus)) {
    cleFocus = (visibles.find((v) => v.n.type === 'tache' && v.n.id === S.selection) || visibles[0])?.n;
    cleFocus = cleFocus ? cle(cleFocus) : null;
  }
  remplacer(cont, rangs.map((r) => (r.pied ? pied(r.n, r.niveau, cle(r.n) === liste) : ligne(r))));
  if (!visibles.length) ajouter(cont, h('p', { class: 'vide' }, S.recherche || filtreActif() ? t('arbre.aucun_resultat') : t('arbre.aucune_tache')));
  cont.scrollTop = top;
  if (actif) cont.querySelector(`[data-cle="${CSS.escape(actif)}"]`)?.focus({ preventScroll: true });
  $('#arbre-titre').textContent = !S.voir.taches ? t('arbre.titre_notes') : S.filtreAMoi ? t('arbre.titre_a_moi') : S.toutes ? t('arbre.titre_toutes') : t('arbre.titre_ouvertes');
  majVoir();
  $('#chip-filtre').hidden = !S.filtreAMoi;
}

// INV-REMONTER-1 : « Remonter » ouvre le parent et le rend visible ; s'il est masqué par la recherche ou un filtre, ceux-ci sont effacés
// (plus simple que forcer le parent : l'arbre redevient celui qu'on connaît, d'où l'on se resitue).
function remonter({ type, id }) {
  const k = `${type}:${id}`;
  if (!chemin(arbreFiltre(), (n) => cle(n) === k)) { fixerTerme(''); razFiltres(); }
  if (type === 'tache') ouvrir(id); else ouvrirVue('cascade', k);
}
function basculer(n) {
  if (forcer()) {
    const k = cle(n);
    if (!replisFiltre.delete(k)) replisFiltre.add(k);
    dessiner();
    return;
  }
  ouverts[cle(n)] = !estOuvert(n);
  sauver();
  dessiner();
}
// Ouvre, dans l'arbre unique, le chemin qui mène à une note (ou à un dossier) : lectures niveau par niveau, puis surbrillance.
async function revelerNote({ chemin: cible, dossier = false }) {
  const r = await chemineVers(dossier ? cible : cible.split('/').slice(0, -1).join('/'));
  if (!r) return;
  r.cles.forEach((c) => { ouverts[c] = true; });
  if (r.ancre) chemin(S.arbre, (n) => cle(n) === r.ancre)?.forEach((n) => { ouverts[cle(n)] = true; });
  sauver();
  cleFocus = dossier ? `dossier:${cible}` : `note:${cible}`;
  dessiner();
  cont.querySelector(`[data-cle="${CSS.escape(cleFocus)}"]`)?.scrollIntoView({ block: 'nearest' });
}
function noeudDe(el) { const v = visibles.find((x) => cle(x.n) === el?.dataset.cle); return v?.n; }

function reveler(k, focus = false) {
  const c = chemin(S.arbre, (n) => cle(n) === k);
  if (!c) return;
  c.slice(0, -1).forEach((n) => { ouverts[cle(n)] = true; });
  sauver();
  cleFocus = k;
  dessiner();
  const row = cont.querySelector(`[data-cle="${CSS.escape(k)}"]`);
  row?.scrollIntoView({ block: 'nearest' });
  if (focus) row?.focus({ preventScroll: true });
}

function surTouche(e) {
  const rows = [...cont.querySelectorAll('.ligne')];
  const i = rows.indexOf(document.activeElement);
  if (i < 0) return;
  const n = noeudDe(rows[i]);
  const niv = +rows[i].dataset.niveau;
  const aller = (j) => { if (rows[j]) { rows[j].focus(); e.preventDefault(); } };
  switch (e.key) {
    case 'ArrowDown': return aller(i + 1);
    case 'ArrowUp': return aller(i - 1);
    case 'Home': return aller(0);
    case 'End': return aller(rows.length - 1);
    case 'ArrowRight':
      e.preventDefault();
      if (n.enfants?.length && !estOuvert(n)) basculer(n); else if (n.enfants?.length) rows[i + 1]?.focus();
      return;
    case 'ArrowLeft':
      e.preventDefault();
      if (n.enfants?.length && estOuvert(n)) basculer(n);
      else for (let j = i - 1; j >= 0; j--) if (+rows[j].dataset.niveau < niv) { rows[j].focus(); break; }
      return;
    case 't': if (n.type === 'dossier' && !n.racine) { e.preventDefault(); ouvrirVue('base', n.id); } return; // « Voir en tableau » au clavier (INV-BASES-1)
    case 'Enter': case ' ':
      e.preventDefault();
      if (n.type === 'note') { noterCourant(n); ouvrirNote(n.id); } else if (n.type === 'dossier') { noterCourant(n); basculer(n); } else if (n.type === 'tache') ouvrir(n.id); else if (e.key === 'Enter' && n.mot) ouvrirVue('etiquette', n.mot); else if (e.key === 'Enter' && n.type !== 'groupe') ouvrirVue('cascade', cle(n)); else basculer(n);
  }
}

// Onglets du volet gauche : « Tâches » (cet arbre, notes comprises, INV-ARBRE-5), « Mails », « Skills ».
const ONGLETS = ['taches', 'mails', 'skills'];
// INV-MAIL-6 : la messagerie n'est lue qu'à l'ouverture de l'onglet « Mails » (module et requêtes à la demande).
function voletMails() { if (S.onglet === 'mails') chargerEcran('mail-volet').then((m) => m.dessinerVoletMail($('#pan-mails')), (e) => erreur(e.message)); }

// Poste seulement (INV-CONSIGNES-1) : l'onglet « Skills » ne lit /api/consignes qu'à son ouverture, jamais avant.
function voletSkills() { if (S.onglet === 'skills') chargerEcran('skills-onglet').then((m) => m.dessinerOngletSkills($('#pan-skills')), (e) => erreur(e.message)); }

function majOnglets() {
  for (const id of ONGLETS) {
    const actif = S.onglet === id, b = $(`#onglet-${id}`);
    b.setAttribute('aria-selected', String(actif));
    b.tabIndex = actif ? 0 : -1;
    $(`#pan-${id}`).hidden = !actif;
  }
  $('#volet-gauche').setAttribute('aria-label', t(`notes.volet_${S.onglet}`));
}

function initOnglets() {
  for (const id of ONGLETS) $(`#onglet-${id}`).addEventListener('click', () => fixerOnglet(id));
  $('#onglets').addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const o = ONGLETS[(ONGLETS.indexOf(S.onglet) + (e.key === 'ArrowRight' ? 1 : ONGLETS.length - 1)) % ONGLETS.length];
      fixerOnglet(o); $(`#onglet-${o}`).focus();
    }
  });
  on('onglet', () => { majOnglets(); voletMails(); voletSkills(); });
  majOnglets();
  voletMails();
  voletSkills();
}

export function initArbre() {
  initOnglets();
  cont = $('#arbre');
  cont.addEventListener('keydown', surTouche);
  cont.addEventListener('focusin', (e) => {
    const k = e.target.dataset?.cle;
    if (!k || k === cleFocus) return;
    cont.querySelector('.ligne[tabindex="0"]')?.setAttribute('tabindex', '-1');
    e.target.setAttribute('tabindex', '0');
    cleFocus = k;
  });
  cont.addEventListener('focusin', (e) => montrerPied(e.target));
  cont.addEventListener('mouseover', (e) => { if (!e.buttons) montrerPied(e.target); }); // bouton enfoncé : un glisser, la mise en page ne bouge pas
  cont.addEventListener('mouseleave', () => { libererPieds(); montrerPied(cont.contains(document.activeElement) ? document.activeElement : null); });
  // La bascule se fait au relâchement, repérée par la clé de la ligne et non par l'élément : un redessin entre l'appui et le
  // relâchement (l'arbre se rafraîchit seul) ne la perd plus ; un glisser parti du chevron ne relâche pas ici, donc ne bascule pas.
  let appui = null, appuiXY = null;
  const cleChev = (e) => (e.button === 0 ? e.target.closest?.('.chev:not(.vide)')?.closest('.ligne')?.dataset.cle : null) || null;
  cont.addEventListener('mousedown', (e) => { appui = cleChev(e); appuiXY = [e.clientX, e.clientY]; });
  const relacher = (k) => {
    const n = k && k === appui ? noeudDe(cont.querySelector(`.ligne[data-cle="${CSS.escape(k)}"]`)) : null;
    appui = null;
    if (!n) return;
    basculeAt = performance.now();
    cleFocus = k;
    basculer(n);
    cont.querySelector(`.ligne[data-cle="${CSS.escape(k)}"]`)?.focus({ preventScroll: true });
  };
  cont.addEventListener('mouseup', (e) => relacher(cleChev(e)));
  // INV-ARBRE-3 : la ligne est déplaçable ; un tremblement de 4 px sur le chevron lance un glisser qui avale le `mouseup`.
  // Un glisser parti du chevron et lâché à moins de 10 px de l'appui est donc un clic : il bascule (mesuré au pointeur, pas
  // à l'élément survolé, que le défilement automatique du glisser près d'un bord a pu déplacer).
  cont.addEventListener('dragend', (e) => {
    const [x, y] = appuiXY || [Infinity, Infinity];
    relacher(Math.hypot(e.clientX - x, e.clientY - y) < 10 ? appui : null);
  });
  cont.addEventListener('click', (e) => {
    const row = e.target.closest('.ligne');
    const n = noeudDe(row);
    if (!n || e.target.closest('.st-chg, .st-refus')) return;
    if (e.target.closest('.chev:not(.vide)') && performance.now() - basculeAt < 1000) return; // déjà basculé à l'appui
    cleFocus = cle(n);
    const puce = e.target.closest('.etiq[data-etiquette]'); // INV-ETIQUETTE-4 : clic sur une puce = vue de l'étiquette
    if (puce) { ouvrirVue('etiquette', puce.dataset.etiquette); return; }
    if (n.type === 'dossier' && e.target.closest('.t-base')) { ouvrirVue('base', n.id); row.focus?.(); return; } // INV-BASES-1 : vue en lecture seule
    if (n.type === 'conteneur') noterCourant(n);
    if (e.target.classList.contains('chev') || n.type === 'dossier') { if (n.type === 'dossier') noterCourant(n); basculer(n); } else if (n.type === 'note') { noterCourant(n); ouvrirNote(n.id); } else if (n.type === 'tache') ouvrir(n.id); else if (n.mot) ouvrirVue('etiquette', n.mot); else if (n.type === 'groupe') basculer(n); else ouvrirVue('cascade', cle(n));
    row.focus?.();
  });
  brancher(cont, cont);

  for (const [id, val] of [['#vue-ouvertes', false], ['#vue-toutes', true]]) $(id).addEventListener('click', () => fixerToutes(val));
  for (const [id, cle2] of [['#voir-taches', 'taches'], ['#voir-notes', 'notes']]) $(id).addEventListener('click', () => fixerVoir({ [cle2]: !S.voir[cle2] }));
  $('#btn-note-neuve').addEventListener('click', () => nouvelleNote(dossierCourant()));
  $('#btn-note-actu').addEventListener('click', actualiser);
  $('#btn-graphe').addEventListener('click', () => ouvrirGraphe(null));
  on('voir', dessiner);
  on('notes-arbre', dessiner);
  on('notes-reveler', revelerNote);
  initNotesArbre();
  on('toutes', majBascule);
  $('#chip-filtre').addEventListener('click', () => { S.filtreAMoi = false; emit('filtre'); });
  on('arbre', dessiner);
  surOccupees(dessiner);
  on('filtre', () => { dessiner(); });
  on('selection', (id) => {
    if (id) reveler(`tache:${id}`);
    else if (S.vue === 'note' && S.note) { if (avecNotes()) revelerNote({ chemin: S.note }); else dessiner(); }
    else if (S.portee) reveler(S.portee);
    else dessiner();
  });
  on('remonter', remonter);
  on('deplier', (k) => { ouverts[k] = true; sauver(); dessiner(); });
  on('deplace', ({ cle: k, depuis }) => reveler(k, depuis === cont));
  initFiltres();
  majBascule();
}
// Boutons Tâches / Notes ; les gestes propres aux notes disparaissent si la fonction « notes » est fermée.
function majVoir() {
  for (const [id, v] of [['#voir-taches', S.voir.taches], ['#voir-notes', S.voir.notes]]) $(id).setAttribute('aria-pressed', String(v));
  const notes = fonction('notes');
  for (const id of ['#voir-notes', '#btn-note-neuve', '#btn-note-actu', '#btn-graphe', '#notes-guide']) { const b = $(id); if (b) b.hidden = !notes; }
  $('#filtres').hidden = !S.voir.taches;
  $('#vue-ouvertes').closest('.bascule').hidden = !S.voir.taches;
}
export function majBascule() {
  // Bascule partagée : le volet gauche et l'en-tête de la cascade portent les mêmes boutons [data-vue].
  document.querySelectorAll('[data-vue="ouvertes"]').forEach((b) => b.setAttribute('aria-pressed', String(!S.toutes)));
  document.querySelectorAll('[data-vue="toutes"]').forEach((b) => b.setAttribute('aria-pressed', String(S.toutes)));
}
export function focaliser() { (cont.querySelector('.ligne[tabindex="0"]') || cont.querySelector('.ligne'))?.focus(); }
