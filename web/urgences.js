// Rôle : bandeau permanent des tâches urgentes (INV-URGENT-1) et geste « Marquer urgente ».
// Frontières : ne retient rien — la liste vient de S.etat.urgentes (serveur, relue à chaque événement SSE) ; écrit par
// POST /taches/{id}/urgente[/detacher] et, pour « Terminé », par le geste de statut existant (statut.js). Chargé au premier
// besoin (app.js) : INV-REACTIVITE-1. INV-WEB-1 : aucun HTML injecté.
import { h, $, remplacer, statutEtat } from './dom.js';
import { t } from './langues.js';
import { S, emit, erreur, ouvrir } from './store.js';
import { post } from './api.js';
import { ecrireStatut } from './statut.js';

const MAX = 3, enc = encodeURIComponent;
let deplie = false;

// Un refus ou une annulation laisse la tâche au bandeau : seul un clic sur « Détacher » ou « Terminé » réussi l'ôte.
async function agir(fn) {
  try { await fn(); } catch (e) { if (!e.annule) erreur(e.message); }
  emit('recharger');
}
const detacherTache = (id) => post(`/taches/${enc(id)}/urgente/detacher`, {});
export const marquerUrgente = (id) => agir(() => post(`/taches/${enc(id)}/urgente`, {}));

function ligne(u) {
  return h('div', { class: 'urgence', role: 'group', 'data-id': 'urgence', 'data-tache': u.id, 'aria-label': t('urgence.libelle', { titre: u.titre }) },
    h('span', { class: 'urg-marque', 'aria-hidden': 'true' }, '⚑'),
    h('button', { type: 'button', class: 'urg-titre', 'data-id': 'urgence-ouvrir', title: t('urgence.ouvrir_titre'), onclick: () => ouvrir(u.id) }, u.titre),
    h('span', { class: 'tr-statut' }, statutEtat(u)),
    h('button', { type: 'button', class: 'btn petit', 'data-id': 'urgence-detacher', title: t('urgence.detacher_titre'),
      onclick: () => agir(() => detacherTache(u.id)) }, t('urgence.detacher')),
    h('button', { type: 'button', class: 'btn petit', 'data-id': 'urgence-termine', title: t('urgence.termine_titre'),
      onclick: () => agir(async () => { await ecrireStatut(u.id, 'fait'); await detacherTache(u.id); }) }, t('urgence.termine')));
}

export function dessinerUrgences() {
  const zone = $('#urgences'), liste = S.etat.urgentes || [];
  zone.hidden = !liste.length;
  if (!liste.length) { deplie = false; remplacer(zone); return; }
  const reste = liste.length - MAX;
  if (reste <= 0) deplie = false;
  remplacer(zone, (deplie ? liste : liste.slice(0, MAX)).map(ligne),
    reste > 0 ? h('button', { type: 'button', class: 'urg-plus', 'data-id': 'urgences-plus', 'aria-expanded': String(deplie),
      onclick: () => { deplie = !deplie; dessinerUrgences(); } }, deplie ? t('urgence.reduire') : t('urgence.plus', { n: reste })) : null);
}
