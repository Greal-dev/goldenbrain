// Rôle : onglet « Documents liés » — panneau d'une tâche (à côté des Notes) et déroulant d'un projet, d'une opération ou d'une
// casquette (en-tête de la vue en cascade) : documents créés, modifiés ou consultés par l'agent, ou liés à la main, agrégés par
// tâche d'origine avec un filtre, du plus récent au plus ancien.
// Frontières : API HTTP seule (GET /documents ; POST /documents/ouvrir|lier|retirer|classer, poste seulement) ; le serveur décide de ce
// qu'est un document et n'ouvre que ce qui figure au relevé ; une note du vault s'ouvre dans GoldenBrain.
// Invariant : INV-DOCS-1 (« Retirer » ne défait que le lien, après confirmation ; aucun fichier n'est jamais supprimé).
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur, on, ouvrirNote } from './store.js';
import { ouvrirFichier } from './lecteur.js';
import { formulaire } from './dialogue.js';
import { deroulant } from './deroulant.js';
import { t } from './langues.js';

const enc = encodeURIComponent;
const NATURES = { cree: 'documents.cree', modifie: 'documents.modifie', consulte: 'documents.consulte', cite: 'documents.cite', manuel: 'documents.manuel' };
const vivants = new Set(); // vues affichées, relues sur l'événement `documents`
let ecoute = false, minuteur = 0;

function surEvenement() {
  clearTimeout(minuteur); // une rafale d'outils pendant un tour : une seule relecture
  minuteur = setTimeout(() => { for (const v of [...vivants]) if (v.el.isConnected) v.recharger(); else vivants.delete(v); }, 800);
}

// Lecteur intégré d'abord (INV-LECTEUR-1) ; format illisible ou chemin refusé : la route des documents liés (application du poste).
// Un lien web (`x.web`) ne se lit pas dans le lecteur : il s'ouvre dans le navigateur du poste (INV-DOCS-1).
async function ouvrirDoc(de, x) {
  const poste = async () => {
    try {
      const r = await post('/documents/ouvrir', { de, chemin: x.chemin });
      if (r.note) ouvrirNote(r.note); else erreur(r.message, 'info');
    } catch (e) { erreur(e.message); }
  };
  if (x.web || !(await ouvrirFichier(x.chemin, false, poste))) await poste();
}

async function retirer(x, apres) {
  const ok = await formulaire({ titre: t('documents.retirer_titre'), texte: t('documents.retirer_texte', { nom: x.nom }),
    valider: t('documents.retirer'), focus: 'annuler', danger: true });
  if (!ok) return;
  try { await post('/documents/retirer', { tache: x.tache, chemin: x.chemin }); } catch (e) { erreur(e.message); }
  apres();
}

// Promeut ou rétrograde un document entre « Documents importants » et « Autres » (le choix persiste côté serveur).
async function classer(x, choix, apres) {
  try { await post('/documents/classer', { tache: x.tache, chemin: x.chemin, section: choix }); } catch (e) { erreur(e.message); }
  apres();
}

async function lier(tache, chemins, apres) {
  if (!chemins.length) {
    const r = await formulaire({ titre: t('documents.lier_titre'), texte: t('documents.lier_texte'), valider: t('documents.lier'),
      champs: [{ nom: 'chemin', label: t('documents.chemin'), requis: true, aide: t('documents.lien_aide') }] });
    if (!r) return;
    chemins = [r.chemin.trim()];
  }
  for (const chemin of chemins) {
    try { await post('/documents/lier', { tache, chemin }); } catch (e) { erreur(e.message); }
  }
  apres();
}

// Section repliable : « importants » ouverte par défaut, « autres » fermée ; l'état ouvert/fermé se garde dans le navigateur.
const CLE_SECTION = 'gb.docs.';
function section(de, classe, liste, agrege, apres) {
  let ouvert = classe === 'importants';
  try { const m = localStorage.getItem(CLE_SECTION + classe); if (m !== null) ouvert = m === '1'; } catch { /* stockage indisponible */ }
  return h('details', { class: 'docs-section', 'data-id': `docs-${classe}`, open: ouvert, ontoggle: (e) => {
    try { localStorage.setItem(CLE_SECTION + classe, e.currentTarget.open ? '1' : '0'); } catch { /* stockage indisponible */ }
  } },
  h('summary', null, t(classe === 'importants' ? 'documents.importants' : 'documents.autres', { n: liste.length })),
  liste.length ? h('ul', { class: 'docs-liste' }, liste.map((x) => ligne(de, x, agrege, apres))) : null);
}

