// Ce qui touche au téléphone lui-même : thème, service worker, notifications, partage, réglages.
import { store, api, recall, remember } from './core.js';
import {
  h, ligne, bulle, tenter, aller, confirmer, coque, vide,
} from './mobile-base.js';
import { choisirDiscussion } from './mobile-ecrans.js';
import { ajouterTexte, deposer } from './mobile-saisie.js';

// ---------- Thème ----------
const nuit = matchMedia('(prefers-color-scheme: dark)');
export function theme(choix) {
  if (choix) remember('gb0.theme', choix);
  const voulu = recall('gb0.theme') || 'auto';
  const t = voulu === 'auto' ? (nuit.matches ? 'sombre' : 'clair') : voulu;
  document.documentElement.dataset.theme = t;
  let meta = document.querySelector('meta[name=theme-color]');
  if (!meta) { meta = h('meta', { name: 'theme-color' }); document.head.append(meta); }
  meta.content = t === 'sombre' ? '#191713' : '#fbf8f1';
}
nuit.addEventListener('change', () => theme());

// ---------- Service worker ----------
const possible = () => isSecureContext && 'serviceWorker' in navigator && store.etat?.distant?.a_distance;
export async function installer() {
  if (!possible()) return;
  try {
    await navigator.serviceWorker.register('/sw.js');
    navigator.serviceWorker.addEventListener('message', (ev) => { if (ev.data?.aller) aller(ev.data.aller); });
    // L'abonnement peut avoir été renouvelé par le navigateur : le poste reprend l'actuel.
    if (recall('gb0.notifications') === '1' && Notification.permission === 'granted') await abonner();
  } catch { /* l'application marche sans */ }
}

const octets = (cle) => Uint8Array.from(atob(cle.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
async function abonner() {
  const { cle } = await api('GET', '/notifications');
  const reg = await navigator.serviceWorker.ready;
  let abonnement = await reg.pushManager.getSubscription();
  const connue = abonnement?.options.applicationServerKey;
  if (connue && String(new Uint8Array(connue)) !== String(octets(cle))) { await abonnement.unsubscribe(); abonnement = null; }
  abonnement ||= await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: octets(cle) });
  await api('POST', '/notifications', { abonnement: abonnement.toJSON() });
  remember('gb0.notifications', '1');
}
async function desabonner() {
  await api('POST', '/notifications', { abonnement: null });
  remember('gb0.notifications', '');
  const reg = await navigator.serviceWorker.ready;
  await (await reg.pushManager.getSubscription())?.unsubscribe();
}

// ---------- Partage depuis une autre application ----------
const PARTAGE = 'gb-partage';
export async function recevoirPartage() {
  if (!('caches' in window) || !await caches.has(PARTAGE)) return;
  const boite = await caches.open(PARTAGE);
  const oublier = () => caches.delete(PARTAGE);
  const fichiers = [];
  let texte = '';
  for (const cle of await boite.keys()) {
    const r = await boite.match(cle);
    if (new URL(cle.url).pathname === '/partage/texte') texte = await r.text();
    else fichiers.push(new File([await r.blob()], decodeURIComponent(r.headers.get('X-Nom') || 'fichier'), { type: r.headers.get('Content-Type') || '' }));
  }
  if (!fichiers.length && !texte) { await oublier(); return; }
  let choisi = false;
  const quoi = fichiers.length > 1 ? `Joindre ${fichiers.length} fichiers à quelle discussion ?` : fichiers.length ? 'Joindre ce fichier à quelle discussion ?' : 'Ajouter ce texte à quelle discussion ?';
  await choisirDiscussion(quoi, async (cible) => {
    choisi = true;
    if (texte) ajouterTexte(cible, texte);
    aller(...(cible === 'd:' ? ['accueil'] : ['discuter', cible.slice(2)]));
    const partis = await Promise.all(fichiers.map((f) => deposer(cible, f)));
    if (partis.every(Boolean)) await oublier();
  }, () => { setTimeout(() => { if (!choisi) oublier(); }, 500); },
  // Une page web peut aussi envoyer un partage : on montre ce qui est reçu avant de le joindre.
  `Reçu d’une autre application ou d’une page web : ${[...fichiers.map((f) => f.name), texte && `« ${texte.length > 200 ? texte.slice(0, 200) + '…' : texte} »`].filter(Boolean).join(', ')}`);
}

// ---------- Réglages ----------
export function reglages() {
  const e = { onglet: '', retour: true, titre: 'Réglages', corps: h('div') };
  const choixTheme = (cle, nom, detail) => {
    const actuel = (recall('gb0.theme') || 'auto') === cle;
    const l = ligne('reglage', nom, detail, () => { theme(cle); e.refresh(); }, actuel ? 'coche' : null);
    l.setAttribute('aria-pressed', String(actuel));
    return l;
  };
  const notifications = () => {
    if (!possible() || !('PushManager' in window)) return vide('Disponibles une fois l’application installée sur un téléphone associé.');
    if (Notification.permission === 'denied') return ligne('cloche', 'Notifications refusées', 'À autoriser dans les réglages du téléphone', null, null);
    const actives = recall('gb0.notifications') === '1' && Notification.permission === 'granted';
    const l = ligne('cloche', 'Une tâche attend votre réponse', actives ? 'Activées. Le message ne contient aucun détail.' : 'Désactivées', async () => {
      l.disabled = true;
      await tenter(async () => {
        if (actives) await desabonner();
        else if (await Notification.requestPermission() === 'granted') await abonner();
        bulle(recall('gb0.notifications') === '1' ? 'Notifications activées' : 'Notifications désactivées');
      });
      e.refresh();
    }, null);
    l.setAttribute('role', 'switch');
    l.setAttribute('aria-checked', String(actives));
    l.append(h('i', { class: 'bascule-etat' }));
    return l;
  };
  e.refresh = () => {
    const d = store.etat?.distant;
    e.corps.replaceChildren(...[
      h('h2', { class: 'titre2' }, 'Ce téléphone'),
      d?.a_distance ? [ligne('ecran', d.appareil || 'Téléphone', 'Associé à votre ordinateur', null, null),
        h('button', { type: 'button', class: 'ligne danger', onclick: dissocier }, ligne('cadenas').firstChild, h('span', {}, 'Dissocier ce téléphone'))]
        : ligne('ecran', 'Écran ouvert sur l’ordinateur', 'Élargissez la fenêtre pour associer un téléphone', null, null),
      h('h2', { class: 'titre2' }, 'Notifications'), notifications(),
      h('h2', { class: 'titre2' }, 'Affichage'), choixTheme('auto', 'Comme le téléphone', 'Clair le jour, sombre la nuit'), choixTheme('clair', 'Thème clair'), choixTheme('sombre', 'Thème sombre'),
    ].flat(9));
  };
  return e;
}

async function dissocier() {
  if (!await confirmer('Dissocier ce téléphone ?', 'L’accès est coupé aussitôt. Il faudra un nouveau code, affiché sur l’ordinateur, pour revenir.', 'Dissocier', true)) return;
  await tenter(async () => {
    await api('POST', '/dissociation');
    coque.arreter();
    store.drafts.clear();
    try { for (const cle of Object.keys(localStorage)) if (cle.startsWith('gb0.')) localStorage.removeItem(cle); } catch { /* stockage indisponible */ }
    for (const cle of await caches.keys()) await caches.delete(cle);
    for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
    location.replace('/associer.html');
  });
}

