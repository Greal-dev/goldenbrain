// Rôle : volet « manager » à droite — le fil de l'assistant, lu et écrit ici comme sur Telegram (INV-MANAGER-1).
// Frontières : aucune logique de tri ni de geste ici : le serveur (manager.py) soumet, applique et journalise ;
// ce module affiche le fil, envoie le texte tapé et le bouton pressé. INV-WEB-1 : tout texte passe par h() ou rendreMd.
// Sobriété : rien n'est chargé tant que le volet est fermé ; ensuite, seuls les événements « manager » et le tour de
// la tâche de l'assistant le rafraîchissent (aucun sondage).
import { t } from './langues.js';
import { h, $, heure, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { rendreMd } from './md.js';
import { simple, palier } from './interface.js';
import { chargerHarnais, listeHarnais, selecteurMoteur } from './moteur.js';
import { dessinerPourFinir } from './pour_finir.js';

const CLE = 'orch.manager', CLE_L = 'orch.manager.largeur', PAS = 40; // INV-MANAGER-3
let bornes = [0, 0], el = null, fil = null, charge = false, envoi = false, enCharge = false, perime = false, epoque = 0;

// INV-MANAGER-4 : l'onglet du volet gauche et le bouton de secours de l'en-tête ne sont qu'un seul geste, au même état.
const boutons = () => document.querySelectorAll('[data-manager-bouton]');
export const ouvertManager = () => localStorage.getItem(CLE) === '1';

export function initManager() {
  el = $('#volet-manager');
  if (!el) return;
  boutons().forEach((b) => b.addEventListener('click', () => basculer(!ouvertManager())));
  window.addEventListener('resize', () => ajuster());
  basculer(palier() === 'chat' || ouvertManager());
}

export function ouvrirManager(focus = true) {
  if (!el) initManager();
  if (!el) return;
  if (el.hidden) basculer(true);
  else if (!charge) { dessinerCadre(); charger(); }
  if (focus) $('#mgr-saisie')?.focus({ preventScroll: true });
}

function basculer(ouvrir) {
  localStorage.setItem(CLE, ouvrir ? '1' : '0');
  document.body.classList.toggle('manager-ouvert', ouvrir);
  boutons().forEach((b) => b.setAttribute('aria-pressed', String(ouvrir)));
  el.hidden = !ouvrir;
  if (ouvrir && !charge) { dessinerCadre(); charger(); }
  ajuster();
  if (ouvrir) $('#mgr-saisie')?.focus({ preventScroll: true });
}

function dessinerCadre() {
  if ($('#mgr-saisie')) return; // INV-MANAGER-1 : un second redessin pendant la lecture du fil effacerait le texte en cours de frappe
  const zone = h('textarea', { id: 'mgr-saisie', rows: '2', placeholder: t('manager.saisie'), 'aria-label': t('manager.saisie') });
  zone.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); envoyer(zone); } });
  remplacer(el, poignee(),
    h('header', { class: 'mgr-tete' },
      h('button', { type: 'button', class: 'btn mgr-retour', onclick: () => basculer(false) }, t('manager.retour')),
      h('b', null, t('manager.titre')),
      h('span', { class: 'mgr-tg', id: 'mgr-tg', hidden: '' }, t('manager.telegram')),
      h('button', { type: 'button', class: 'mgr-fermer', title: t('manager.fermer'), 'aria-label': t('manager.fermer'), onclick: () => basculer(false) }, '×')),
    h('div', { class: 'mgr-moteur', id: 'mgr-moteur' }),
    h('section', { class: 'mgr-finir', id: 'mgr-finir', hidden: '', 'aria-label': t('pour_finir.titre'), onclick: lienTache }),
    h('div', { class: 'mgr-fil', id: 'mgr-fil', role: 'log', 'aria-live': 'polite', onclick: lienTache }),
    h('form', { class: 'mgr-saisie', onsubmit: (e) => { e.preventDefault(); envoyer(zone); } },
      zone, h('button', { type: 'submit', class: 'btn primaire' }, t('manager.envoyer'))));
}

// Largeur réglable (INV-MANAGER-3) : minimum = largeur par défaut de la mise en page, maximum = 70 % de la fenêtre ;
// la variable `--l-manager` n'est posée que pour une largeur choisie, la mise en page par défaut reste celle du CSS.
function ajuster(px = Number(localStorage.getItem(CLE_L)) || 0) {
  if (!el || el.hidden) return;
  document.body.style.removeProperty('--l-manager');
  const min = Math.round(el.getBoundingClientRect().width);
  bornes = [min, Math.max(min, Math.floor(window.innerWidth * 0.7))];
  poser(px ? Math.min(bornes[1], Math.max(bornes[0], px)) : min, Boolean(px));
}

function poser(largeur, memoire = true) {
  if (memoire) document.body.style.setProperty('--l-manager', `${largeur}px`);
  const p = $('.mgr-poignee', el);
  if (!p) return;
  p.setAttribute('aria-valuenow', String(largeur));
  p.setAttribute('aria-valuemin', String(bornes[0]));
  p.setAttribute('aria-valuemax', String(bornes[1]));
}

