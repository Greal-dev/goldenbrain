// Rôle : tableau Kanban 4 colonnes du palier 2 (INV-PALIER-2) — vue à plat sans arborescence,
//        glisser-déposer + menu clavier, tiroir/modale de journal chronologique et échange via le manager.
// Frontières : chargé paresseusement par `paresseux.js` ; styles servis dans `/style-tout.css` (`kanban.css`, INV-REACTIVITE-1) ;
//        lit `/api/kanban` et `/api/kanban/taches/{id}` ; déplace via `POST /api/taches/{id}/statut` ;
//        échange via `POST /api/manager/message` avec `tache`. Aucun HTML brut (INV-WEB-1).
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { rendreMd } from './md.js';
import { charger } from './paresseux.js';

const COLONNES = ['a_faire', 'en_cours', 'bloquee', 'terminee'];
const LIB_COL = {
  a_faire: 'kanban.col_a_faire',
  en_cours: 'kanban.col_en_cours',
  bloquee: 'kanban.col_bloquee',
  terminee: 'kanban.col_terminee',
};
const LIB_TYPE = {
  trace: 'kanban.type_trace',
  note: 'kanban.type_note',
  tour: 'kanban.type_tour',
  fiche: 'kanban.type_fiche',
};

let conteneur = null, donnees = null, limiteTerminees = 20, modaleEl = null, tacheModale = null;

function ouvrirVoletManager() {
  charger('manager', (m) => m.initManager()).then((m) => m.ouvrirManager(true), (e) => erreur(e.message));
}

async function deplacer(id, col) {
  const statut = donnees?.statuts_cibles?.[col];
  if (!statut) return;
  try {
    await post(`/taches/${encodeURIComponent(id)}/statut`, { statut });
    await rafraichirKanban();
    if (tacheModale === id) await chargerModale(id);
  } catch (e) {
    erreur(e.message);
  }
}

function selectColonne(id, colActuelle) {
  return h('select', {
    class: 'kb-deplacer',
    'data-id': `kb-deplacer-${id}`,
    'aria-label': t('kanban.deplacer_vers'),
    onclick: (e) => e.stopPropagation(),
    onchange: (e) => {
      e.stopPropagation();
      if (e.target.value !== colActuelle) deplacer(id, e.target.value);
    },
  }, COLONNES.map((c) => h('option', { value: c, selected: c === colActuelle ? true : null }, t(LIB_COL[c]))));
}

function elCarte(carte) {
  const badges = h('div', { class: 'kb-badges' },
    carte.tour_actif ? h('span', { class: 'kb-badge kb-badge-ia' }, h('span', { class: 'tourne', 'aria-hidden': 'true' }), t('kanban.badge_en_cours')) : null,
    carte.attente_humain ? h('span', { class: 'kb-badge kb-badge-attente' }, t('kanban.badge_attente')) : null);
  const classes = ['kb-carte'];
  if (carte.tour_actif) classes.push('kb-carte-ia');
  if (carte.attente_humain) classes.push('kb-carte-attente');
  const article = h('article', {
    class: classes.join(' '),
    draggable: 'true',
    'data-tache': carte.id,
    ondragstart: (e) => {
      e.dataTransfer?.setData('text/plain', carte.id);
      article.classList.add('kb-dragging');
    },
    ondragend: () => { article.classList.remove('kb-dragging'); },
    onclick: () => ouvrirModale(carte.id),
  },
  h('div', { class: 'kb-carte-tete' },
    h('button', {
      type: 'button',
      class: 'kb-carte-titre',
      onclick: (e) => { e.stopPropagation(); ouvrirModale(carte.id); },
    }, carte.titre)),
  carte.resume ? h('p', { class: 'kb-carte-resume' }, carte.resume) : null,
  h('div', { class: 'kb-carte-pied' },
    badges,
    carte.maj ? h('time', null, carte.maj) : null,
    selectColonne(carte.id, carte.colonne)));
  return article;
}

function elColonne(col) {
  const liste = h('div', { class: 'kb-liste' },
    col.taches.length ? col.taches.map(elCarte) : h('p', { class: 'kb-vide' }, t('kanban.vide')));
  const voirPlus = col.id === 'terminee' && col.tronquee
    ? h('button', {
      type: 'button',
      class: 'btn petit kb-voir-plus',
      onclick: () => { limiteTerminees += 20; rafraichirKanban(); },
    }, t('kanban.voir_plus', { n: col.total - col.taches.length }))
    : null;
  const section = h('section', {
    class: 'kb-col',
    'data-col': col.id,
    'aria-label': t(LIB_COL[col.id]),
    ondragover: (e) => { e.preventDefault(); section.classList.add('kb-survol'); },
    ondragleave: () => { section.classList.remove('kb-survol'); },
    ondrop: (e) => {
      e.preventDefault();
      section.classList.remove('kb-survol');
      const id = e.dataTransfer?.getData('text/plain');
      if (id) deplacer(id, col.id);
    },
  },
  h('header', { class: 'kb-col-tete' },
    h('span', { class: 'kb-col-nom' }, h('span', { class: 'kb-col-dot', 'aria-hidden': 'true' }), t(LIB_COL[col.id])),
    h('span', { class: 'n' }, String(col.total))),
  liste,
  voirPlus);
  return section;
}

