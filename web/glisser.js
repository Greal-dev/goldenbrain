// Rôle : arbre libre, code partagé par le volet gauche et la cascade — glisser-déposer, boutons de ligne, raccourcis, admissibilité d'un geste.
// Frontières : l'admissibilité d'un geste est calculée sur l'arbre en mémoire (aucun appel serveur au survol) ;
// seul le dépôt agit, par tree-moves.js (déplacer, monter, « Déplacer vers… », menus), chargé au premier geste.
// INV-WEB-1 : aucun HTML injecté, tout passe par h().
import { h } from './dom.js';
import { S, emit, erreur, cleNoeud as cle } from './store.js';
import { ouvert } from './interface.js';
import { charger, onDemand } from './paresseux.js';
import { t } from './langues.js';
// liens, alignement-plan, transfo et chaines : même règle (INV-REACTIVITE-1), chargés au premier geste qui les sert
const chargerPuis = (nom, f) => charger(nom).then(f).catch((e) => erreur(e.message));
// INV-REACTIVITE-1 : les gestes (tree-moves.js) arrivent au premier usage ; les gestionnaires de glisser-déposer restent ici, synchrones :
// dataTransfer et preventDefault n'attendent pas un module, seul l'effet du dépôt part après.
const moves = (fn) => (...args) => chargerPuis('tree-moves', (m) => m[fn](...args));
const deplacer = moves('deplacer'), monter = moves('monter'), dialogueVers = moves('dialogueVers'), menuDepot = moves('menuDepot'), menuAjout = moves('menuAjout');
export const deplacerVers = moves('deplacerVers');
const nouvelleRoutine = onDemand('routines', 'nouvelleRoutine');
// Même règle que conversion.js : `vide` est calculé par le serveur (INV-CONVERSION-1).
const gestesConversion = (n) => (n?.type === 'tache' ? ['en_projet'] : n?.type === 'conteneur' && n.vide ? ['en_tache'] : []);
// INV-URGENT-1 : « Marquer urgente » au clic droit d'une tâche pas encore urgente (la sortie vit dans le bandeau).
const gestesUrgence = (n) => (n?.type === 'tache' && !S.etat.urgentes?.some((u) => u.id === n.id) ? ['urgente'] : []);
import { ajouterEnfant, gestesEnfant } from './arbre.js'; // cycle voulu : appelés au clic seulement, jamais à l'évaluation

// Index de l'arbre complet (jamais la copie filtrée d'une vue) : clé -> {n, parent}.
export function indexer() {
  const m = new Map();
  const visiter = (ns, parent) => { for (const n of ns) { m.set(cle(n), { n, parent }); visiter(n.enfants || [], n); } };
  visiter(S.arbre, null);
  return m;
}

// Tableau des gestes du contrat (lot 4) : une tâche ne se dépose que sur une tâche ou un conteneur ;
// jamais sur soi-même ni sur un descendant ; déposer là où l'élément est déjà n'a aucun effet.
export function admis(src, cible, idx) {
  if (!src.deplacable || cle(src) === cle(cible)) return false;
  if (src.type !== 'tache' && !ouvert('alignement')) return false; // un projet se déplace avec son dossier : geste d'alignement
  // Par clé : la tâche ouverte dans le volet droit n'est pas toujours l'objet même de l'arbre.
  for (let p = idx.get(cle(cible))?.parent; p; p = idx.get(cle(p))?.parent) if (cle(p) === cle(src)) return false;
  if (idx.get(cle(src))?.parent === cible) return false;
  return src.type === 'tache' ? (cible.type === 'tache' || cible.type === 'conteneur') : cible.type !== 'tache';
}

// Boutons de ligne, visibles au survol et au focus (CSS) ; les clics sont captés par `brancher`.
export function actionsLigne(n) {
  const projet = n.type === 'conteneur';
  const fixe = projet && !ouvert('alignement'); // le dossier d'un projet ne suit plus l'arbre : ni monter ni déplacer
  const ajout = gestesEnfant(n).length > 0;
  if (!n.deplacable && !n.montable && !projet && !ajout) return null;
  const b = (act, glyphe, titre) => h('button', { type: 'button', class: 'act-ligne', 'data-act': act, tabindex: act === 'ajout' ? '0' : '-1', title: titre, 'aria-label': act === 'ajout' ? titre : `${titre.split(' — ')[0]} : ${n.titre}` }, glyphe);
  return h('span', { class: 'actions-ligne' },
    ajout ? b('ajout', '＋', t('glisser.ajouter', { titre: n.titre })) : null,
    n.montable && !fixe ? b('monter', '↰', t('glisser.monter')) : null,
    n.deplacable && !fixe ? b('vers', '↳', t('glisser.vers')) : null,
    projet && ouvert('transformations') ? b('reduire', '⊟', t('glisser.reduire')) : null,
    projet ? b('routine', '⏰', t('glisser.routine')) : null,
    projet ? b('chaine', '⛓', t('glisser.chaine')) : null);
}

