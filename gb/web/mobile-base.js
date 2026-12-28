// Briques de la coquille mobile : icônes, lignes, feuilles, adresses, brouillons.
import { store, h as brut, md, patch, recall, remember, enc, statusInfo } from './core.js';

// ---------- DOM ----------
// Espaces insécables : milliers, unités, ponctuation double.
const typo = (t) => t.replace(/(\d) (?=\d{3}(?!\d))/g, '$1\u202f').replace(/ (?=[€?!:;»])/g, '\u00a0').replace(/« /g, '«\u00a0');
export const h = (tag, props, ...kids) =>
  brut(tag, props, ...kids.flat(Infinity).map((k) => (typeof k === 'string' ? typo(k) : k)));
// Markdown sûr, avec la même typographie hors du code et des chemins.
export function redige(source, balise = 'div', cls = 'md') {
  const el = brut(balise, { class: cls, html: md(source) });
  const marche = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  while (marche.nextNode()) if (!marche.currentNode.parentElement.closest('code,pre,a,[data-ref]')) marche.currentNode.data = typo(marche.currentNode.data);
  return el;
}
export const $ = (id) => document.getElementById(id);

const TRACES = {
  menu: 'M4 8h16M4 15h10', retour: 'M15 5l-7 7 7 7', plus: 'M12 5v14M5 12h14',
  micro: 'M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21',
  envoi: 'M12 19V5M6 11l6-6 6 6', stop: 'M6.5 6.5h11v11h-11z', chev: 'M9 6l6 6-6 6',
  fiche: 'M6 3h12v18H6zM9.5 8h5M9.5 12h5M9.5 16h3', parler: 'M4 5h16v11H10l-4 4v-4H4z', main: 'M5 12.5l4 4L19 7M4 21h16',
  dossier: 'M3 6h7l2 2h9v11H3z', fichier: 'M6 3h8l4 4v14H6zM14 3v4h4',
  cherche: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5', reglage: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5',
  coche: 'M5 12.5l4.5 4.5L19 7.5', croix: 'M6 6l12 12M18 6L6 18', corbeille: 'M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5', copie: 'M9 9h11v11H9zM5 15H4V4h11v1',
  cadenas: 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3',
  photo: 'M4 7h4l1.5-2h5L16 7h4v12H4zM12 10a3 3 0 1 0 0 6 3 3 0 0 0 0-6z', ecran: 'M3 5h18v11H3zM9 20h6',
  joindre: 'M8 12l6-6a3 3 0 0 1 4.5 4.5l-8 8a5 5 0 0 1-7-7l7-7', jour: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  cloche: 'M6 17V11a6 6 0 0 1 12 0v6l1.5 1.5h-15zM10 21h4', fanion: 'M6 21V4h11l-2.5 4L17 12H6', boucle: 'M5 12a7 7 0 0 1 12-5l2 2M19 4v5h-5M19 12a7 7 0 0 1-12 5l-2-2M5 20v-5h5',
};
export function ic(nom) {
  const NS = 'http://www.w3.org/2000/svg';
  const s = document.createElementNS(NS, 'svg');
  const t = document.createElementNS(NS, 'path');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('aria-hidden', 'true');
  t.setAttribute('d', TRACES[nom]);
  s.append(t);
  return s;
}

export const rond = (nom, label, onclick, cls = '') =>
  h('button', { type: 'button', class: 'rond ' + cls, 'aria-label': label, onclick }, ic(nom));
export const btn = (texte, onclick, cls = '') => h('button', { type: 'button', class: 'btn ' + cls, onclick }, texte);
export const vide = (texte) => h('p', { class: 'vide' }, texte);

export function ligne(icone, nom, detail, onclick, fin = 'chev') {
  return h(onclick ? 'button' : 'div', { class: 'ligne', type: onclick && 'button', onclick },
    icone?.nodeType ? icone : ic(icone), h('span', {}, nom, detail && h('small', {}, detail)), fin && ic(fin));
}

const PHOTO = /\.(jpe?g|png|gif|webp|heic|svg)$/i;
export const icFichier = (nom) => (PHOTO.test(nom) ? 'photo' : 'fichier');