function ligne(de, x, agrege, apres) {
  const perdu = x.existe === false; // disparu du disque : barré, jamais retiré d'office
  return h('li', { class: `doc${perdu ? ' introuvable' : ''}`, 'data-tache': x.tache },
    h('button', { class: 'doc-nom', type: 'button', title: x.web ? `${t('documents.lien')} : ${x.chemin}` : x.chemin, 'data-id': 'doc-ouvrir', disabled: perdu ? true : null, onclick: () => ouvrirDoc(de, x) },
      perdu ? h('s', null, x.nom) : x.nom),
    perdu ? h('span', { class: 'doc-perdu', 'data-id': 'doc-introuvable' }, t('documents.introuvable')) : null,
    h('span', { class: 'doc-meta' }, [t(NATURES[x.nature] || 'documents.modifie'), x.web ? x.domaine : '', x.date, agrege ? x.titre : ''].filter(Boolean).join(' · ')),
    x.supprimee ? h('span', { class: 'tag doc-supprimee' }, t('documents.tache_supprimee'))
      : h('button', { class: 'btn petit doc-classer', type: 'button', 'data-id': 'doc-classer',
        onclick: () => classer(x, x.classe === 'importants' ? 'autres' : 'importants', apres) },
      t(x.classe === 'importants' ? 'documents.retrograder' : 'documents.promouvoir')),
    x.supprimee ? null
      : h('button', { class: 'btn petit doc-retirer', type: 'button', title: t('documents.retirer_lien'), 'aria-label': t('documents.retirer_lien'),
        onclick: () => retirer(x, apres) }, '×'));
}

// Vue d'un relevé : `de` = tâche ou nœud de l'arbre ; `tache` (vue d'une tâche) active « Lier un document » et le glisser-déposer.
function vue(de, tache, surCompte) {
  const el = h('div', { class: 'docs', 'data-id': 'documents' });
  let filtre = '', r = null;
  const v = { el, recharger: null };
  function dessiner() {
    if (filtre && !r.taches.some((x) => x.id === filtre)) filtre = '';
    const choix = r.taches.length > 1 ? h('select', { class: 'docs-filtre', 'data-id': 'docs-filtre', 'aria-label': t('documents.filtre'),
      onchange: (e) => { filtre = e.target.value; dessiner(); } },
    h('option', { value: '' }, t('documents.toutes', { n: r.total })),
    r.taches.map((x) => h('option', { value: x.id, selected: x.id === filtre ? true : null },
      `${x.titre}${x.supprimee ? ` — ${t('documents.tache_supprimee')}` : ''} (${x.n})`))) : null;
    const docs = r.documents.filter((x) => !filtre || x.tache === filtre);
    const agrege = r.taches.some((x) => x.id !== de);
    const importants = docs.filter((x) => x.classe === 'importants'), autres = docs.filter((x) => x.classe !== 'importants');
    remplacer(el, h('div', { class: 'docs-outils' }, choix,
      tache ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'docs-lier', title: t('documents.lier_aide'), onclick: () => lier(tache, [], v.recharger) }, t('documents.lier')) : null),
    docs.length ? h('div', { class: 'docs-sections' }, section(de, 'importants', importants, agrege, v.recharger), section(de, 'autres', autres, agrege, v.recharger))
      : h('p', { class: 'vide' }, t(tache ? 'documents.vide_tache' : 'documents.vide')));
  }
  v.recharger = async () => {
    try { r = await api(`/documents?de=${enc(de)}`); } catch (e) { remplacer(el, h('p', { class: 'vide' }, e.message)); return; }
    dessiner(); surCompte(r.total);
  };
  if (tache) { // un fichier glissé depuis le gestionnaire de fichiers arrive en `file://…` (text/uri-list)
    el.addEventListener('dragover', (e) => { e.preventDefault(); el.classList.add('depot'); });
    el.addEventListener('dragleave', () => el.classList.remove('depot'));
    el.addEventListener('drop', (e) => {
      e.preventDefault(); el.classList.remove('depot');
      const brut = e.dataTransfer.getData('text/uri-list') || e.dataTransfer.getData('text/plain') || '';
      const chemins = brut.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith('#'));
      if (chemins.length) lier(tache, chemins, v.recharger); else erreur(t('documents.glisser_sans_chemin'));
    });
  }
  if (!ecoute) { ecoute = true; on('documents', surEvenement); }
  vivants.add(v);
  return v;
}

