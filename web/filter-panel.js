// Rôle : contenu du déroulant « Filtres et regroupement », chargé juste après l'arbre (INV-REACTIVITE-1) — statuts, listes, cases, remise à zéro.
// Frontières : appelé par filtres.js, qui garde l'état, le calcul et la pastille ; aucun appel au serveur. INV-WEB-1 : tout passe par h().
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { S, cleNoeud, parcourir } from './store.js';
import { NATURES, libelleNature } from './nature-tags.js';
import { filterState, changer, STATUTS_COURTS, comptesStatut, basculerStatut, effacerStatuts, razFiltres } from './filtres.js';

const ECHEANCES = [['', t('filtres.toutes')], ['retard', t('filtres.en_retard')], ['semaine', t('filtres.cette_semaine')]];
const GROUPES = [['', t('filtres.g_arbre')], ['statut', t('filtres.g_statut')], ['priorite', t('filtres.g_priorite')], ['projet', t('filtres.g_projet')], ['echeance', t('filtres.g_echeance')], ['etiquette', t('filtres.g_etiquette')]];
const TRIS = [['arbre', t('filtres.tri_arbre')], ['priorite', t('filtres.tri_priorite')]];

function liste(id, libelle, options, val, quand) {
  const sel = h('select', { id, onchange: () => quand(sel.value) }, options.map(([k, l]) => h('option', { value: k, ...(k === val ? { selected: '' } : {}) }, l)));
  return h('label', { class: 'f-champ', for: id }, h('span', null, libelle), sel);
}
function coche(id, libelle, val, quand) {
  const c = h('input', { type: 'checkbox', id, ...(val ? { checked: '' } : {}), onchange: () => quand(c.checked) });
  return h('label', { class: 'f-coche', for: id }, c, h('span', null, libelle));
}

export function fillFilters(corps) {
  const F = filterState();
  const foc = corps.contains(document.activeElement) ? document.activeElement : null;
  const reperer = foc && (foc.id ? `#${foc.id}` : foc.dataset.statut ? `[data-statut="${foc.dataset.statut}"]` : null);
  const portees = [['', t('filtres.toutes')]];
  for (const x of parcourir(S.arbre)) if (x.type === 'casquette' || x.type === 'conteneur') portees.push([cleNoeud(x), x.titre]);
  const harnais = ['', ...new Set([...parcourir(S.arbre)].filter((x) => x.type === 'tache' && x.harnais).map((x) => x.harnais))].map((k) => [k, k || t('filtres.tous')]);
  const etiqs = ['', ...new Set([...parcourir(S.arbre)].flatMap((x) => (x.type === 'tache' ? x.etiquettes || [] : [])))].sort().map((k) => [k, k ? `#${k}` : t('filtres.toutes')]);
  const comptes = comptesStatut(S.arbre);
  remplacer(corps,
    h('div', { class: 'f-statuts', role: 'group', 'aria-label': t('filtres.statut') }, STATUTS_COURTS.map(([k, l]) => h('button', {
      type: 'button', class: `f-st bs-${k}`, 'aria-pressed': String(F.statuts.includes(k)), 'data-statut': k,
      onclick: () => basculerStatut(k),
    }, l, ' ', h('span', { class: 'n' }, comptes[k] || 0)))),
    F.statuts.length ? h('button', { type: 'button', class: 'btn-discret', id: 'f-st-raz', onclick: effacerStatuts }, t('filtres.effacer_statuts')) : null,
    h('div', { class: 'f-grille' },
      liste('f-priorite', t('filtres.priorite'), [['', t('filtres.toutes')], ['haute', t('filtres.haute')], ['moyenne', t('filtres.moyenne')], ['basse', t('filtres.basse')], ['aucune', t('filtres.sans_priorite')]], F.priorite, (v) => changer({ priorite: v })),
      liste('f-echeance', t('filtres.echeance'), ECHEANCES, F.echeance, (v) => changer({ echeance: v })),
      liste('f-portee', t('filtres.portee'), portees, F.portee, (v) => changer({ portee: v })),
      liste('f-harnais', t('filtres.assistant'), harnais, F.harnais, (v) => changer({ harnais: v })),
      liste('f-executant', t('filtres.executant'), [['', t('filtres.toutes')], ['humain', t('filtres.par_moi')], ['ia', t('filtres.par_ia')]], F.executant, (v) => changer({ executant: v })),
      liste('f-nature', t('lignes.nature'), [['', t('filtres.toutes')], ...NATURES.map((g) => [g, libelleNature(g)])], F.nature, (v) => changer({ nature: v })),
      ...(etiqs.length > 1 || F.etiquette ? [liste('f-etiquette', t('filtres.etiquette'), etiqs, F.etiquette, (v) => changer({ etiquette: v }))] : []),
      liste('f-groupe', t('filtres.grouper'), GROUPES, F.groupe, (v) => changer({ groupe: v })),
      liste('f-tri', t('filtres.trier'), TRIS, F.tri, (v) => changer({ tri: v }))),
    h('div', { class: 'f-pied' },
      coche('f-ia', t('filtres.ia_travail'), F.ia, (v) => changer({ ia: v })),
      coche('f-attend', t('filtres.attend'), F.attend, (v) => changer({ attend: v })),
      coche('f-routines', t('filtres.routines'), F.routines, (v) => changer({ routines: v })),
      coche('f-amoi', t('filtres.a_moi'), S.filtreAMoi, (v) => { S.filtreAMoi = v; changer({}); }),
      h('button', { type: 'button', class: 'btn petit', id: 'f-raz', onclick: razFiltres }, t('filtres.raz'))));
  if (reperer) corps.querySelector(reperer)?.focus();
}