let bulleFin;
export function bulle(texte, echec = false) {
  $('bulle')?.remove();
  $('m').append(h('div', { id: 'bulle', class: echec && 'echec', role: echec ? 'alert' : 'status' }, texte));
  clearTimeout(bulleFin);
  bulleFin = setTimeout(() => $('bulle')?.remove(), echec ? 6000 : 2600);
}

// Geste dont l'échec se dit en une bulle ; ce que l'écran dit déjà reste muet.
export async function tenter(action) {
  try { await action(); return true; } catch (e) {
    if (!e.muet) bulle(e.message, true);
    return false;
  }
}

// Squelette au-delà de 300 ms, si rien n'est arrivé d'ici là.
export function patienter(zone) {
  setTimeout(() => {
    if (!zone.childElementCount) {
      zone.append(h('div', { class: 'squelette', role: 'status', 'aria-label': 'Lecture en cours' }, h('i'), h('i'), h('i')));
    }
  }, 300);
}

// ---------- Tâches ----------
export function etatTache(t) {
  const roles = store.etat?.roles || {};
  if (t.active) return ['cours', 'Au travail'];
  if (t.statut === roles.attente_utilisateur) return ['attente', 'Attend votre réponse'];
  if (t.statut === roles.termine) return ['fait', 'À valider'];
  if (t.statut === roles.valide) return ['clos', 'Validée'];
  return [t.statut === roles.lancement ? 'encours' : t.groupe === 'clos' ? 'clos' : '', t.libelle || statusInfo(t.statut).libelle];
}
export function point(t, parle = false) {
  const [cls, texte] = etatTache(t);
  return h('i', { class: 'point ' + cls, role: parle && 'img', 'aria-label': parle && texte });
}
export const aSuivre = (t) => t.groupe !== 'clos' || t.statut === store.etat?.roles?.termine;
export const nomNiveau = (chemin) => (chemin ? chemin.split('/').pop() : 'Direction générale');

const long = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'long' });
const longAn = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' });
export function jour(s) {
  const d = new Date(s?.length === 10 ? s + 'T12:00' : String(s).replace(' ', 'T'));
  if (isNaN(d)) return s || '';
  return (d.getFullYear() === new Date().getFullYear() ? long : longAn).format(d).replace(/^1 /, '1er ');
}
export function depuis(iso) {
  const min = Math.round((Date.now() - new Date(iso)) / 60000);
  if (isNaN(min)) return '';
  if (min < 1) return 'à l’instant';
  if (min < 60) return `il y a ${min} min`;
  if (min < 24 * 60) return `il y a ${Math.floor(min / 60)} h`;
  return jour(iso);
}
export function heure(iso) {
  const d = new Date(String(iso).replace(' ', 'T'));
  return isNaN(d) ? '' : `${d.getHours()}\u00a0h\u00a0${String(d.getMinutes()).padStart(2, '0')}`;
}
// Date en toutes lettres, puis l'heure quand elle est connue.
export const quand = (s) => (s.length > 10 ? `${jour(s)}, ${heure(s)}` : jour(s));
export function taille(o) {
  if (o === null || o === undefined) return '';
  if (o < 1024) return o + ' o';
  if (o < 1048576) return Math.round(o / 1024) + ' Ko';
  return (o / 1048576).toFixed(1).replace('.', ',') + ' Mo';
}
export const ligneTache = (t, detail) => ligne(point(t), t.titre,
  detail || [etatTache(t)[1], t.echeance && jour(t.echeance)].filter(Boolean).join(', '), () => aller('discuter', t.id));

// ---------- Adresses ----------
export function route() {
  const m = /^#\/([a-z-]*)\/?(.*)$/.exec(location.hash) || [];
  let arg = m[2] || '';
  try { arg = arg.split('/').map(decodeURIComponent).join('/'); } catch { /* adresse mal formée */ }
  return { nom: m[1] || 'accueil', arg };
}
export const adresse = (nom, arg) => (nom === 'accueil' ? '#/' : `#/${nom}${arg === undefined ? '' : '/' + enc(arg)}`);
export const versCible = (cible) => (cible[0] === 't' ? ['discuter', cible.slice(2)] : ['parler', cible.slice(2)]);