// Branche glisser-déposer, boutons et raccourcis sur un conteneur de lignes [data-cle].
// `defile` : élément qui défile ; `haut` : hauteur d'un en-tête collant à ignorer pour le défilement automatique.
export function brancher(cont, defile, haut = 0) {
  let glisse = null, cleSurvol = null, minuteur = 0;
  const ligneDe = (x) => x.closest?.('[data-cle]');
  const effacer = () => {
    clearTimeout(minuteur); cleSurvol = null;
    cont.querySelectorAll('.cible-ok, .cible-ko').forEach((x) => x.classList.remove('cible-ok', 'cible-ko'));
  };
  const fin = () => { effacer(); cont.querySelectorAll('.glisse').forEach((x) => x.classList.remove('glisse')); glisse = null; };
  const defiler = (e) => {
    const r = defile.getBoundingClientRect(), zoneH = 40, haute = r.top + haut;
    if (e.clientY < haute + zoneH) defile.scrollTop -= Math.ceil((haute + zoneH - e.clientY) / zoneH * 18);
    else if (e.clientY > r.bottom - zoneH) defile.scrollTop += Math.ceil((e.clientY - (r.bottom - zoneH)) / zoneH * 18);
  };
  cont.addEventListener('dragstart', (e) => {
    const row = ligneDe(e.target), en = row && indexer().get(row.dataset.cle);
    if (!en || !en.n.deplacable) { e.preventDefault(); return; }
    glisse = { n: en.n, idx: indexer() };
    e.dataTransfer.setData('text/plain', en.n.id);
    e.dataTransfer.effectAllowed = 'move';
    setTimeout(() => row.classList.add('glisse'), 0); // après la capture de l'image de glisse
  });
  cont.addEventListener('dragover', (e) => {
    if (!glisse) return;
    defiler(e);
    const row = ligneDe(e.target);
    if (row?.dataset.cle !== cleSurvol) {
      effacer(); cleSurvol = row?.dataset.cle ?? null;
      // Un groupe replié se déplie après ~700 ms de survol.
      if (row?.getAttribute('aria-expanded') === 'false') minuteur = setTimeout(() => emit('deplier', cleSurvol), 700);
    }
    if (!row) return;
    const en = glisse.idx.get(row.dataset.cle), ok = !!en && admis(glisse.n, en.n, glisse.idx);
    row.classList.remove('cible-ok', 'cible-ko');
    row.classList.add(ok ? 'cible-ok' : 'cible-ko');
    e.dataTransfer.dropEffect = ok ? 'move' : 'none';
    if (ok) e.preventDefault(); // sans preventDefault le navigateur affiche le curseur interdit
  });
  cont.addEventListener('dragleave', (e) => { if (!cont.contains(e.relatedTarget)) effacer(); });
  cont.addEventListener('drop', (e) => {
    if (!glisse) return;
    const g = glisse, row = ligneDe(e.target), en = row && g.idx.get(row.dataset.cle);
    fin();
    if (!en || !admis(g.n, en.n, g.idx)) return;
    e.preventDefault();
    if (g.n.type === 'tache' && en.n.type === 'tache') menuDepot(e.clientX, e.clientY, g.n, en.n);
    else deplacer(g.n, en.n, g.idx, cont);
  });
  cont.addEventListener('dragend', fin);

  // INV-ARBRE-3 : un projet neuf (vide) est absent de S.arbre ; son bouton agit quand même, sur l'id lu dans la clé de la ligne.
  const neuf = (k) => {
    const [type, ...id] = k.split(':');
    const titre = cont.querySelector(`[data-cle="${CSS.escape(k)}"] .titre`)?.textContent;
    return type === 'conteneur' && titre ? { n: { type, id: id.join(':'), titre } } : null;
  };
  const agir = (act, k, bouton) => {
    const idx = indexer(), en = idx.get(k) ?? neuf(k);
    if (!en) return;
    if (act === 'ajout') {
      const gestes = gestesEnfant(en.n);
      // Le ＋ d'une tâche reste direct (INV-ARBRE-3) ; celui d'un projet vide offre aussi « Transformer en tâche ».
      if (gestes.length === 1) ajouterEnfant(en.n, gestes[0]); else if (gestes.length) menuAjout(bouton, en.n, [...gestes, ...gestesConversion(en.n)]);
      return;
    }
    if (act === 'routine' && en.n.type === 'conteneur') { nouvelleRoutine(en.n.id); return; }
    if (act === 'chaine' && en.n.type === 'conteneur') { chargerPuis('chaines', (m) => m.lancerChaine(en.n.id)); return; }
    if (en.n.type !== 'tache' && !ouvert('alignement') && act !== 'reduire') return;
    if (act === 'monter' && en.n.montable) monter(en.n, idx, cont);
    else if (act === 'vers' && en.n.deplacable) dialogueVers(en.n, idx, cont);
    else if (act === 'reduire' && en.n.type === 'conteneur' && ouvert('transformations')) chargerPuis('transfo', (m) => m.reduire(en.n));
  };
  // Capture : les boutons et raccourcis passent avant le clic de ligne et la navigation fléchée du module.
  cont.addEventListener('click', (e) => {
    const b = e.target.closest?.('.act-ligne');
    if (!b) return;
    e.stopPropagation(); e.preventDefault();
    agir(b.dataset.act, ligneDe(b)?.dataset.cle, b);
  }, true);
  // Clic droit sur une ligne : créer en enfant ou transformer (INV-CONVERSION-1), menu sous la ligne.
  cont.addEventListener('contextmenu', (e) => {
    const row = ligneDe(e.target), k = row?.dataset.cle, en = k && (indexer().get(k) ?? neuf(k));
    const gestes = en ? [...gestesEnfant(en.n), ...gestesConversion(en.n), ...gestesUrgence(en.n)] : [];
    if (!gestes.length) return;
    e.preventDefault();
    menuAjout(row, en.n, gestes);
  });
  cont.addEventListener('keydown', (e) => {
    const row = document.activeElement;
    if (!row?.matches?.('[data-cle]') || !cont.contains(row) || e.ctrlKey || e.altKey || e.metaKey) return;
    if (e.shiftKey && e.key === 'ArrowLeft') { e.preventDefault(); e.stopPropagation(); agir('monter', row.dataset.cle); }
    else if (!e.shiftKey && e.key === 'm') { e.preventDefault(); e.stopPropagation(); agir('vers', row.dataset.cle); }
  }, true);
}
