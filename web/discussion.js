// Rôle : mode discussion (INV-DISCUSSION-1) — dès qu'une tâche est ouverte, la conversation occupe l'essentiel de l'écran :
// barre haute sur une rangée (les autres boutons dans « Menu »), arbre replié en un rail à intercalaire, notes derrière un
// intercalaire à droite. Rien n'est supprimé : tout reste à un geste (survol, clic, Alt+T / Alt+N / Alt+M / Alt+D).
// Frontières : DOM, localStorage et PUT /api/interface (marque « vu ») ; la mise en page est dans discussion.css (classes `discussion`, `rail`, `apercu`
// posées ici) ; les notes se replient par notes_tache.js, qui écoute l'événement `gb-disposition`.
// Choix mémorisés dans `gb.disposition` (navigateur) ; bandeau de premier usage vu une fois par poste (serveur, INV-DISCUSSION-2) ; au téléphone (≤ 480 px) rien ne change.
import { S, on } from './store.js';
import { $ } from './dom.js';
import { t } from './langues.js';
import { intention } from './deroulant.js';
import { charger } from './paresseux.js';

const CLE = 'gb.disposition';
export const VU = 'gb.disposition-vu';
const lire = () => { try { return { tout: false, arbre: false, ...JSON.parse(localStorage.getItem(CLE)) }; } catch { return { tout: false, arbre: false }; } };
let D = lire();
export const disposition = () => D;
const ecrire = () => { try { localStorage.setItem(CLE, JSON.stringify(D)); } catch { /* stockage indisponible : le choix vaut pour la séance */ } };
const etroit = matchMedia('(max-width: 480px)');
const actif = () => !!S.selection && !D.tout && !etroit.matches;
// Barre haute d'une rangée sur TOUS les écrans (accueil compris, 26/11) : seule « Tout afficher » rend les trois rangées.
const fine = () => !D.tout && !etroit.matches;

function menu(ouvert) {
  $('#b-menu').classList.toggle('ouvert', ouvert);
  $('#btn-menu').setAttribute('aria-expanded', String(ouvert));
}

// INV-DISCUSSION-2 : vu une fois par poste — mémoire du serveur (`[interface] vus`), pas seulement de ce navigateur.
function tipSeen() {
  try { return !!S.interface?.vus?.includes('discussion') || localStorage.getItem(VU) === '1'; } catch { return true; /* stockage indisponible : pas de bandeau */ }
}

function appliquer() {
  const on_ = actif(), corps = document.body.classList, nav = $('#volet-gauche');
  const fin = fine();
  corps.toggle('discussion', on_);
  corps.toggle('barre-fine', fin);
  corps.toggle('tache-ouverte', !!S.selection && !etroit.matches);
  corps.toggle('arbre-epingle', on_ && D.arbre);
  nav.classList.toggle('rail', on_ && !D.arbre);
  if (!on_ || D.arbre) nav.classList.remove('apercu');
  $('#rail-arbre').setAttribute('aria-expanded', String(!on_ || D.arbre || nav.classList.contains('apercu')));
  // « En cours » devient une pastille de la rangée haute ; hors discussion, il retrouve sa rangée.
  const travaux = $('#btn-travaux'), zone = travaux.parentElement; // la pastille voyage avec son déroulant (INV-DEROULANT-1)
  if (fin) $('#btn-nouvelle').before(zone); else if (zone.parentElement.classList.contains('b-haut')) document.querySelector('.b-bas').prepend(zone);
  travaux.classList.toggle('btn-compte', fin);
  const bascule = $('#btn-disposition');
  bascule.setAttribute('aria-pressed', String(D.tout));
  bascule.firstElementChild.textContent = t(D.tout ? 'index.mode_discussion' : 'index.tout_afficher');
  if (!fin) menu(false);
  if (on_ && !tipSeen()) charger('discussion-tip').then((m) => m.showTip()).catch(() => { /* hors ligne : il se montrera une autre fois */ });
}

function changer(partie) {
  const bascule = 'tout' in partie && partie.tout !== D.tout;
  D = { ...D, ...partie };
  ecrire();
  appliquer();
  if (bascule) document.dispatchEvent(new CustomEvent('gb-disposition', { detail: D })); // seul un changement de mode touche aux notes
}
const epingler = (v = !D.arbre) => { changer({ arbre: v }); $('#volet-gauche').classList.remove('apercu'); };
const toutAfficher = () => changer({ tout: !D.tout });
// Les notes sont repliées par défaut tant que la disposition n'est pas « tout afficher » (lu par notes_tache.js) ; au téléphone elles le
// sont toujours par défaut : le fil et la saisie gardent l'écran, les notes s'ouvrent d'un toucher (INV-REACTIVITE-1).
export const notesRepliees = () => etroit.matches || !D.tout;

export function initDiscussion() {
  const nav = $('#volet-gauche'), zone = document.querySelector('.b-menu-zone');
  $('#btn-menu').addEventListener('click', () => menu(!$('#b-menu').classList.contains('ouvert')));
  // INV-DEROULANT-1 : mêmes délais que tout déroulant ; un aperçu « À moi » ouvert garde le menu (il rétrécit sous le pointeur quand il se redessine)
  intention([zone], () => menu(true), () => { if (!zone.querySelector('.a-moi .panneau:not([hidden])')) menu(false); }, actif);
  // INV-BARRE-1 : une pastille rangée dans le menu ouvre son panneau (le menu reste ouvert) ; tout geste qui change de vue (« Tout voir »,
  // ligne d'aperçu, entrée sans panneau) le referme.
  $('#b-menu').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (b && b.id !== 'btn-menu' && (!b.closest('.panneau') ? !b.hasAttribute('aria-haspopup') && !b.matches('[aria-controls^="panneau-"]')
      : b.matches('.der-tout, .apercu-liste > li > button:not([data-id^="valider-"])'))) menu(false);
  });
  // composedPath : une ligne d'aperçu redessinée par son propre clic n'est plus dans le DOM, le menu ne doit pas s'y croire « dehors »
  document.addEventListener('click', (e) => { if (!e.composedPath().includes(zone)) menu(false); });
  $('#btn-disposition').addEventListener('click', toutAfficher);
  $('#rail-arbre').addEventListener('click', () => { if (actif()) epingler(); });
  intention([nav], () => nav.classList.add('apercu'), () => nav.classList.remove('apercu'), () => nav.classList.contains('rail'));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { menu(false); nav.classList.remove('apercu'); }
    if (!e.altKey || e.ctrlKey || e.metaKey || etroit.matches) return;
    const k = e.key.toLowerCase(), notes = document.querySelector('.volet-t-notes .p-replier');
    if (k === 't' && actif()) epingler(); else if (k === 'n' && notes) notes.click(); else if (k === 'm' && actif()) menu(!$('#b-menu').classList.contains('ouvert')); else if (k === 'd' && S.selection) toutAfficher(); else return;
    e.preventDefault();
  });
  on('selection', appliquer);
  etroit.addEventListener('change', appliquer);
  appliquer();
}
