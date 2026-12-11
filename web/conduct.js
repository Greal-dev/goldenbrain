// Rôle : agent de conduite — sélecteur sur l'en-tête d'une tâche et section « Agent par défaut » des Réglages.
// Frontières : GET/PUT /api/conduct et POST /api/taches/<id>/agent ; le serveur valide (conduite + actif) et reste maître.
// INV-CONDUCT-1, INV-CONDUCT-2 : effet au tour suivant ; aucun héritage du parent.
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { emit, erreur } from './store.js';
import { t } from './langues.js';

let zone = null;

const nomDe = (s, id) => s.agents.find((a) => a.id === id)?.nom || id;

// Agents proposés : les actifs, plus l'agent courant même inactif (pour qu'il reste visible).
function options(s, courant) {
  const liste = s.agents.filter((a) => a.actif || a.id === courant);
  return liste.map((a) => ({ valeur: a.id, libelle: a.actif ? a.nom : t('conduct.inactif', { nom: a.nom }) }));
}

async function regler(defaut) {
  try { remplir(await api('/conduct', { methode: 'PUT', corps: { default: defaut } })); } catch (e) { erreur(e.message); recharger(); }
}

function remplir(s) {
  emit('resume', ['conduct', s.default ? nomDe(s, s.default) : t('conduct.sans')]);
  if (!zone) return;
  const opts = [{ valeur: '', libelle: t('conduct.sans') }, ...options(s, s.default)];
  remplacer(zone,
    h('label', { class: 'cd-defaut' }, h('b', null, t('conduct.sect_titre')), ' ',
      h('select', { 'data-id': 'cd-defaut', 'aria-label': t('conduct.sect_titre'), onchange: (e) => regler(e.target.value) },
        opts.map((o) => h('option', { value: o.valeur, selected: o.valeur === (s.default || '') ? true : null }, o.libelle)))),
    h('p', { class: 'note', 'data-id': 'cd-aide' }, t('conduct.sect_aide')));
}

export function recharger() {
  if (zone?.isConnected) api('/conduct').then(remplir).catch((e) => erreur(e.message));
}

export function sectionConduct() {
  zone = h('div', { 'data-id': 'conduct' }, h('p', { class: 'note' }, t('conduct.lecture')));
  queueMicrotask(recharger);
  return [h('h3', null, t('conduct.titre')), zone];
}

// Agent d'une tâche : sa fiche porte `agent:` ; « Sans agent » suit l'agent par défaut.
export function selecteurConduct(tk, surTache) {
  const courant = String(tk.frontmatter?.agent ?? '').trim();
  const sel = h('select', { 'data-id': 'cd-tache', 'aria-label': t('conduct.tache_titre'),
    onchange: async (e) => {
      try { surTache(await post(`/taches/${encodeURIComponent(tk.id)}/agent`, { agent: e.target.value || null })); } catch (x) { erreur(x.message); }
    } }, h('option', { value: '', selected: true }, t('conduct.sans')));
  api('/conduct').then((s) => {
    sel.replaceChildren(h('option', { value: '', selected: courant ? null : true }, t('conduct.sans')),
      ...options(s, courant).map((o) => h('option', { value: o.valeur, selected: o.valeur === courant ? true : null }, o.libelle)));
  }).catch((e) => erreur(e.message));
  return h('label', { class: 'cd-tache', title: t('conduct.tache_titre') }, `${t('conduct.tache')} `, sel);
}