// Contenu de l'onglet d'une tâche : relu quand la tâche ouverte change, ou sur l'événement `documents`.
export function creerDocuments() {
  const boite = h('div', { class: 'docs-panneau', hidden: true });
  const compte = h('span', { class: 'p-n n', hidden: true, 'data-id': 'docs-compte' });
  const surCompte = (n) => { compte.textContent = String(n); compte.hidden = !n; compte.title = t('documents.bouton_n', { n }); };
  let id = null;
  return {
    el: boite,
    compte,
    charger(tid) {
      if (tid === id) return;
      id = tid;
      const v = vue(tid, tid, surCompte);
      remplacer(boite, v.el);
      v.recharger();
    },
  };
}

// Deux onglets dans l'en-tête du panneau « Notes » : « Notes » et « Documents liés (n) » ; un seul panneau, un seul intercalaire en
// mode discussion, une seule barre au téléphone (la conversation garde sa place). Le choix d'onglet est mémorisé dans le navigateur.
const CLE_ONGLET = 'gb.onglet-notes';
export function onglets(p, notesEl, docs) {
  const replier = p.querySelector('.p-replier');
  const bNotes = h('button', { type: 'button', role: 'tab', class: 'p-onglet' }, h('span', { class: 'p-onglet-txt' }, t('detail.notes')), p.querySelector('.p-tete > .p-n'));
  const bDocs = h('button', { type: 'button', role: 'tab', class: 'p-onglet', 'data-id': 'onglet-documents' }, h('span', { class: 'p-onglet-txt' }, t('documents.titre')), docs.compte);
  const choisir = (surDocs, memoriser = true) => {
    notesEl.hidden = surDocs; docs.el.hidden = !surDocs;
    bNotes.setAttribute('aria-selected', String(!surDocs)); bDocs.setAttribute('aria-selected', String(surDocs));
    if (memoriser) try { localStorage.setItem(CLE_ONGLET, surDocs ? 'docs' : 'notes'); } catch { /* stockage indisponible : séance */ }
  };
  for (const [b, surDocs] of [[bNotes, false], [bDocs, true]]) {
    b.addEventListener('click', () => { choisir(surDocs); if (p.classList.contains('replie')) replier.click(); });
  }
  const titre = p.querySelector('.p-titre');
  titre.setAttribute('role', 'tablist');
  titre.replaceChildren(bNotes, bDocs);
  let initial = 'notes';
  try { initial = localStorage.getItem(CLE_ONGLET) || 'notes'; } catch { /* stockage indisponible */ }
  choisir(initial === 'docs', false);
}

// En-tête de la vue en cascade : bouton « Documents liés (n) » et son déroulant, pour le nœud choisi.
let vu = null;
export function majDocumentsConteneur(zone, cont) {
  const cible = cont?.id || null;
  if (cible === vu && (zone.firstChild || !cible)) return;
  vu = cible; remplacer(zone);
  if (!cible) return;
  const bouton = h('button', { class: 'btn petit', type: 'button', 'data-id': 'docs-conteneur', title: t('documents.bouton_titre') }, t('documents.titre'));
  const panneau = h('div', { class: 'panneau docs-der', hidden: true });
  const v = vue(cible, null, (n) => { bouton.textContent = n ? t('documents.bouton_n', { n }) : t('documents.titre'); });
  panneau.append(v.el);
  deroulant({ bouton, panneau, garder: true, titre: t('documents.titre') });
  remplacer(zone, bouton, panneau);
  v.recharger();
}
