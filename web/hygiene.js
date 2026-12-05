// Rôle : encart « Mémoire des agents » des Réglages (groupe Agents et ressources) — dossier temporaire du système,
//        échange, disque et mémoire par tâche, processus restés ouverts (orphelins) avec « Fermer », « Nettoyer maintenant ».
// Frontières : GET /api/hygiene, POST /api/hygiene/nettoyer et /api/hygiene/fermer ; le serveur décide de ce qui part.
//        Module chargé à la demande (hors budget du premier affichage). INV-HYGIENE-5.
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur } from './store.js';
import { t, LOCALE } from './langues.js';

const go = (o) => (o / 1024 ** 3).toLocaleString(LOCALE, { maximumFractionDigits: 1, minimumFractionDigits: 1 });
let zone = null;

async function agir(chemin, corps, message) {
  try {
    const r = await api(chemin, { methode: 'POST', corps });
    erreur(message(r), 'info');
  } catch (e) { erreur(e.message); }
  recharger();
}

function tache(x) {
  return h('li', { class: 'hy-tache', 'data-id': `hy-${x.id}` },
    h('div', null, h('b', null, x.titre), ' ', h('span', { class: 'note' }, t('hygiene.ligne', { disque: go(x.disque_o), memoire: go(x.rss_o) }))),
    x.processus.filter((p) => p.orphelin).map((p) => h('div', { class: 'hy-orphelin' },
      t('hygiene.orphelin', { nom: p.nom || '?', pid: p.pid }), ' ',
      h('button', { class: 'btn', 'data-id': `hy-fermer-${p.pid}`,
        onclick: () => agir('/hygiene/fermer', { pid: p.pid }, () => t('hygiene.ferme', { pid: p.pid })) }, t('hygiene.fermer')))));
}

function remplir(v) {
  if (!zone) return;
  const tmp = v.tmp;
  const etat = tmp.type
    ? [t('hygiene.tmp', { type: tmp.type, utilise: go(tmp.utilise_o), total: go(tmp.total_o), pct: tmp.pct }),
      t('hygiene.echange', { pct: v.echange_pct }), t('hygiene.corbeille', { go: go(v.corbeille_o) })].join(' · ')
    : t('hygiene.hors_linux');
  const d = v.derniere_purge;
  remplacer(zone, h('p', { class: 'note', 'data-id': 'hy-etat' }, etat),
    d ? h('p', { class: 'note' }, t('hygiene.derniere', { date: new Date(d.date).toLocaleString(LOCALE), go: go(d.octets) })) : null,
    v.taches.length ? h('ul', { class: 'hy-liste' }, v.taches.map(tache)) : h('p', { class: 'note' }, t('hygiene.aucune')),
    h('button', { class: 'btn', 'data-id': 'hy-nettoyer',
      onclick: () => agir('/hygiene/nettoyer', {}, (r) => t('hygiene.nettoye', { go: go(r.octets) })) }, t('hygiene.nettoyer')));
}

export function recharger() {
  if (zone?.isConnected) api('/hygiene').then(remplir).catch((e) => erreur(e.message));
}

export function sectionHygiene() {
  zone = h('div', { 'data-id': 'hygiene', class: 'hy' }, h('p', { class: 'note' }, t('hygiene.lecture')));
  queueMicrotask(recharger);
  return zone;
}
