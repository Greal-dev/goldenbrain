// Coquille mobile : en-tête, onglets, tiroir, écrans, connexion à l'ordinateur.
import { store, api, q, crochets, recall, remember, enc } from './core.js';
import { watchLinks } from './links.js';
import {
  h, $, ic, rond, btn, vide, ligne, ligneTache, bulle, tenter, etatTache, point, aSuivre, nomNiveau, heure, jour,
  route, aller, reculer, montrer, fermer, cacher, ouverte, choisir, confirmer, appuiLong, coque, memoire, garderBrouillons, tousNiveaux, patienter,
} from './mobile-base.js';
import * as ecrans from './mobile-ecrans.js';
import { fichiers, apercu, recentsFichiers } from './mobile-fichiers.js';
import { reglages, theme, installer, recevoirPartage } from './mobile-appareil.js';
import { reprendreDictees } from './mobile-saisie.js';

const ECRANS = {
  accueil: ecrans.accueil, partage: ecrans.accueil, recents: ecrans.accueil,
  parler: ecrans.parler, discuter: ecrans.discuter, niveau: ecrans.niveau, tache: ecrans.tache,
  'a-traiter': ecrans.aTraiter, fichiers, reglages,
  note: (chemin) => apercu('cerveau', chemin),
  doc: (arg) => apercu(arg.slice(0, arg.indexOf('/')), arg.slice(arg.indexOf('/') + 1)),
};

theme();
garderBrouillons();
document.body.className = 'mobile';
document.body.replaceChildren(h('div', { id: 'm' },
  h('div', { id: 'scene' }, h('header', { id: 'tete' }),
    h('main', { id: 'corps', tabindex: -1 }),
    h('div', { id: 'coupure', hidden: true }),
    h('footer', { id: 'pied' }, h('div', { id: 'zone' }), h('nav', { id: 'onglets', 'aria-label': 'Onglets' }))),
  h('div', { id: 'voile', onclick: () => fermer() }),
  h('aside', { id: 'tiroir', 'aria-label': 'Projets et tâches', inert: true }),
  h('section', { id: 'feuille', role: 'dialog', 'aria-modal': 'true', inert: true })));

// ---------- En-tête et onglets ----------
let ecran = null;
function tete(e) {
  if (e !== ecran) return;
  const parle = !memoire.coupe || !e.surTitre;
  const titre = parle ? e.titre : 'Discussion';
  const signature = JSON.stringify([titre, parle, typeof e.sous === 'string' ? e.sous : e.sous?.map((x) => x.className || x)]);
  if ($('tete').dataset.sig !== signature) {
    $('tete').dataset.sig = signature;
    $('tete').replaceChildren(e.retour ? rond('retour', 'Retour', reculer) : rond('menu', 'Projets et tâches', ouvrirTiroir),
      h(e.surTitre ? 'button' : 'div', { id: 'titre', type: e.surTitre && 'button', onclick: e.surTitre }, titre && h('h1', {}, titre), parle && e.sous && h('small', {}, e.sous)),
      e.droite || h('span'));
  }
  document.title = `${titre || e.nom || 'GoldenBrain'} · GoldenBrain`;
}
coque.tete = tete;

const FILTRES = [['tout', 'Tout'], ['repondre', 'À répondre'], ['valider', 'À valider'], ['cours', 'En cours']];
const ONGLETS = [
  ['accueil', 'Discussion', 'parler', ecrans.recentes],
  ['a-traiter', 'À traiter', 'main', () => choisir('Montrer', FILTRES.map(([v, x]) => [v, x, null, 'main']), memoire.filtre, (v) => {
    memoire.filtre = v;
    if (route().nom === 'a-traiter') ecran.refresh(); else aller('a-traiter');
  })],
  ['fichiers', 'Fichiers', 'dossier', recentsFichiers]];
