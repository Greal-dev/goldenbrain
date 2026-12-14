// Rôle : journal d'usage côté interface — écrans quittés, clics sur un élément identifié, retours arrière ; envoi groupé.
// Frontières : GET/PUT /api/usage/reglage, POST /api/usage/evenements ; le serveur décide (INV-USAGE-1). Rien n'est
// tenu ni envoyé tant que le réglage est « desactive ». Aucun texte saisi n'est lu ici (INV-USAGE-2) : un clic ne
// livre que l'identifiant de l'élément, jamais son libellé.
import { h } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';

const MODES = ['desactive', 'gestes', 'gestes_contenu'];
const PAQUET_MS = 15000;
const CIBLE = 'button,a,[role="button"],[data-geste]';
let mode = 'desactive', tampon = [], ecran = '', debut = Date.now(), ecoute = false;

const nomEcran = () => location.hash.split('=')[0] || '#accueil'; // « #t=<id> » → « #t » : aucun identifiant de tâche

function pousser(e) { if (mode !== 'desactive') tampon.push(e); }

function changerEcran() {
  const maintenant = nomEcran();
  if (maintenant === ecran) return;
  pousser({ geste: 'ecran', ecran, duree_ms: Date.now() - debut });
  ecran = maintenant; debut = Date.now();
}

function surClic(ev) {
  const el = ev.target.closest?.(CIBLE);
  if (!el) return;
  const id = el.dataset.geste || el.id || el.dataset.action || '';
  pousser({ geste: id ? `clic ${id}` : 'clic', ecran: nomEcran() });
}

async function envoyer() {
  if (!tampon.length) return;
  const lot = tampon.splice(0, 200);
  post('/usage/evenements', { events: lot }).catch(() => {}); // non bloquant : un envoi manqué ne gêne pas l'écran
}

function envoyerEnQuittant() {
  changerEcran();
  if (!tampon.length) return;
  const lot = tampon.splice(0, 200);
  fetch('/api/usage/evenements', { method: 'POST', keepalive: true,
    headers: { 'Content-Type': 'application/json', 'X-Orchestrateur': '1' }, body: JSON.stringify({ events: lot }) }).catch(() => {});
}

export async function initUsage() {
  if (!ecoute) {
    ecoute = true;
    ecran = nomEcran(); debut = Date.now();
    document.addEventListener('click', surClic, true);
    window.addEventListener('hashchange', changerEcran);
    window.addEventListener('popstate', () => pousser({ geste: 'retour' }));
    setInterval(envoyer, PAQUET_MS);
    window.addEventListener('pagehide', envoyerEnQuittant);
  }
  try { mode = (await api('/usage/reglage')).mode; } catch { mode = 'desactive'; }
}

export function sectionUsage() {
  const el = h('div', { 'data-id': 'usage-section' });
  const dessiner = (r) => {
    mode = r.mode;
    el.replaceChildren(h('h3', null, t('usage.section')),
      ...MODES.map((v) => h('label', { class: 'case' },
        h('input', { type: 'radio', name: 'usage-mode', value: v, 'data-id': `usage-${v}`, checked: r.mode === v ? true : null,
          onchange: async () => { try { dessiner(await api('/usage/reglage', { methode: 'PUT', corps: { mode: v } })); } catch (x) { erreur(x.message); } } }),
        h('b', null, t(`usage.${v}`)))),
      h('p', { class: 'note' }, t('usage.note')));
  };
  api('/usage/reglage').then(dessiner).catch(() => {});
  return el;
}
