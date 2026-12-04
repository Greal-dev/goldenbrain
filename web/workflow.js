// Rôle : état du workflow « push » d'une tâche dans la carte « Liens » — de qui elle reçoit (n/total livrées) et le
// mode « à chaque entrée », la consigne de relais, l'état du contrôle et les gestes Valider / Refuser de l'humain.
// Frontières : API seule (/workflow/taches/{id}, …/reglages, …/valider, …/refuser) ; chargé à la demande par
// `liens.js` (INV-REACTIVITE-1) ; l'appelant redessine à partir de la Tache relue.
// Invariants : INV-WORKFLOW-3 (l'humain décide à la place du contrôleur), INV-WORKFLOW-4 (mode de réception).
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { erreur, ouvrirVue } from './store.js';
import { api, post } from './api.js';

const enc = encodeURIComponent;

async function geste(tache, suite, corps, surChangement) {
  try {
    await post(`/workflow/taches/${enc(tache.id)}/${suite}`, corps);
    surChangement(await api(`/taches/${enc(tache.id)}`));
  } catch (e) { erreur(e.message); }
}

function blocControle(tache, c, surChangement) {
  if (!c) return null;
  const enAttente = c.etat === 'a_envoyer' || c.etat === 'envoye';
  const texte = enAttente ? t('workflow.attente', { titres: c.par.join(', ') })
    : c.etat === 'a_regarder' ? t('workflow.a_regarder', { n: c.refus })
      : c.etat === 'correction' ? t('workflow.correction', { n: c.refus, max: c.max }) : '';
  if (!texte) return null;
  const decider = enAttente || c.etat === 'a_regarder';
  const remarques = h('textarea', { rows: 2, 'aria-label': t('workflow.remarques'), placeholder: t('workflow.remarques'), hidden: true });
  const refuser = h('button', { class: 'btn petit', type: 'button', 'data-id': 'workflow-refuser', onclick: () => {
    if (remarques.hidden) { remarques.hidden = false; remarques.focus(); return; }
    if (remarques.value.trim()) geste(tache, 'refuser', { remarques: remarques.value }, surChangement);
  } }, t('workflow.refuser'));
  const valider = h('button', { class: 'btn primaire', type: 'button', 'data-id': 'workflow-valider', onclick: () => geste(tache, 'valider', {}, surChangement) }, t('workflow.valider'));
  return h('div', { class: 'workflow-controle', 'data-id': 'workflow-controle' }, h('p', null, texte),
    decider ? h('div', { class: 'dlg-actions' }, valider, refuser) : null,
    decider ? remarques : null);
}

function rendre(el, tache, v, surChangement) {
  const recoit = v.recoit_de.length ? h('p', { class: 'workflow-recoit', 'data-id': 'workflow-recoit' },
    t('workflow.recoit', { titres: v.recoit_de.map((r) => r.titre).join(', '), n: v.livrees, total: v.attendues })) : null;
  const chacun = v.recoit_de.length > 1 ? h('label', { class: 'workflow-mode' },
    h('input', { type: 'checkbox', checked: v.mode === 'chacun' ? true : null,
      onchange: (e) => geste(tache, 'reglages', { mode: e.target.checked ? 'chacun' : 'tous' }, surChangement) }),
    ' ', t('workflow.chacun')) : null;
  let consigne = null;
  if (v.ensuite.length || v.controle_par.length) {
    const champ = h('input', { type: 'text', value: v.consigne, 'data-id': 'workflow-consigne', 'aria-label': t('workflow.consigne'),
      placeholder: t('workflow.consigne_aide') });
    consigne = h('div', { class: 'champ workflow-consigne' }, h('label', null, t('workflow.consigne')), champ,
      h('button', { class: 'btn petit', type: 'button', onclick: () => geste(tache, 'reglages', { consigne: champ.value }, surChangement) },
        t('workflow.enregistrer')));
  }
  const voir = v.recoit_de.length || v.ensuite.length || v.controle_par.length ? h('p', null, h('button', { class: 'btn petit', type: 'button', 'data-id': 'workflow-voir',
    onclick: () => ouvrirVue('workflow', tache.id) }, t('workflow.voir'))) : null; // INV-WORKFLOW-7
  remplacer(el, voir, recoit, chacun, blocControle(tache, v.controle, surChangement), consigne);
}

export async function carteWorkflow(el, tache, surChangement) {
  try {
    rendre(el, tache, await api(`/workflow/taches/${enc(tache.id)}`), surChangement);
  } catch (e) { remplacer(el, h('p', { class: 'vide' }, e.message)); }
}
