// Rôle : tableau des sujets du palier 2 (INV-SUJETS-1, INV-SUJETS-2) — l'interface de travail entre l'utilisateur et le
//        Manager : quatre colonnes fixes, une carte par sujet formulé avec les mots de l'utilisateur. Créer une carte, y
//        écrire, la glisser (souris ou doigt sur la poignée) ou la déplacer au clavier (« Déplacer vers… ») = un message au
//        Manager ; c'est lui qui répond sur la carte et la place. Téléphone : une colonne à la fois (onglets, défilement aimanté).
//        Synthèse (INV-SUJETS-4) : les cartes proposées par le Manager portent une marque discrète ; renommer, fusionner, écarter
//        = message au Manager ; « Fait » plafonnée (« Voir plus ») ; tableau vide à la première ouverture → une passe de synthèse.
// Frontières : chargé paresseusement (`paresseux.js`) ; styles `sujets.css` servis dans `/style-tout.css` (INV-REACTIVITE-1) ;
//        lit `/api/sujets`, écrit par `POST /api/sujets[/synthese|/{id}/message|deplacer|geste]` ; relu sur l'événement SSE
//        `sujets` (app.js).
//        Aucun statut réel n'est touché ici ; ni arbre ni fiche technique. Tout texte passe par h() (INV-WEB-1).
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { charger } from './paresseux.js';

const COLONNES = ['a_faire', 'en_cours', 'attente', 'fait'];
const LIB = { a_faire: 'sujets.col_a_faire', en_cours: 'sujets.col_en_cours', attente: 'sujets.col_attente', fait: 'sujets.col_fait' };
let conteneur = null, racine = null, grille = null, onglets = null, donnees = null, envoi = false;
let dialogue = null, ouvert = null, glisse = null, finGlisse = 0, tout = false, synthese = false;

const colonneDe = (s) => s.demande || s.colonne; // déplacement demandé : la carte attend le Manager dans la colonne visée
const auteur = (de) => t(de === 'vous' ? 'sujets.vous' : 'sujets.manager');
const sujet = (id) => donnees?.sujets.find((x) => x.id === id) ?? null;

function ouvrirVoletManager() {
  charger('manager', (m) => m.initManager()).then((m) => m.ouvrirManager(true), (e) => erreur(e.message));
}

function remplacerSujet(carte) {
  if (!donnees) return;
  const i = donnees.sujets.findIndex((x) => x.id === carte.id);
  if (i >= 0) donnees.sujets[i] = carte; else donnees.sujets.unshift(carte);
  rendre();
  majDialogue();
}

async function creer(zone) {
  const texte = zone.value.trim();
  if (!texte || envoi) return;
  envoi = true;
  try { remplacerSujet(await post('/sujets', { texte })); zone.value = ''; } catch (e) { erreur(e.message); } finally { envoi = false; }
}

async function deplacer(id, col) {
  const s = sujet(id);
  if (!s || col === colonneDe(s)) return;
  s.demande = col; // la carte suit le geste aussitôt, marquée « demandé » jusqu'à la réponse du Manager
  rendre();
  try { remplacerSujet(await post(`/sujets/${encodeURIComponent(id)}/deplacer`, { colonne: col })); } catch (e) { erreur(e.message); rafraichirSujets(); }
}

// --- glisser : souris sur toute la carte, doigt sur la poignée (ailleurs, le doigt fait défiler) -------------------------
function debutGlisser(e, s, carte) {
  if (e.button > 0 || e.target.closest('select, button, textarea, a[href]')) return;
  if (e.pointerType !== 'mouse' && !e.target.closest('.sj-poignee')) return;
  glisse = { s, carte, x0: e.clientX, y0: e.clientY, actif: false, cible: null };
  document.addEventListener('pointermove', bouger, { passive: false });
  document.addEventListener('pointerup', finir);
  document.addEventListener('pointercancel', nettoyer);
  if (e.pointerType !== 'mouse') e.preventDefault();
}

function marquer(col, oui) {
  if (col) racine?.querySelectorAll(`[data-col="${col}"]`).forEach((x) => x.classList.toggle('sj-survol', oui));
}

