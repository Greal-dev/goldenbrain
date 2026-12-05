// Rôle : encart « Fenêtres des agents » des Réglages (groupe Agents et ressources) — état de la garde qui range les
//        fenêtres ouvertes par les agents sur leur bureau virtuel, nombre de fenêtres déplacées, dernière déplacée.
// Frontières : GET /api/fenetres, lecture seule ; le bureau se règle dans config.toml ([fenetres] bureau).
//        Module chargé à la demande (hors budget du premier affichage). INV-FENETRES-3.
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';

let zone = null;

function remplir(v) {
  if (!zone) return;
  const etat = v.active ? t('fenetres.active', { bureau: v.bureau }) : t(`fenetres.raison_${v.raison}`);
  const d = v.derniere;
  remplacer(zone, h('p', { class: 'note', 'data-id': 'fe-etat' }, etat),
    v.active ? h('p', { class: 'note', 'data-id': 'fe-compte' }, t('fenetres.deplacees', { n: v.deplacees })) : null,
    d ? h('p', { class: 'note', 'data-id': 'fe-derniere' },
      t('fenetres.derniere', { titre: d.titre || '?', tache: d.titre_tache || d.tache })) : null);
}

export function recharger() {
  if (zone?.isConnected) api('/fenetres').then(remplir).catch((e) => erreur(e.message));
}

export function sectionFenetres() {
  zone = h('div', { 'data-id': 'fenetres' }, h('p', { class: 'note' }, t('fenetres.lecture')));
  queueMicrotask(recharger);
  return zone;
}