const pastille = h('i', { class: 'pastille', 'aria-hidden': 'true', hidden: true });
const onglets = ONGLETS.map(([r, texte, icone, long]) => appuiLong(h('button', { type: 'button', onclick: () => {
  memoire.joindre = null;
  if (route().nom === r && location.hash) $('corps').scrollTo({ top: 0 });
  aller(r);
} }, ic(icone), texte, r === 'a-traiter' && pastille), long));
$('onglets').replaceChildren(...onglets);
function marquerOnglets() {
  const actif = { accueil: 0, attente: 1, fichiers: 2 }[ecran?.onglet];
  onglets.forEach((b, i) => { if (i === actif) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
  const n = ecrans.attendues(memoire.jour).length;
  pastille.hidden = !n;
  pastille.textContent = n > 99 ? '99+' : n;
  if (n) onglets[1].setAttribute('aria-label', `À traiter, ${n}`); else onglets[1].removeAttribute('aria-label');
}

// ---------- Dessin d'un écran ----------
const hauteurs = new Map(); // position de lecture, rendue au retour
let adresseVue = null;
async function dessiner(retour = false) {
  if (memoire.desassocie) return;
  if (ecran) {
    hauteurs.set(adresseVue, $('corps').scrollTop);
    ecran.mort = true;
    ecran.destroy?.();
  }
  adresseVue = location.hash;
  const { nom, arg } = route();
  if (!['fichiers', 'doc', 'note'].includes(nom)) memoire.joindre = null;
  const e = ecran = (ECRANS[nom] || ecrans.accueil)(arg);
  e.monter?.($('corps'));
  $('corps').className = e.plein ? 'plein' : '';
  $('corps').replaceChildren(e.corps);
  $('corps').scrollTop = 0;
  $('zone').replaceChildren(...(e.zone ? [e.zone] : []));
  $('m').classList.toggle('ecrit', Boolean(e.discussion));
  tete(e);
  marquerOnglets();
  e.discussion?.reprendre(); // hauteur de la saisie, connue une fois affichée
  if (memoire.saisir && e.discussion) { e.discussion.area.focus(); e.discussion.area.setSelectionRange(1e6, 1e6); } else $('corps').focus({ preventScroll: true });
  memoire.saisir = false;
  if (memoire.coupe || !store.etat) { e.discussion?.pause(); return; }
  await e.refresh();
  if (retour && ecran === e && !e.bas) $('corps').scrollTop = hauteurs.get(adresseVue) || 0;
  partage();
}
function partage() {
  if (route().nom !== 'partage') return;
  history.replaceState(history.state, '', '#/');
  adresseVue = '#/';
  recevoirPartage();
}
let prete = false;
function preparer() {
  if (prete) return;
  prete = true;
  reprendreDictees();
  installer();
}
let profondeur = 0;
addEventListener('hashchange', () => {
  const connue = history.state?.gb;
  profondeur = connue ?? profondeur + 1;
  if (connue === undefined) history.replaceState({ gb: profondeur }, '');
  if (ouverte()) cacher();
  dessiner(connue !== undefined);
});

// ---------- Tiroir ----------
const contenus = new Map(); // tâches des projets dépliés
function ouvrirTiroir() {
  contenus.clear();
  mot = '';
  dessinerTiroir();
  montrer('tiroir');
}
let mot = '';
let recents = null;
const arbre = h('div', { id: 'arbre' });
const etatPoste = h('small', { role: 'status' });
const champ = h('input', { type: 'search', placeholder: 'Chercher', 'aria-label': 'Chercher un projet ou une tâche', oninput: () => chercher() });
const bascule = [['projets', 'Projets'], ['recents', 'Récents']].map(([v, texte]) => h('button', {
  type: 'button', onclick: () => { memoire.vue = v; mot = champ.value = ''; dessinerTiroir(); },
}, texte));
$('tiroir').replaceChildren(
  h('div', { class: 'poste' }, h('b', {}, 'GoldenBrain'), etatPoste),
  h('div', { class: 'actions' },
    h('button', { type: 'button', onclick: () => aller('accueil') }, ic('parler'), 'Nouvelle discussion'),
    h('button', { type: 'button', onclick: () => ecrans.nouvelleTache() }, ic('plus'), 'Nouvelle tâche'),
    h('div', { class: 'bascule', role: 'group', 'aria-label': 'Affichage' }, bascule)),
  arbre,
  h('div', { class: 'bas' }, h('label', { class: 'champ' }, ic('cherche'), champ), rond('reglage', 'Réglages', () => aller('reglages'))));

function dessinerTiroir() {
  if (!mot) champ.value = '';
  etatPoste.replaceChildren(h('i', { class: 'point ' + (memoire.coupe ? 'attente' : 'fait') }), memoire.coupe ? 'Ordinateur injoignable' : 'Ordinateur connecté');
  bascule.forEach((b, i) => b.setAttribute('aria-pressed', String(memoire.vue === ['projets', 'recents'][i])));
  if (memoire.coupe) { arbre.replaceChildren(vide('L’arborescence se lit sur l’ordinateur. Elle reviendra avec la connexion.')); return; }
  if (mot) return;
  const haut = arbre.scrollTop;
  const cle = arbre.contains(document.activeElement) ? document.activeElement.dataset.cle : null;
  if (memoire.vue === 'recents') dessinerRecents(); else arbre.replaceChildren(...(memoire.arbre ? noeuds(memoire.arbre, 0) : []));
  arbre.scrollTop = haut;
  if (cle) [...arbre.querySelectorAll('[data-cle]')].find((n) => n.dataset.cle === cle)?.focus({ preventScroll: true });
}
async function dessinerRecents() {
  if (recents) arbre.replaceChildren(...(recents.length ? recents.map((t) => ligneTache(t, [etatTache(t)[1], nomNiveau(t.niveau)].join(', '))) : [vide('Aucune tâche récente.')]));
  else { arbre.replaceChildren(); patienter(arbre); }
}
async function lireRecents() {
  await tenter(async () => {
    recents = (await api('GET', '/recents' + q({ closes: 0 }))).taches.slice(0, 40);
    if (memoire.vue === 'recents' && !mot) dessinerTiroir();
  });
}
function noeuds(n, p) {
  const { nom, arg } = route();
  const ouvert = memoire.deplies.has(n.chemin);
  const pliable = (n.enfants || []).length + n.ouvertes > 0;
  const titre = nomNiveau(n.chemin);
  const sortie = [h('div', { class: 'noeud niveau' + ((nom === 'niveau' || nom === 'parler') && arg === n.chemin ? ' ici' : ''), style: '--n:' + p },
    pliable ? h('button', {
      type: 'button', class: 'chev', 'aria-expanded': String(ouvert), 'aria-label': (ouvert ? 'Replier ' : 'Déplier ') + titre, 'data-cle': 'p:' + n.chemin,
      onclick: () => { if (ouvert) memoire.deplies.delete(n.chemin); else memoire.deplies.add(n.chemin); dessinerTiroir(); },
    }, ic('chev')) : h('i', { class: 'chev' }),
    h('button', { type: 'button', class: 'nom', onclick: () => aller('niveau', n.chemin) }, h('span', {}, titre),
      n.ouvertes_total > 0 && h('em', { 'aria-label': n.ouvertes_total + ' tâches ouvertes' }, String(n.ouvertes_total))))];
  if (!ouvert) return sortie;
  for (const e of n.enfants || []) sortie.push(...noeuds(e, p + 1));
  if (!contenus.has(n.chemin)) lireNiveau(n.chemin);
  for (const t of contenus.get(n.chemin) || []) {
    sortie.push(h('div', { class: 'noeud' + ((nom === 'discuter' || nom === 'tache') && arg === t.id ? ' ici' : ''), style: '--n:' + (p + 1) },
      h('i', { class: 'chev' }, point(t)),
      h('button', { type: 'button', class: 'nom', 'data-cle': 't:' + t.id, 'aria-label': `${t.titre}, ${etatTache(t)[1]}`, onclick: () => aller('discuter', t.id) }, h('span', {}, t.titre))));
  }
  return sortie;
}
async function lireNiveau(chemin) {
  contenus.set(chemin, contenus.get(chemin) || []);
  await tenter(async () => {
    contenus.set(chemin, (await api('GET', '/niveau' + q({ chemin }))).taches.filter(aSuivre));
    if (memoire.vue === 'projets' && !mot) dessinerTiroir();
  });
}
let frappe;
function chercher() {
  mot = champ.value.trim();
  clearTimeout(frappe);
  if (!mot) { dessinerTiroir(); return; }
  frappe = setTimeout(() => tenter(async () => {
    const demande = mot;
    const m = demande.toLowerCase();
    const niveaux = tousNiveaux().filter((n) => nomNiveau(n.chemin).toLowerCase().includes(m)).slice(0, 12);
    const r = await api('GET', '/recherche' + q({ q: demande }));
    if (demande !== mot) return;
    const suite = [...niveaux.map((n) => ligne('dossier', nomNiveau(n.chemin), 'Projet', () => aller('niveau', n.chemin))),
      ...r.taches.map((t) => ligneTache(t)),
      ...r.notes.map((n) => ligne('fiche', ecrans.titreDe(n.titre), 'Note', () => aller('note', n.chemin)))];
    arbre.scrollTop = 0;
    arbre.replaceChildren(...(suite.length ? suite : [vide('Aucun projet, tâche ni note à ce nom.')]));
  }), 200);
}

// ---------- Connexion : l'ordinateur est la seule source ----------
const noter = () => remember('gb0.echange', new Date().toISOString());
async function lireEtat() {
  let r;
  try { r = await fetch('/api/etat', { signal: AbortSignal.timeout(8000) }); } catch { return false; }
  if (r.status === 401) { desassocier(); return true; }
  try {
    if (!r.ok) return false;
    store.etat = await r.json();
  } catch { return false; }
  remember('gb0.telegram', store.etat.telegram?.actif ? '1' : '');
  noter();
  return true;
}
let sonde = null;
async function sonder() {
  const ok = await (sonde ||= lireEtat().finally(() => { sonde = null; }));
  if (ok) joint(); else couper();
  return ok;
}
let essai;
function couper() {
  clearTimeout(essai);
  if (!document.hidden) essai = setTimeout(sonder, 15000);
  if (memoire.coupe) return;
  memoire.coupe = true;
  Object.assign(memoire, { jour: null, arbre: null });
  contenus.clear();
  recents = null;
  flux?.close();
  ecran?.discussion?.pause();
  // Aucune donnée ancienne ne reste derrière l'annonce.
  ecran?.discussion?.log.replaceChildren();
  ecran?.masquer?.();
  if (ecran?.corps) { ecran.corps.querySelectorAll('.banner').forEach((b) => b.remove()); delete ecran.corps.dataset.sig; if (!ecran.bas) ecran.corps.replaceChildren(); }
  annoncer();
}
function joint() {
  clearTimeout(essai);
  if (!memoire.coupe || memoire.desassocie) return;
  memoire.coupe = false;
  annoncer();
  ecouter();
  if (!ecran) dessiner();
  else ecran.discussion?.resume();
  preparer();
  relire().then(partage);
  bulle('Ordinateur connecté');
}
function annoncer() {
  const { coupe } = memoire;
  $('m').classList.toggle('coupe', coupe);
  $('corps').hidden = coupe;
  $('coupure').hidden = !coupe;
  if (ecran) { delete $('tete').dataset.sig; tete(ecran); ecran.discussion?.droite(); }
  marquerOnglets();
  if (ouverte() && $('tiroir').classList.contains('on')) dessinerTiroir();
  if (!coupe) return;
  const dernier = recall('gb0.echange');
  const android = /Android/.test(navigator.userAgent);
  const application = (paquet) => (android ? () => { location.href = `intent://#Intent;package=${paquet};action=android.intent.action.MAIN;category=android.intent.category.LAUNCHER;end`; } : null);
  const ici = dernier && new Date(dernier).toDateString() === new Date().toDateString();
  const tailscale = application('com.tailscale.ipn');
  const telegram = application('org.telegram.messenger');
  $('coupure').replaceChildren(h('h2', { class: 'grand', role: 'alert' }, 'Votre ordinateur ne répond pas'),
    h('p', { class: 'vide' }, dernier ? `Dernier échange ${ici ? '' : 'le ' + jour(dernier) + ' '}à ${heure(dernier)}. ` : '', 'Rien n’est gardé sur ce téléphone, sauf vos brouillons.'),
    h('div', { class: 'verifier' },
      ligne('cadenas', 'Tailscale est-il activé ici ?', 'Le réseau privé doit être connecté', tailscale, tailscale ? 'chev' : null),
      ligne('ecran', 'L’ordinateur est-il allumé ?', 'En veille ou éteint, il ne répond pas', null, null),
      recall('gb0.telegram') === '1' && ligne('envoi', 'Écrire par Telegram', 'Remis à son retour, sous 24 h', telegram, telegram ? 'chev' : null)),
    btn('Réessayer', async (ev) => {
      const b = ev.currentTarget;
      b.disabled = true;
      b.textContent = 'Essai en cours';
      if (!await sonder()) { b.disabled = false; b.textContent = 'Réessayer'; bulle('Toujours pas de réponse'); }
    }, 'plein large'));
}
function arreter() {
  flux?.close();
  clearTimeout(essai);
  ecran?.discussion?.pause();
}
coque.arreter = arreter;
function desassocier() {
  if (memoire.desassocie) return;
  memoire.desassocie = true;
  arreter();
  if (ecran) { ecran.mort = true; ecran.destroy?.(); ecran = null; }
  Object.assign(memoire, { jour: null, arbre: null });
  cacher();
  $('scene').replaceChildren(h('main', { id: 'corps' }, h('div', { class: 'accueil' },
    h('h1', {}, 'Ce téléphone n’est plus associé'),
    h('p', { class: 'vide centre' }, 'Son accès a été retiré, ou il n’a pas servi depuis trente jours. Demandez un nouveau code sur l’ordinateur : Paramètres, Appareils, « Ajouter un téléphone ».'),
    btn('Associer de nouveau', () => location.assign('/associer.html'), 'plein large'))));
}

crochets.coupure = async () => !await sonder();
crochets.refus = (e) => { if (e.status === 401) { e.muet = true; desassocier(); } };
crochets.confirmer = (demande) => {
  const [titre, ...suite] = (demande || 'Confirmer ce geste ?').split(/(?<=\?) /);
  return confirmer(titre, suite.join(' ') || 'Ce geste agit aussitôt sur l’ordinateur.', 'Confirmer');
};

// ---------- Flux et rechargements ----------
async function relire() {
  if (memoire.coupe || memoire.desassocie) return;
  try {
    const [, j, a] = await Promise.all([lireEtat(), api('GET', '/aujourdhui'), api('GET', '/arbre')]);
    Object.assign(memoire, { jour: j, arbre: a });
  } catch (e) { if (!e.muet) bulle(e.message, true); return; }
  if (memoire.coupe || memoire.desassocie) return;
  marquerOnglets();
  if (ouverte() && $('tiroir').classList.contains('on')) {
    for (const chemin of contenus.keys()) if (memoire.deplies.has(chemin)) lireNiveau(chemin);
    dessinerTiroir();
  }
  if (memoire.vue === 'recents' || recents) lireRecents();
  ecran?.discussion?.droite();
  await ecran?.refresh();
}
coque.relire = relire;
let attente;
const bientot = () => { clearTimeout(attente); attente = setTimeout(relire, 250); };
let flux;
function ecouter() {
  flux?.close();
  let perdu = false;
  flux = new EventSource('/api/flux?cible=*');
  flux.onmessage = (m) => { noter(); try { if (JSON.parse(m.data).t === 'etat') bientot(); } catch { /* message ignoré */ } };
  flux.onerror = () => { if (!perdu) { perdu = true; if (!document.hidden) sonder(); } };
  flux.onopen = () => { if (perdu) { perdu = false; bientot(); } };
}
bascule[1].addEventListener('click', lireRecents);

// Android coupe les flux en arrière-plan : tout se relit au retour.
document.addEventListener('visibilitychange', async () => {
  if (memoire.desassocie) return;
  if (document.hidden) { arreter(); return; }
  const coupe = memoire.coupe;
  if (!await sonder() || coupe || memoire.desassocie) return;
  ecouter();
  ecran?.discussion?.resume();
  relire();
});
addEventListener('offline', () => sonder());
addEventListener('online', () => sonder());
// Une liaison morte sans bruit se découvre ici.
setInterval(() => { if (!document.hidden && !memoire.coupe && !memoire.desassocie) sonder(); }, 45000);

// ---------- Gestes ----------
// Glisser vers la droite ouvre le tiroir, vers la gauche le ferme. Le bord est laissé au geste Retour d'Android.
let depart = null;
$('m').addEventListener('touchstart', (e) => {
  const p = e.touches[0];
  const defile = [...e.composedPath()].some((x) => x.nodeType === 1 && x.id !== 'corps' && x.scrollWidth > x.clientWidth + 4 && /auto|scroll/.test(getComputedStyle(x).overflowX));
  depart = e.touches.length > 1 || p.clientX < 24 || defile || e.target.closest('textarea,input') || visualViewport?.scale > 1.05 ? null : [p.clientX, p.clientY];
}, { passive: true });
$('m').addEventListener('touchend', (e) => {
  if (!depart) return;
  const p = e.changedTouches[0];
  const dx = p.clientX - depart[0];
  const dy = Math.abs(p.clientY - depart[1]);
  depart = null;
  if (dy > 50 || Math.abs(dx) < 70 || memoire.desassocie || String(getSelection())) return;
  if (dx > 0 && !ouverte()) ouvrirTiroir();
  else if (dx < 0 && $('tiroir').classList.contains('on')) fermer();
}, { passive: true });
addEventListener('keydown', (e) => { if (e.key === 'Escape' && ouverte()) fermer(); });
document.addEventListener('gb:today', () => aller('a-traiter'));

// ---------- Démarrage ----------
// Un fichier du poste cité par un agent s'ouvre dans l'écran Fichiers ; s'il n'est pas visible d'ici, il reste du texte.
watchLinks(document.body, (info) => {
  if (info.source === 'poste' && info.chemin !== undefined) return info.type === 'dossier' ? '#/fichiers/poste/' + enc(info.chemin) : '#/doc/poste/' + enc(info.chemin);
  return store.etat?.distant?.a_distance ? null : undefined;
});
history.replaceState({ gb: 0 }, '');
if (await sonder() && !memoire.desassocie) {
  ecouter();
  // Le reste arrive ensuite : l'écran et la saisie sont là tout de suite.
  dessiner();
  relire();
  preparer();
} else if (!memoire.desassocie) {
  memoire.coupe = true;
  dessiner();
  annoncer();
}