function rendre() {
  if (!conteneur || !donnees) return;
  const racine = h('div', { class: 'kb-racine', 'data-id': 'kanban-tableau' },
    h('header', { class: 'kb-barre' },
      h('h1', null, t('kanban.titre')),
      h('button', {
        type: 'button',
        class: 'btn primaire',
        'data-id': 'kb-nouvelle-demande',
        onclick: ouvrirVoletManager,
      }, t('kanban.nouvelle_demande'))),
    h('div', { class: 'kb-grille' }, donnees.colonnes.map(elColonne)));
  remplacer(conteneur, racine);
}

export function fermerModaleKanban() {
  if (modaleEl) { modaleEl.remove(); modaleEl = null; }
  tacheModale = null;
}

function onKeyModale(e) {
  if (e.key === 'Escape' && modaleEl) {
    e.preventDefault();
    fermerModaleKanban();
    document.removeEventListener('keydown', onKeyModale);
  }
}

async function ouvrirModale(id) {
  fermerModaleKanban();
  tacheModale = id;
  const modale = h('div', { class: 'kb-modale', role: 'dialog', 'aria-modal': 'true', 'data-id': 'kb-modale' },
    h('div', { class: 'kb-modale-tete' },
      h('h2', null, t('kanban.chargement')),
      h('button', { type: 'button', class: 'btn petit', 'aria-label': t('kanban.fermer'), onclick: fermerModaleKanban }, '×')));
  modaleEl = h('div', {
    class: 'kb-voile',
    onclick: (e) => { if (e.target === modaleEl) fermerModaleKanban(); },
  }, modale);
  document.body.append(modaleEl);
  document.addEventListener('keydown', onKeyModale);
  await chargerModale(id);
}

async function chargerModale(id) {
  if (!modaleEl || tacheModale !== id) return;
  try {
    const d = await api(`/kanban/taches/${encodeURIComponent(id)}`);
    if (!modaleEl || tacheModale !== id) return;
    const modale = modaleEl.querySelector('.kb-modale');
    const ficheLignes = [
      d.fiche?.situation ? h('p', null, h('b', null, `${t('kanban.fiche_situation')} : `), d.fiche.situation) : null,
      d.fiche?.fait ? h('p', null, h('b', null, `${t('kanban.fiche_fait')} : `), d.fiche.fait) : null,
      d.fiche?.prochain_pas ? h('p', null, h('b', null, `${t('kanban.fiche_prochain_pas')} : `), d.fiche.prochain_pas) : null,
    ].filter(Boolean);
    const journal = d.journal?.length
      ? h('ol', { class: 'kb-journal', 'data-id': 'kb-journal' }, d.journal.map((e) => h('li', { class: 'kb-entree', 'data-type': e.type },
        h('div', { class: 'kb-entree-meta' },
          h('span', { class: 'kb-entree-type' }, t(LIB_TYPE[e.type] || 'kanban.type_trace')),
          e.quand ? h('time', null, e.quand) : null),
        rendreMd(h('div', { class: 'kb-entree-texte md' }), e.texte || ''))))
      : h('p', { class: 'kb-vide' }, t('kanban.journal_vide'));

    const saisie = h('textarea', {
      id: 'kb-mgr-saisie',
      rows: '2',
      placeholder: t('kanban.manager_placeholder'),
      'aria-label': t('kanban.manager_titre'),
    });
    const statutEnvoi = h('p', { class: 'kb-manager-ok', hidden: '' }, t('kanban.manager_envoye'));
    let enCours = false;
    const envoyer = async () => {
      const texte = saisie.value.trim();
      if (!texte || enCours) return;
      enCours = true;
      try {
        await post('/manager/message', { texte, tache: d.id });
        saisie.value = '';
        statutEnvoi.hidden = false;
        ouvrirVoletManager();
      } catch (err) {
        erreur(err.message);
      } finally {
        enCours = false;
      }
    };
    saisie.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); envoyer(); } });

    remplacer(modale,
      h('header', { class: 'kb-modale-tete' },
        h('h2', null, d.titre),
        selectColonne(d.id, d.colonne),
        h('button', { type: 'button', class: 'btn petit', 'aria-label': t('kanban.fermer'), onclick: fermerModaleKanban }, '×')),
      h('div', { class: 'kb-modale-corps' },
        ficheLignes.length ? h('div', { class: 'kb-fiche' }, ficheLignes) : null,
        h('h3', { class: 'kb-journal-titre' }, t('kanban.journal_titre')),
        journal),
      h('form', { class: 'kb-manager-form', onsubmit: (e) => { e.preventDefault(); envoyer(); } },
        h('label', { for: 'kb-mgr-saisie' }, t('kanban.manager_titre')),
        h('div', { class: 'kb-manager-ligne' },
          saisie,
          h('button', { type: 'submit', class: 'btn primaire', 'data-id': 'kb-mgr-envoyer' }, t('kanban.manager_envoyer'))),
        statutEnvoi));
  } catch (e) {
    erreur(e.message);
    fermerModaleKanban();
  }
}

export async function rafraichirKanban() {
  if (!conteneur) return;
  try {
    donnees = await api(`/kanban?limite_terminees=${limiteTerminees}`);
    rendre();
  } catch (e) {
    erreur(e.message);
  }
}

export async function dessinerKanban(el) {
  conteneur = el;
  await rafraichirKanban();
}
