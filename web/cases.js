// Rôle : cases d'une tâche toujours visibles en tête du fil (INV-CASES-1) : décompte et cases sur une ligne, liste entière au clic.
// Frontières : lit seulement `fiche.sous_taches` et `fiche.lignes` déjà servis par GET /taches/{id} ; n'écrit rien. Les cases sont
// celles que l'agent rend dans sa fiche : lecture seule ici ; les lignes se cochent dans leur carte (lignes.js, INV-LIGNES-1).
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { deroulant } from './deroulant.js';
import { mentions } from './md.js';
import { compteLignes } from './nature-tags.js';

const mark = (done) => h('span', { class: 'box-mark', 'aria-hidden': 'true' }, done ? '☑' : '☐');

// Une barre par tâche ouverte : `draw(tache)` la remet à jour sans refermer la liste dépliée.
export function boxStrip() {
  let task = null;
  const button = h('button', { class: 'box-strip', type: 'button', 'data-id': 'boxes' });
  const panel = h('div', { class: 'box-panel', 'data-id': 'boxes-panel', id: 'boxes-panel', hidden: true });
  const fill = (body) => {
    const boxes = task?.fiche?.sous_taches || [];
    remplacer(body, boxes.length ? h('ul', { class: 'box-list' }, boxes.map((b) => h('li', { class: b.fait ? 'fait' : '' },
      h('input', { type: 'checkbox', checked: b.fait ? true : null, disabled: true, 'aria-label': b.fait ? t('detail.faite') : t('detail.a_faire') }),
      mentions(h('span', { class: 'md' }), b.texte, task.id, true)))) : h('p', { class: 'note' }, t('cases.aucune_aide')));
  };
  // Au clic seulement : la barre occupe toute la largeur, un survol de passage couvrirait le fil.
  const der = deroulant({ bouton: button, panneau: panel, titre: t('cases.titre'), remplir: fill, permis: () => false });
  return { button, panel, draw(tache) {
    task = tache;
    const boxes = tache?.fiche?.sous_taches || [], lines = tache?.fiche?.lignes || [];
    const done = boxes.filter((b) => b.fait).length;
    const label = boxes.length ? t('cases.compte', { faites: done, total: boxes.length }) : t('cases.aucune');
    button.classList.toggle('open-left', done < boxes.length);
    button.title = [label, ...boxes.map((b) => `${b.fait ? '☑' : '☐'} ${b.texte}`)].join('\n');
    button.setAttribute('aria-label', label);
    // Cases vides d'abord : sur une ligne coupée, ce qui reste à faire doit rester lisible.
    const ordered = [...boxes.filter((b) => !b.fait), ...boxes.filter((b) => b.fait)];
    remplacer(button, h('span', { class: 'box-count' }, t('cases.titre'), ' ', h('b', null, `${done}/${boxes.length}`)),
      h('span', { class: 'box-items' }, boxes.length ? ordered.map((b) => h('span', { class: `box-item${b.fait ? ' fait' : ''}` }, mark(b.fait), ` ${b.texte}`)) : t('cases.aucune')),
      lines.length ? h('span', { class: 'box-lines' }, t('lignes.titre'), ' ', compteLignes({ lignes: [lines.filter((l) => l.fait).length, lines.length] })) : null);
    der.redessiner();
  } };
}
