// Rôle : menu de statut ouvert sur la pastille d'une ligne (arbre, cascade), chargé au premier geste (INV-REACTIVITE-1) — choix, écriture,
// refus affiché sur la ligne, annulation du dernier changement.
// Frontières : appelé par statut.js (rendreChangeable) ; choix et route d'écriture viennent de statut.js, la ligne se met à jour par 'recharger'.
import { h, libelleStatut, cleHuit } from './dom.js';
import { emit, erreur } from './store.js';
import { t } from './langues.js';
import { groupesStatut, ecrireStatut } from './statut.js';

// --- annulation : un seul bandeau à la fois, quelques secondes ---
let bandeau = null, minuteur = 0;
function fermerBandeau() { clearTimeout(minuteur); bandeau?.remove(); bandeau = null; }
function proposerAnnulation(n, avant, apres) {
  fermerBandeau();
  const annuler = h('button', { type: 'button', class: 'btn petit', onclick: async () => {
    fermerBandeau();
    try { await ecrireStatut(n.id, avant); emit('recharger'); } catch (e) { if (!e.annule) erreur(e.message); }
  } }, t('statut.annuler'));
  bandeau = h('div', { class: 'annul-statut', role: 'status' },
    h('span', null, t('statut.change', { titre: n.titre, avant: libelleStatut(avant), apres: libelleStatut(apres) })), annuler);
  document.body.append(bandeau);
  minuteur = setTimeout(fermerBandeau, 8000);
}

// --- menu sur la pastille ---
let ouvert = null; // { menu, declencheur }
function fermerMenu(rendreFocus = true) {
  if (!ouvert) return;
  const { menu, declencheur, cle } = ouvert;
  ouvert = null;
  menu.remove();
  document.removeEventListener('pointerdown', surExterieur, true);
  if (rendreFocus) setTimeout(() => (declencheur.isConnected ? declencheur : document.querySelector(`[data-cle="${CSS.escape(cle || '')}"] .st-chg`))?.focus({ preventScroll: true }), 0);
}
function surExterieur(e) { if (ouvert && !ouvert.menu.contains(e.target) && !ouvert.declencheur.contains(e.target)) fermerMenu(false); }

function refuser(declencheur, message) {
  const ligne = declencheur.closest('[data-cle]');
  if (!ligne) { erreur(message); return; }
  ligne.querySelector('.st-refus')?.remove();
  const el = h('span', { class: 'st-refus', role: 'alert' }, message);
  declencheur.after(el);
  setTimeout(() => el.remove(), 7000);
}

async function choisir(n, declencheur, statut) {
  fermerMenu();
  const avant = cleHuit(n);
  if (statut === avant) return;
  try {
    await ecrireStatut(n.id, statut);
    emit('recharger');
    // L'arbre se redessine (relecture différée) : la pastille d'origine disparaît ; le focus revient à celle de la même ligne.
    const cle = declencheur.closest('[data-cle]')?.dataset.cle;
    if (cle) setTimeout(() => { if (document.activeElement === document.body || !document.activeElement) document.querySelector(`[data-cle="${CSS.escape(cle)}"] .st-chg`)?.focus({ preventScroll: true }); }, 900);
    proposerAnnulation(n, avant, statut);
  } catch (e) { if (!e.annule) refuser(declencheur, e.message); }
}

function ouvrirMenu(n, declencheur) {
  fermerMenu(false);
  const items = [];
  const menu = h('div', { class: 'menu-statut', role: 'menu', 'aria-label': t('statut.menu_label', { titre: n.titre }) },
    groupesStatut(cleHuit(n)).map((g) => h('div', { role: 'group', 'aria-label': g.titre || t('statut.actuel') },
      g.titre ? h('div', { class: 'ms-titre', 'aria-hidden': 'true' }, g.titre) : null,
      g.statuts.map((s) => {
        const b = h('button', { type: 'button', role: 'menuitemradio', class: `ms-item st-${s}`, 'aria-checked': String(s === cleHuit(n)), tabindex: '-1',
          onclick: (e) => { e.stopPropagation(); choisir(n, declencheur, s); } },
        h('span', { class: `pastille st-${s}`, 'aria-hidden': 'true' }), libelleStatut(s));
        items.push(b);
        return b;
      }))));
  menu.addEventListener('keydown', (e) => {
    const i = items.indexOf(document.activeElement);
    const aller = (j) => { e.preventDefault(); items[(j + items.length) % items.length].focus(); };
    if (e.key === 'ArrowDown') aller(i + 1);
    else if (e.key === 'ArrowUp') aller(i - 1);
    else if (e.key === 'Home') aller(0);
    else if (e.key === 'End') aller(-1);
    else if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); fermerMenu(); }
    else if (e.key === 'Enter' || e.key === ' ') e.stopPropagation(); // le bouton actif réagit au clic synthétique
  });
  document.body.append(menu);
  const r = declencheur.getBoundingClientRect();
  menu.style.left = `${Math.max(4, Math.min(r.left, innerWidth - menu.offsetWidth - 4))}px`;
  menu.style.top = `${r.bottom + menu.offsetHeight + 8 > innerHeight ? Math.max(4, r.top - menu.offsetHeight - 2) : r.bottom + 2}px`;
  ouvert = { menu, declencheur, cle: declencheur.closest('[data-cle]')?.dataset.cle };
  document.addEventListener('pointerdown', surExterieur, true);
  (items.find((b) => b.getAttribute('aria-checked') === 'true') || items[0]).focus();
}

/** Ouvre le menu de la pastille, ou le referme s'il est déjà ouvert sur elle. */
export function toggleMenu(n, el) {
  // Arbre redessiné pendant le premier chargement : la pastille de la même ligne remplace celle du clic.
  const pill = el.isConnected ? el : document.querySelector(`[data-cle="tache:${CSS.escape(n.id)}"] .st-chg`);
  if (!pill) return;
  if (ouvert?.declencheur === pill) fermerMenu(); else ouvrirMenu(n, pill);
}
