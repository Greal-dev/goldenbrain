// Rôle : contenu du déroulant « Incidents », chargé juste après l'arbre (INV-REACTIVITE-1) — jauge par compte, liste datée (moteur, cause
// lisible, action de GoldenBrain, geste proposé), INV-INCIDENT-1.
// Frontières : appelé par incidents.js ; lit GET /api/incidents et GET /api/economie, aucun geste automatique. INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { ouvrir, erreur } from './store.js';
import { api } from './api.js';
import { t, LOCALE } from './langues.js';
import { quand } from './incidents.js';

const enc = encodeURIComponent;

// Jauge par compte : épuisé jusqu'à l'heure de reprise, sinon la fenêtre la plus entamée.
function jauge(eco, epuises) {
  const comptes = Object.keys(eco.quotas || {});
  return h('ul', { class: 'inc-jauge', 'data-id': 'inc-jauge' }, comptes.map((c) => {
    if (epuises[c]) return h('li', { class: 'epuise' }, h('b', null, c), ' ' + t('incidents.epuise', { date: quand(epuises[c]) }));
    const f = (eco.quotas[c] || []).reduce((a, x) => (!a || x.part > a.part ? x : a), null);
    if (!f) return h('li', null, h('b', null, c), ' ' + t('incidents.disponible'));
    return h('li', null, h('b', null, c), ' : ', h('meter', { min: 0, max: 1, value: f.part, high: 0.8 }),
      ' ' + t('incidents.utilise', { part: Math.round(f.part * 100), date: new Date(f.renouvellement * 1000).toLocaleString(LOCALE) }));
  }));
}

export async function fillIncidents(corps, der) {
  try {
    const [d, eco] = await Promise.all([api('/incidents?limite=50'), api('/economie')]);
    if (!der.ouvert()) return;
    remplacer(corps, h('h4', null, t('incidents.comptes')), jauge(eco, d.epuises || {}),
      h('h4', null, t('incidents.derniers')),
      d.incidents.length ? h('ul', { class: 'inc-liste', 'data-id': 'inc-liste' }, d.incidents.map((i) => h('li', { class: i.clos ? 'clos' : '', title: i.motif },
        h('span', { class: 'note' }, (i.role !== 'tache' ? t('incidents.ligne_role', { date: quand(i.date), assistant: i.harnais, role: i.role }) : t('incidents.ligne', { date: quand(i.date), assistant: i.harnais }))),
        h('a', { href: `#t=${enc(i.tache)}`, onclick: (e) => { e.preventDefault(); ouvrir(i.tache); } }, i.titre),
        h('div', null, h('b', null, i.libelle), ' — ' + t('incidents.action', { action: i.action })),
        h('div', { class: 'note' }, t('incidents.geste', { geste: i.geste })))))
        : h('p', { class: 'note' }, t('incidents.aucun')));
  } catch (e) { erreur(e.message); }
}
