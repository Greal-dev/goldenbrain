// Rôle : contenu du déroulant des écarts d'alignement (cases à cocher, « Voir le plan »), chargé juste après l'arbre (INV-REACTIVITE-1).
// Frontières : appelé par alignement.js, qui lit les écarts et garde la sélection ; le plan est dans alignement-plan.js. INV-WEB-1 : tout passe par h().
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { erreur } from './store.js';
import { charger } from './paresseux.js';

export function fillAlignment(corps, ecarts, choisis, fermer) {
  const redessiner = () => fillAlignment(corps, ecarts, choisis, fermer);
  const libres = ecarts.filter((e) => !e.conflit);
  const tout = h('input', { type: 'checkbox', 'aria-label': t('alignement.tout_cocher'), disabled: libres.length ? null : true,
    checked: libres.length && libres.every((e) => choisis.has(e.conteneur)) ? true : null,
    onchange: (ev) => { choisis.clear(); if (ev.target.checked) for (const e of libres) choisis.add(e.conteneur); redessiner(); } });
  const ligne = (e) => h('li', { class: `al-ecart${e.conflit ? ' en-conflit' : ''}` },
    h('label', { class: 'case' }, h('input', { type: 'checkbox', disabled: e.conflit ? true : null, checked: choisis.has(e.conteneur) ? true : null,
      onchange: (ev) => { if (ev.target.checked) choisis.add(e.conteneur); else choisis.delete(e.conteneur); redessiner(); } }), h('b', null, e.titre)),
    h('div', { class: 'al-chemins' }, h('code', null, e.de), ' → ', h('code', null, e.vers)),
    e.conflit ? h('div', { class: 'al-conflit' }, t('alignement.conflit', { motif: e.conflit })) : null);
  remplacer(corps,
    h('p', { class: 'dlg-texte' }, t('alignement.explication')),
    h('label', { class: 'case al-tout' }, tout, t('alignement.tout_cocher_texte')),
    h('ul', { class: 'al-liste' }, ecarts.map(ligne)),
    h('div', { class: 'dlg-actions' },
      h('button', { type: 'button', class: 'btn primaire', disabled: choisis.size ? null : true,
        onclick: () => { fermer(); charger('alignement-plan').then((m) => m.voirPlan([...choisis]), (e) => erreur(e.message)); } }, t('alignement.voir_plan', { n: choisis.size }))));
}