function poignee() {
  const p = h('div', { class: 'mgr-poignee', role: 'separator', 'aria-orientation': 'vertical', tabindex: '0', 'aria-label': t('manager.largeur'), title: t('manager.largeur') });
  const choisir = (px) => {
    const v = Math.min(bornes[1], Math.max(bornes[0], Math.round(px)));
    poser(v);
    localStorage.setItem(CLE_L, String(v));
  };
  p.addEventListener('pointerdown', (e) => {
    ajuster();
    p.setPointerCapture(e.pointerId);
    p.classList.add('glisse');
    e.preventDefault();
  });
  p.addEventListener('pointermove', (e) => { if (p.classList.contains('glisse')) choisir(window.innerWidth - e.clientX); });
  const fin = () => p.classList.remove('glisse');
  p.addEventListener('pointerup', fin);
  p.addEventListener('pointercancel', fin);
  p.addEventListener('keydown', (e) => {
    const sens = e.key === 'ArrowLeft' ? 1 : e.key === 'ArrowRight' ? -1 : 0;
    if (!sens) return;
    e.preventDefault();
    ajuster();
    choisir((Number(p.getAttribute('aria-valuenow')) || bornes[0]) + sens * PAS);
  });
  p.addEventListener('dblclick', () => { localStorage.removeItem(CLE_L); ajuster(0); });
  return p;
}

// Téléphone : le volet couvre l'écran, il se referme pour laisser voir la tâche ouverte par ponts.js.
function lienTache(e) {
  if (e.target.closest?.('a.lien-tache') && window.matchMedia('(max-width: 480px)').matches) basculer(false);
}

// Un événement arrivé pendant la lecture du fil peut lui être postérieur : on relit alors (course vue sous charge).
async function charger() {
  if (enCharge) { perime = true; return; }
  enCharge = true; perime = false;
  const depart = epoque;
  try {
    const [lu] = await Promise.all([api('/manager'), listeHarnais().length ? null : chargerHarnais().catch(() => [])]);
    // Un moteur changé pendant la lecture la rend périmée : ne pas écraser le fil plus récent, relire.
    if (depart !== epoque && charge) perime = true;
    else { fil = lu; charge = true; dessinerMoteur(); dessinerFil(); dessinerPourFinir($('#mgr-finir')); }
  } catch (e) { erreur(e.message); }
  enCharge = false;
  if (perime) charger();
}

// Ouverture ou reconnexion SSE, redémarrage du serveur : le fil se relit, s'il a déjà été chargé ou se charge (la lecture en cours peut être antérieure).
export function rechargerManager() { if (charge || enCharge) charger(); }

// Redessiné seulement si son état change : un fil qui se relit (réponse de l'assistant, fin de tour) ne doit pas
// détacher le sélecteur pendant une saisie en cours (« Autre… » ouvert, modèle à moitié tapé).
let signatureMoteur = '';
let baseMoteur = '';
function dessinerMoteur() {
  const zone = $('#mgr-moteur');
  if (!zone || !fil) return;
  const signature = JSON.stringify([fil.auto, fil.harnais, fil.modele, fil.effectif, fil.en_cours, listeHarnais().length]);
  if (signature === signatureMoteur && zone.firstChild) return;
  signatureMoteur = signature;
  // Une saisie « Autre » ouverte survit au seul passage en/hors tour : on ne reconstruit pas le sélecteur,
  // on met à jour l'état désactivé (sinon le choix et le texte tapé disparaissent au tour_debut/tour_fin).
  const base = JSON.stringify([fil.auto, fil.harnais, fil.modele, listeHarnais().length]);
  const affiche = zone.querySelector('.mgr-auto-actif')?.textContent || '';
  const attendu = fil.auto && fil.effectif ? fil.effectif : '';
  if (base === baseMoteur && affiche === attendu && zone.querySelector('.moteur input:not([hidden])')) {
    const encours = Boolean(fil.en_cours);
    zone.querySelectorAll('#mgr-auto, .moteur select, .moteur input').forEach((x) => { x.disabled = encours; });
    zone.querySelector('.mgr-moteur-barre').title = encours ? t('manager.moteur_en_cours') : '';
    return;
  }
  baseMoteur = base;
  const auto = Boolean(fil.auto);
  const btnAuto = h('button', {
    type: 'button', id: 'mgr-auto', class: `btn petit${auto ? ' primaire' : ''}`,
    'aria-pressed': String(auto), title: t('manager.auto_titre'),
    onclick: () => changerMoteur('', '', true),
  }, t('manager.auto'));
  const actif = auto && fil.effectif
    ? h('span', { class: 'mgr-auto-actif', title: t('manager.auto_actif_titre') }, fil.effectif)
    : null;
  const sel = selecteurMoteur(fil.harnais || '', fil.modele || '', (h_, m_) => changerMoteur(h_, m_, !h_ && !m_), true);
  const bloc = h('div', { class: 'mgr-moteur-barre' }, btnAuto, actif, sel);
  if (fil.en_cours) {
    bloc.title = t('manager.moteur_en_cours');
    btnAuto.disabled = true;
    sel.querySelectorAll('select, input').forEach((x) => { x.disabled = true; });
  }
  remplacer(zone, bloc);
}

