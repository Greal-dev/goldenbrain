// Rôle : « Préférences apprises » — section des Réglages : la proposition du jour (approuver, corriger, rejeter) et les préférences actives (effacer).
// Frontières : GET /api/manager/supervision/profil/preferences, POST .../proposee/approuver|rejeter, POST .../effacer ; le choix des
//        candidates et la garde (droit, irréversible, argent, tiers, publication) sont au serveur (preferences.py). INV-PREFERENCES-1, INV-PREFERENCES-2.
// INV-WEB-1 : tout texte passe par h() ; INV-LANGUE-1 : libellés aux dictionnaires (préfixe profil.pref_).
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';

const BASE = '/manager/supervision/profil/preferences';

export function sectionPreferences() {
  const zone = h('div', { class: 'rg-preferences', 'data-id': 'preferences' }, h('p', { class: 'note' }, t('profil.pref_lecture')));
  const geste = async (chemin, corps) => {
    try { dessiner(await api(chemin, { methode: 'POST', corps })); } catch (e) { erreur(e.message); }
  };
  const proposition = (p) => {
    const champ = h('textarea', { 'data-id': 'pref-texte', rows: 3, spellcheck: 'false', 'aria-label': t('profil.pref_proposee') });
    champ.value = p.texte;
    return h('div', { class: 'carte', 'data-id': 'pref-proposee' },
      h('p', null, h('b', null, t('profil.pref_proposee')), ' ', t(p.source === 'lecons' ? 'profil.pref_source_lecons' : 'profil.pref_source_decisions', { n: p.n })),
      champ,
      h('button', { class: 'btn', type: 'button', 'data-id': 'pref-approuver',
        onclick: () => geste(`${BASE}/proposee/approuver`, { texte: champ.value }) }, t('profil.pref_approuver')), ' ',
      h('button', { class: 'btn', type: 'button', 'data-id': 'pref-rejeter',
        onclick: () => geste(`${BASE}/proposee/rejeter`) }, t('profil.pref_rejeter')));
  };
  const dessiner = (p) => remplacer(zone,
    p.observer ? null : h('p', { class: 'note', 'data-id': 'pref-pause' }, t('profil.pref_pause')),
    p.proposee ? proposition(p.proposee) : h('p', { class: 'note', 'data-id': 'pref-aucune' }, t('profil.pref_aucune')),
    p.actives.length
      ? h('ul', { 'data-id': 'pref-actives' }, p.actives.map((x) => h('li', null, x, ' ',
        h('button', { class: 'btn', type: 'button', 'data-id': 'pref-effacer', onclick: () => {
          if (confirm(t('profil.pref_confirmer_effacer'))) geste(`${BASE}/effacer`, { texte: x });
        } }, t('profil.pref_effacer')))))
      : h('p', { class: 'note', 'data-id': 'pref-vide' }, t('profil.pref_vide')),
    p.refusees.length ? h('p', { class: 'note', 'data-id': 'pref-refusees' }, t('profil.pref_refusees', { n: p.refusees.length })) : null);
  api(BASE).then(dessiner).catch((e) => erreur(e.message));
  return zone;
}