// ---------- Couches : Retour ferme la couche avant de changer d'écran ----------
let surFermeture = null;
let rendu = null; // élément à qui rendre le focus
export const ouverte = () => $('voile').classList.contains('on');
export function cacher() {
  for (const i of ['voile', 'tiroir', 'feuille']) $(i).classList.remove('on');
  for (const i of ['tiroir', 'feuille']) $(i).inert = true;
  $('scene').inert = false;
  const f = surFermeture;
  surFermeture = null;
  f?.();
  if (rendu?.isConnected) rendu.focus({ preventScroll: true });
  rendu = null;
}
export function montrer(id, fin = null) {
  const avant = ouverte() ? rendu : document.activeElement;
  rendu = null;
  cacher();
  rendu = avant;
  surFermeture = fin;
  for (const i of ['voile', id]) $(i).classList.add('on');
  $(id).inert = false;
  $('scene').inert = true;
  if (!history.state?.couche) history.pushState({ ...history.state, couche: 1 }, '');
}
let suivant = null; // geste à faire une fois la couche refermée
let enRecul = false;
export function fermer(apres) {
  const faire = typeof apres === 'function' ? apres : null;
  if (faire) rendu = null;
  cacher();
  if (!history.state?.couche) { faire?.(); return; }
  if (enRecul) return; // deux touchers rapides : un seul retour
  suivant = faire;
  enRecul = true;
  history.back();
}
addEventListener('popstate', () => {
  enRecul = false;
  if (!history.state?.couche && ouverte()) cacher();
  const faire = suivant;
  suivant = null;
  faire?.();
});

export function aller(nom, arg) {
  const but = adresse(nom, arg);
  if (history.state?.couche) {
    if (location.hash === but || (nom === 'accueil' && !location.hash)) { fermer(); return; }
    cacher();
    location.replace(but);
  } else if (location.hash !== but) location.hash = but;
}
export const reculer = () => (history.length > 1 ? history.back() : aller('accueil'));

export function feuille(contenu, { fin, nom } = {}) {
  const f = $('feuille');
  f.replaceChildren(...[contenu].flat(9).filter(Boolean));
  const titre = f.querySelector('h2');
  if (titre) { titre.id = 'titre-feuille'; titre.tabIndex = -1; f.setAttribute('aria-labelledby', titre.id); }
  if (nom) f.setAttribute('aria-label', nom);
  f.scrollTop = 0;
  montrer('feuille', fin);
  titre?.focus({ preventScroll: true });
}

// Rend vrai si l'utilisateur confirme, faux s'il annule ou referme.
export function confirmer(titre, texte, geste, danger = false) {
  return new Promise((rendre) => {
    let oui = false;
    feuille([h('h2', {}, titre), h('p', {}, texte), h('div', { class: 'gestes' },
      btn('Annuler', () => fermer()),
      btn(geste, () => { oui = true; fermer(() => rendre(true)); }, danger ? 'danger' : 'plein'))],
    { fin: () => { if (!oui) rendre(false); } });
  });
}

export function choisir(titre, options, actuel, faire) {
  feuille([h('h2', {}, titre), options.map(([v, nom, detail, icone, inactif]) => {
    const l = ligne(icone || 'fiche', nom, detail, () => fermer(() => faire(v)), v === actuel ? 'coche' : null);
    if (v === actuel) l.setAttribute('aria-current', 'true');
    l.disabled = Boolean(inactif);
    return l;
  })]);
}

// Texte à écrire dans une feuille ; le brouillon survit à la fermeture.
export function ecrire(titre, { cle, valeur = '', invite, geste = 'Enregistrer', lignes = 5, enregistrer }) {
  const zone = h('textarea', {
    class: 'grande', rows: lignes, 'aria-label': titre, placeholder: invite, value: store.drafts.get(cle) ?? valeur,
    oninput: () => store.drafts.set(cle, zone.value),
  });
  const partir = async (ev) => {
    const b = ev.currentTarget;
    b.disabled = true;
    const ok = await tenter(async () => { await enregistrer(zone.value.trim()); store.drafts.delete(cle); });
    if (ok) fermer(); else b.disabled = false;
  };
  feuille([h('h2', {}, titre), zone, h('div', { class: 'gestes' }, btn('Annuler', () => { store.drafts.delete(cle); fermer(); }), btn(geste, partir, 'plein'))]);
  zone.focus();
}