async function changerMoteur(harnais, modele, auto = false) {
  try {
    fil = await post('/manager/moteur', auto ? { auto: true } : { harnais, modele });
    epoque++;
    dessinerMoteur();
    dessinerFil();
  } catch (e) {
    erreur(e.message);
    signatureMoteur = ''; // choix refusé : le sélecteur revient à l'état réel
    dessinerMoteur();
  }
}

function dessinerFil() {
  const zone = $('#mgr-fil');
  if (!zone || !fil) return;
  // Ne défiler en bas que si le lecteur y était déjà (ou au premier dessin) : on ne l'arrache pas à sa lecture.
  const enBas = !zone.firstChild || zone.scrollHeight - zone.scrollTop - zone.clientHeight < 40;
  $('#mgr-tg').hidden = !fil.telegram;
  remplacer(zone, fil.messages.length ? null : h('p', { class: 'mgr-aide' }, t(simple() ? 'manager.aide_simple' : 'manager.aide')),
    ...fil.messages.map(elMessage),
    fil.en_cours ? h('p', { class: 'mgr-reflechit' }, h('span', { class: 'tourne', 'aria-hidden': 'true' }), t('manager.reflechit')) : null);
  if (enBas) zone.scrollTop = zone.scrollHeight;
}

function elMessage(m) {
  const moi = m.de === 'vous';
  const actifs = !m.issue && (m.boutons || []).length;
  return h('article', { class: `msg ${moi ? 'user' : 'agent'}`, 'data-n': String(m.n) },
    h('header', null, h('b', null, moi ? t('manager.vous') : t('manager.manager')), m.quand ? h('time', null, heure(m.quand)) : null,
      elCanal(m.canal)),
    rendreMd(h('div', { class: 'md' }), m.texte || ''),
    actifs ? h('div', { class: 'mgr-boutons' }, ...m.boutons.map((b) =>
      h('button', { type: 'button', class: `btn${b.data === 'confirmer' ? ' primaire' : ''}`, onclick: (e) => trancher(m.n, b.data, e.currentTarget) }, b.texte))) : null,
    m.issue ? h('p', { class: 'mgr-issue' }, m.issue) : null);
}

// INV-MANAGER-2 : canal d'origine de chaque message, en petite icône (libellé au survol et pour les lecteurs d'écran).
const ICONES = { telegram: '✈︎', volet: '⌨︎', systeme: '⚙︎' };
const LIBELLES = { telegram: 'manager.via_telegram', volet: 'manager.via_volet', systeme: 'manager.via_systeme' };
function elCanal(canal) {
  if (!ICONES[canal]) return null;
  const libelle = t(LIBELLES[canal]);
  return h('span', { class: `mgr-canal mgr-canal-${canal}`, title: libelle, 'aria-label': libelle, role: 'img' }, ICONES[canal]);
}

async function envoyer(zone) {
  const texte = zone.value.trim();
  if (!texte || envoi) return;
  envoi = true;
  try { await post('/manager/message', { texte }); zone.value = ''; } catch (e) { erreur(e.message); } finally { envoi = false; }
}

async function trancher(n, choix, bouton) {
  bouton.closest('.mgr-boutons')?.querySelectorAll('button').forEach((b) => { b.disabled = true; });
  try { await post('/manager/bouton', { n, choix }); } catch (e) { erreur(e.message); charger(); }
}

// SSE « manager » : un message ajouté ou tranché (de ce canal comme de Telegram), ou moteur changé.
export function evtManager(e) {
  if (e.moteur) {
    if (enCharge) { perime = true; return; }
    if (!charge || !fil) return;
    Object.assign(fil, {
      auto: Boolean(e.moteur.auto),
      harnais: e.moteur.harnais || '',
      modele: e.moteur.modele || '',
      effectif: e.moteur.effectif || '',
    });
    dessinerMoteur();
    return;
  }
  if (!e.message) return;
  if (enCharge) { perime = true; return; }
  if (!charge) return;
  if (!fil.tache) { charger(); return; } // premier message : la tâche de l'assistant vient d'être créée
  const i = fil.messages.findIndex((m) => m.n === e.message.n);
  if (i >= 0) fil.messages[i] = e.message; else fil.messages.push(e.message);
  fil.messages = fil.messages.slice(-200); // le serveur plafonne aussi à 200
  dessinerFil();
}

// Tour de l'assistant qui commence ou finit : la ligne « réfléchit », le sélecteur et le moteur effectif suivent.
export function evtTourManager(e) {
  if (enCharge) { perime = true; return; }
  if (!charge || !fil.tache || e.tache !== fil.tache) return;
  fil.en_cours = e.type === 'tour_debut';
  dessinerMoteur();
  dessinerFil();
  if (e.type === 'tour_fin') charger();
}
