// Rôle : lignes « Accord d'un outil d'écriture » de la page « Décisions » — un agent veut utiliser un outil de
// connecteur qui peut modifier le monde extérieur ; la personne l'autorise ou le refuse, une fois (INV-CONN-4).
// Frontières : écrit seulement par POST /decisions/accords (route réservée au poste de la personne) ; l'outil et ses
// arguments viennent d'un agent donc d'une source non fiable : affichés en texte brut (h() → textContent), jamais en HTML.
import { h } from './dom.js';
import { t } from './langues.js';

// echeance : horodatage Unix (secondes) du refus d'office.
const heure = (ts) => new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

export function ligneAccord(d, { geste, post }) {
  const a = d.accord;
  const repondre = (accord) => geste(() => post('/decisions/accords', { id: a.id, accord }));
  return h('li', { class: 'dc dc-accord', 'data-genre': 'accord', 'data-accord': a.id },
    h('div', { class: 'dc-tete' },
      h('span', { class: 'tag' }, d.libelle), h('b', { class: 'dc-titre' }, a.outil),
      h('span', { class: 'dc-motif' }, t('decisions_accords.echeance', { heure: heure(a.echeance) }))),
    h('p', { class: 'dc-essai' }, t('decisions_accords.demande', { projet: d.projet })),
    h('pre', { class: 'dc-q accord-arguments', 'aria-label': t('decisions_accords.arguments') }, a.arguments || t('decisions_accords.sans_argument')),
    h('div', { class: 'dc-actions' },
      h('button', { class: 'btn primaire petit', type: 'button', 'data-accord-oui': '', onclick: () => repondre(true) }, t('decisions_accords.autoriser')),
      h('button', { class: 'btn petit', type: 'button', 'data-accord-non': '', onclick: () => repondre(false) }, t('decisions_accords.refuser'))));
}