function bouger(e) {
  const g = glisse;
  if (!g) return;
  if (!g.actif) {
    if (Math.hypot(e.clientX - g.x0, e.clientY - g.y0) < 6) return;
    const r = g.carte.getBoundingClientRect();
    g.actif = true;
    g.fantome = g.carte.cloneNode(true);
    g.fantome.removeAttribute('data-sujet');
    g.fantome.classList.add('sj-fantome');
    Object.assign(g.fantome.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px` });
    document.body.append(g.fantome);
    g.carte.classList.add('sj-glisse');
    document.body.classList.add('sj-glissement');
  }
  e.preventDefault();
  g.fantome.style.transform = `translate(${e.clientX - g.x0}px, ${e.clientY - g.y0}px)`;
  const sous = document.elementFromPoint(e.clientX, e.clientY)?.closest('.sj-racine [data-col]');
  const cible = sous?.dataset.col || null;
  if (cible !== g.cible) { marquer(g.cible, false); marquer(cible, true); g.cible = cible; }
}

function nettoyer() {
  document.removeEventListener('pointermove', bouger);
  document.removeEventListener('pointerup', finir);
  document.removeEventListener('pointercancel', nettoyer);
  const g = glisse;
  glisse = null;
  if (!g?.actif) return null;
  g.fantome.remove();
  g.carte.classList.remove('sj-glisse');
  document.body.classList.remove('sj-glissement');
  marquer(g.cible, false);
  finGlisse = Date.now();
  return g;
}

function finir() {
  const g = nettoyer();
  if (g?.cible) deplacer(g.s.id, g.cible);
}

// --- tableau -------------------------------------------------------------------------------------------------------------
function selectDeplacer(s) {
  const col = colonneDe(s);
  return h('select', {
    class: 'sj-deplacer', 'data-id': `sj-deplacer-${s.id}`, 'aria-label': t('sujets.deplacer_vers'),
    onclick: (e) => e.stopPropagation(), onkeydown: (e) => e.stopPropagation(),
    onchange: (e) => { const v = e.target.value; e.target.value = ''; if (v) deplacer(s.id, v); },
  }, h('option', { value: '', selected: true }, t('sujets.deplacer_vers')),
  COLONNES.filter((c) => c !== col).map((c) => h('option', { value: c }, t(LIB[c]))));
}

function elCarte(s) {
  const dernier = s.echanges.at(-1), av = s.avancement;
  const etat = s.demande ? t('sujets.demande', { colonne: t(LIB[s.demande]) }) : s.attend_manager ? t('sujets.transmis') : '';
  const carte = h('article', {
    class: `sj-carte${s.demande ? ' sj-en-demande' : ''}`, 'data-sujet': s.id, tabindex: '0',
    onclick: (e) => { if (Date.now() - finGlisse > 300 && !e.target.closest('select')) ouvrirSujet(s.id); },
    onkeydown: (e) => { if ((e.key === 'Enter' || e.key === ' ') && e.target === carte) { e.preventDefault(); ouvrirSujet(s.id); } },
    onpointerdown: (e) => debutGlisser(e, s, carte),
  },
  h('div', { class: 'sj-carte-tete' },
    h('h3', { class: 'sj-carte-titre' }, s.titre),
    h('span', { class: 'sj-poignee', title: t('sujets.glisser'), 'aria-hidden': 'true' }, '⠿')),
  dernier ? h('p', { class: 'sj-dernier' }, h('span', { class: 'sj-auteur' }, `${auteur(dernier.de)} · `), dernier.texte) : null,
  h('div', { class: 'sj-pied' },
    s.origine === 'manager' ? h('span', { class: 'sj-origine', title: t('sujets.propose_titre') }, t('sujets.propose')) : null,
    av.total ? h('span', { class: 'sj-avancement', title: t('sujets.avancement_titre') }, t('sujets.avancement', { faites: av.faites, total: av.total })) : null,
    etat ? h('span', { class: 'sj-etat' }, etat) : null,
    selectDeplacer(s)));
  return carte;
}

function montrer(col) {
  if (grille) grille.scrollTo({ left: COLONNES.indexOf(col) * grille.clientWidth, behavior: 'smooth' }); // une colonne = une largeur d'écran
  onglets?.querySelectorAll('[role="tab"]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.col === col)));
}

function suivreDefilement() {
  if (!grille.clientWidth) return;
  const i = Math.min(COLONNES.length - 1, Math.round(grille.scrollLeft / grille.clientWidth));
  const tab = onglets.children[i];
  if (tab.getAttribute('aria-selected') === 'true') return;
  onglets.querySelectorAll('[role="tab"]').forEach((b, j) => b.setAttribute('aria-selected', String(i === j)));
  onglets.scrollTo({ left: tab.offsetLeft - 12, behavior: 'smooth' }); // l'onglet courant reste visible
}

function cadre() {
  const zone = h('textarea', { id: 'sj-saisie', rows: '1', placeholder: t('sujets.nouvelle_aide'), 'aria-label': t('sujets.nouvelle') });
  zone.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); creer(zone); } });
  onglets = h('div', { class: 'sj-onglets', role: 'tablist', 'aria-label': t('sujets.titre') }, COLONNES.map((c, i) => h('button', {
    type: 'button', role: 'tab', class: 'sj-onglet', 'data-col': c, 'aria-selected': String(i === 0), onclick: () => montrer(c),
  }, t(LIB[c]), h('span', { class: 'sj-n' }, '0'))));
  grille = h('div', { class: 'sj-grille', onscroll: suivreDefilement }, COLONNES.map((c) => h('section', { class: 'sj-col', 'data-col': c, 'aria-labelledby': `sj-col-${c}` },
    h('header', { class: 'sj-col-tete' }, h('h2', { id: `sj-col-${c}` }, t(LIB[c])), h('span', { class: 'sj-n' }, '0')),
    h('div', { class: 'sj-liste' }))));
  racine = h('div', { class: 'sj-racine', 'data-id': 'sujets-tableau' },
    h('header', { class: 'sj-barre' },
      h('h1', null, t('sujets.titre'))),
    onglets, grille,
    h('form', { class: 'sj-nouvelle', 'data-id': 'sj-nouvelle', onsubmit: (e) => { e.preventDefault(); creer(zone); } },
      zone, h('button', { type: 'submit', class: 'btn primaire' }, t('sujets.envoyer'))));
  remplacer(conteneur, racine);
}

function rendre() {
  if (!racine || !donnees) return;
  for (const c of COLONNES) {
    const liste = donnees.sujets.filter((s) => colonneDe(s) === c);
    racine.querySelectorAll(`[data-col="${c}"] .sj-n`).forEach((n) => { n.textContent = String(liste.length); });
    const plus = c === 'fait' && (tout || donnees.fait_masques) ? h('button', {
      type: 'button', class: 'sj-plus', 'data-id': 'sj-voir-plus', onclick: () => { tout = !tout; rafraichirSujets(); },
    }, tout ? t('sujets.voir_moins') : t('sujets.voir_plus', { n: donnees.fait_masques })) : null;
    remplacer(grille.querySelector(`.sj-col[data-col="${c}"] .sj-liste`),
      liste.length ? liste.map(elCarte) : h('p', { class: 'sj-vide' }, t(c === 'a_faire' ? 'sujets.vide_a_faire' : 'sujets.vide')), plus);
  }
}

// Renommer, fusionner, écarter : un message au Manager, qui exécute (INV-SUJETS-4) ; le titre neuf est le texte saisi.
function selectGeste(s, zone) {
  return h('select', {
    class: 'sj-deplacer sj-geste', 'data-id': `sj-geste-${s.id}`, 'aria-label': t('sujets.geste'),
    onchange: async (e) => {
      const [geste, avec = ''] = e.target.value.split(':');
      e.target.value = '';
      const texte = zone.value.trim();
      if (!geste || envoi) return;
      if (geste === 'renommer' && !texte) { erreur(t('sujets.renommer_aide')); zone.focus(); return; }
      envoi = true;
      try {
        remplacerSujet(await post(`/sujets/${encodeURIComponent(s.id)}/geste`, { geste, texte: geste === 'renommer' ? texte : '', avec }));
        if (geste === 'renommer') zone.value = '';
      } catch (err) { erreur(err.message); } finally { envoi = false; }
    },
  }, h('option', { value: '', selected: true }, t('sujets.geste')),
  h('option', { value: 'renommer' }, t('sujets.renommer')),
  donnees.sujets.filter((x) => x.id !== s.id).map((x) => h('option', { value: `fusionner:${x.id}` }, t('sujets.fusionner_avec', { titre: x.titre }))),
  h('option', { value: 'ecarter' }, t('sujets.ecarter')));
}

// --- un sujet ouvert : son fil court et la saisie (= message au Manager) ---------------------------------------------------
function ouvrirSujet(id) {
  ouvert = id;
  if (!dialogue) {
    const zone = h('textarea', { id: 'sj-d-saisie', rows: '2', placeholder: t('sujets.ecrire_aide'), 'aria-label': t('sujets.ecrire') });
    const envoyer = async () => {
      const texte = zone.value.trim();
      if (!texte || envoi || !ouvert) return;
      envoi = true;
      try { remplacerSujet(await post(`/sujets/${encodeURIComponent(ouvert)}/message`, { texte })); zone.value = ''; } catch (e) { erreur(e.message); } finally { envoi = false; }
    };
    zone.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); envoyer(); } });
    dialogue = h('dialog', { class: 'sj-dialogue', 'data-id': 'sj-dialogue', 'aria-labelledby': 'sj-d-titre', onclose: () => { ouvert = null; } },
      h('header', { class: 'sj-d-tete' }, h('h2', { id: 'sj-d-titre' }), h('button', { type: 'button', class: 'sj-d-fermer', 'aria-label': t('sujets.fermer'), onclick: () => dialogue.close() }, '×')),
      h('p', { class: 'sj-d-meta' }),
      h('ol', { class: 'sj-d-fil', 'data-id': 'sj-d-fil', 'aria-live': 'polite' }),
      h('form', { class: 'sj-d-saisie', onsubmit: (e) => { e.preventDefault(); envoyer(); } },
        zone, h('button', { type: 'submit', class: 'btn primaire', 'data-id': 'sj-d-envoyer' }, t('sujets.envoyer'))),
      h('div', { class: 'sj-d-pied' }, h('span', { class: 'sj-d-deplacer' }),
        h('button', { type: 'button', class: 'btn sj-fil', onclick: () => { dialogue.close(); ouvrirVoletManager(); } }, t('sujets.fil_manager'))));
    dialogue.addEventListener('click', (e) => { if (e.target === dialogue) dialogue.close(); });
    document.body.append(dialogue);
  }
  majDialogue();
  if (!dialogue.open) dialogue.showModal();
  dialogue.querySelector('#sj-d-saisie').focus();
}

function majDialogue() {
  const s = ouvert && sujet(ouvert);
  if (!s || !dialogue) return;
  const av = s.avancement;
  dialogue.querySelector('#sj-d-titre').textContent = s.titre;
  dialogue.querySelector('.sj-d-meta').textContent = [t(LIB[colonneDe(s)]),
    av.total ? t('sujets.avancement', { faites: av.faites, total: av.total }) : '',
    s.origine === 'manager' ? t('sujets.propose') : ''].filter(Boolean).join(' · ');
  const fil = dialogue.querySelector('.sj-d-fil');
  remplacer(fil, s.echanges.map((e) => h('li', { class: `sj-echange sj-de-${e.de}` },
    h('div', { class: 'sj-echange-meta' }, h('b', null, auteur(e.de)), h('time', null, e.quand)),
    h('p', null, e.texte))));
  fil.scrollTop = fil.scrollHeight;
  remplacer(dialogue.querySelector('.sj-d-deplacer'), selectDeplacer(s), selectGeste(s, dialogue.querySelector('#sj-d-saisie')));
}

export async function rafraichirSujets() {
  if (!conteneur || (racine && !racine.isConnected)) return; // un autre écran occupe le volet
  try {
    donnees = await api(tout ? '/sujets?tout=true' : '/sujets');
    if (!racine) cadre();
    rendre();
    majDialogue();
    if (!synthese && !donnees.sujets.length) { // INV-SUJETS-4 : le serveur ne la lance qu'une fois, tableau vide
      synthese = true;
      post('/sujets/synthese', {}).catch((e) => erreur(e.message));
    }
  } catch (e) {
    erreur(e.message);
  }
}

export async function dessinerSujets(el) {
  conteneur = el;
  racine = null;
  await rafraichirSujets();
}