// Raccourci seulement : la même chose existe toujours par un simple toucher ailleurs.
export function appuiLong(el, faire) {
  let minuteur;
  let fait = false;
  let depart = null;
  const fin = () => clearTimeout(minuteur);
  el.addEventListener('pointerdown', (e) => {
    fait = false;
    depart = [e.clientX, e.clientY];
    minuteur = setTimeout(() => { fait = true; faire(); }, 450);
  });
  for (const e of ['pointerup', 'pointercancel', 'pointerleave']) el.addEventListener(e, fin);
  el.addEventListener('pointermove', (e) => { if (Math.hypot(e.clientX - depart?.[0], e.clientY - depart?.[1]) > 10) fin(); });
  el.addEventListener('contextmenu', (e) => e.preventDefault());
  el.addEventListener('click', (e) => { if (fait) { e.stopImmediatePropagation(); fait = false; } }, true);
  return el;
}

// ---------- Écrans ----------
// Un écran : { onglet, titre, sous, retour, surTitre, droite, corps, zone, refresh, destroy }.
export const coque = { tete: () => {}, relire: () => {} }; // rempli par mobile.js

// Lit puis dessine le corps ; ne reconstruit que si les données ont changé et qu'on n'y écrit rien.
export async function charger(e, lire, dessiner) {
  const seq = e.seq = (e.seq || 0) + 1;
  if (!e.corps.childElementCount) patienter(e.corps);
  try {
    const donnees = await lire();
    if (e.mort || seq !== e.seq || memoire.coupe) return;
    const avant = e.corps.contains(document.activeElement) ? [...e.corps.querySelectorAll('button')].indexOf(document.activeElement) : -1;
    const change = patch(e.corps, donnees, () => dessiner(donnees));
    if (change && avant >= 0) e.corps.querySelectorAll('button')[avant]?.focus({ preventScroll: true });
    coque.tete(e);
  } catch (err) {
    if (e.mort || err.muet || seq !== e.seq) return;
    if (e.corps.dataset.sig) { bulle(err.message, true); return; }
    e.corps.replaceChildren(h('div', { class: 'erreur', role: 'alert' }, h('p', {}, err.message), btn('Réessayer', () => e.refresh())));
  }
}

// ---------- Mémoire de la visite ----------
export const memoire = {
  arbre: null, jour: null, vue: 'projets', filtre: 'tout', deplies: new Set(['']),
  joindre: null,     // discussion qui attend un fichier de l'ordinateur
  vus: [],           // fichiers ouverts pendant cette visite
  coupe: false,      // ordinateur injoignable
};

// Les brouillons sont, avec les réglages d'affichage, la seule chose gardée sur le téléphone.
const BROUILLONS = 'gb0.brouillons';
export function garderBrouillons() {
  try {
    for (const [cle, v] of JSON.parse(recall(BROUILLONS)) || []) if (!store.drafts.has(cle)) store.drafts.set(cle, v);
  } catch { /* brouillons illisibles */ }
  const d = store.drafts;
  const sauver = () => remember(BROUILLONS, JSON.stringify([...d].filter(([, v]) => v !== '' && v?.length !== 0)));
  for (const geste of ['set', 'delete', 'clear']) {
    d[geste] = (...args) => { const r = Map.prototype[geste].apply(d, args); sauver(); return r; };
  }
  sauver();
}

// Niveau d'un arbre, et niveau le plus profond sur un chemin.
export function noeud(chemin, n = memoire.arbre) {
  if (!n || n.chemin === chemin) return n;
  for (const e of n.enfants || []) if (chemin === e.chemin || chemin.startsWith(e.chemin + '/')) return noeud(chemin, e);
  return null;
}
export function niveauDe(chemin, dossier = false) {
  const parts = chemin ? chemin.split('/') : [];
  if (!dossier) parts.pop();
  while (parts.length && noeud(parts.join('/'))?.chemin !== parts.join('/')) parts.pop();
  return parts.join('/');
}
export function tousNiveaux(n = memoire.arbre) {
  return n ? [n, ...(n.enfants || []).flatMap((e) => tousNiveaux(e))] : [];
}
