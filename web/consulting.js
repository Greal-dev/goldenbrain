// Rôle : mobiliser le « Consultant MBB » sur le projet affiché et montrer son dernier rapport, sous l'en-tête de la cascade.
// Frontières : ni mission ni limite de longueur ici (consulting.py) ; le rapport est une note du projet, seulement relue.
// Invariant : INV-CONSULTING-1 (un geste humain par rapport : rien ne part au simple affichage d'un projet).
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur, on, ouvrirNote } from './store.js';
import { rendreMd } from './md.js';
import { t } from './langues.js';

let current = null, state = null, open = false, spots = null;

const button = (id, label, onclick, extra = {}) => h('button', { class: 'btn petit', type: 'button', 'data-id': id, onclick, ...extra }, label);

async function read(node) {
  try {
    const answer = await api(`/consulting?node=${encodeURIComponent(node)}`);
    if (current === node) { state = answer; draw(); } // réponse arrivée après un changement de projet : ignorée
  } catch (x) { erreur(x.message); }
}

async function launch() {
  const node = current;
  try {
    const answer = await post('/consulting', { node });
    if (current === node) { state = answer; open = true; draw(); }
  } catch (x) { erreur(x.message); } // refus (expert désactivé, aucun assistant IA) : dit, sans ouvrir un cadre vide
}

async function toggle() {
  const node = current;
  if (!state) await read(node); // serveur lent : le clic attend l'état au lieu de se perdre
  if (!state || current !== node) return;
  if (!open && !state.report && !state.running) { launch(); return; }
  open = !open;
  draw();
}

function body() {
  const { running, error, report } = state;
  const parts = [];
  if (running) parts.push(h('p', { class: 'consulting-wait', role: 'status' }, t('consulting.en_cours')));
  if (error && !running) parts.push(h('p', { class: 'consulting-error', role: 'alert' }, t('consulting.echec', { motif: error })));
  if (report) parts.push(rendreMd(h('div', { class: 'md', 'data-id': 'consulting-text' }), report.text));
  const tools = h('div', { class: 'consulting-tools' },
    report && h('small', {}, t('consulting.date', { date: report.date, mots: report.words })),
    !running && button('consulting-new', t('consulting.nouveau'), launch),
    report && button('consulting-note', t('consulting.note'), () => ouvrirNote(report.path)),
    button('consulting-close', t('consulting.fermer'), toggle));
  return [tools, ...parts];
}

function draw() {
  if (!spots) return;
  spots.trigger.firstChild?.setAttribute('aria-expanded', String(open));
  const shown = !!(current && state && open);
  spots.report.hidden = !shown;
  remplacer(spots.report, shown ? body() : null);
}

// La vue se redessine souvent : on ne relit le serveur qu'au changement de projet (ou de coque) et sur l'événement.
export function updateConsulting(trigger, report, container) {
  const node = container ? container.id : null;
  if (node === current && spots?.trigger === trigger) return;
  if (node !== current) { current = node; state = null; open = false; }
  spots = { trigger, report };
  remplacer(trigger, node && button('consulting', t('consulting.ouvrir'), toggle, { class: 'btn petit f-equipe', title: t('consulting.aide') }));
  draw();
  if (node) read(node);
}

on('consulting', (e) => { if (current && (!e || e.node === current)) read(current); }); // sans projet : flux rétabli, une fin a pu échapper
