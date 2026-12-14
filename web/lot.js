// Rôle : modification en bloc des tâches de la vue principale — cases à cocher, sélection par étendue (Maj+clic),
// « tout sélectionner » (tâches affichées seulement), pastille et déroulant (INV-DEROULANT-1) ; son contenu (actions, récapitulatif, annulation)
// est dans bulk-panel.js, chargé à la première case cochée (INV-REACTIVITE-1).
// Frontières : l'état de sélection est local à l'affichage ; tout changement passe par POST /api/lots (tout ou rien,
// tâches occupées exclues par le serveur, INV-LOT-1) ; aucune sélection ne survit à ce qui n'est plus affiché.
import { t, tn } from './langues.js';
import { h, remplacer } from './dom.js';
import { erreur } from './store.js';
import { charger } from './paresseux.js';
import { deroulant } from './deroulant.js';

export const sel = new Set();
// État partagé avec bulk-panel.js : dernière case cochée, changement en préparation, récapitulatifs, dernier lot appliqué.
export const bulk = { ancre: null, brouillon: { statut: '', echeance: '', plus: '', moins: '' }, recap: null, recapIA: null, consigneIA: '', dernier: null };
let barre = null, tete = null, visibles = () => [];

const ids = () => visibles().map((c) => c.dataset.id);
function pousser() { majLot(); }

/** Vide la sélection et décoche les cases affichées. */
export function clearSelection() { sel.clear(); for (const c of visibles()) c.checked = false; }

export function caseLigne(n) {
  const c = h('input', { type: 'checkbox', class: 'c-sel', 'data-id': n.id, 'aria-label': t('lot.case', { titre: n.titre }), ...(sel.has(n.id) ? { checked: '' } : {}) });
  c.addEventListener('click', (e) => {
    e.stopPropagation();
    const tous = ids();
    if (e.shiftKey && bulk.ancre && tous.includes(bulk.ancre)) { // étendue entre la dernière case cochée et celle-ci
      const [a, b] = [tous.indexOf(bulk.ancre), tous.indexOf(n.id)].sort((x, y) => x - y);
      for (const i of tous.slice(a, b + 1)) { if (c.checked) sel.add(i); else sel.delete(i); }
      for (const x of visibles()) x.checked = sel.has(x.dataset.id);
    } else if (c.checked) sel.add(n.id); else sel.delete(n.id);
    bulk.ancre = n.id; bulk.recap = bulk.recapIA = null;
    pousser();
  });
  return c;
}
export function basculerSel(id) {
  if (sel.has(id)) sel.delete(id); else sel.add(id);
  bulk.ancre = id; bulk.recap = null;
  for (const x of visibles()) if (x.dataset.id === id) x.checked = sel.has(id);
  pousser();
}
export function caseTout(fournisseur) {
  visibles = fournisseur;
  tete = h('input', { type: 'checkbox', class: 'c-sel-tout', 'aria-label': t('lot.tout'), title: t('lot.tout'),
    onclick: (e) => { e.stopPropagation(); const v = tete.checked; for (const c of visibles()) { c.checked = v; if (v) sel.add(c.dataset.id); else sel.delete(c.dataset.id); } bulk.recap = null; pousser(); } });
  return tete;
}

// INV-DEROULANT-1 : une pastille « n sélectionnées » déroule les actions ; épinglée dès la première case cochée (un clic dans la liste
// ne la referme pas), elle se replie quand la sélection se vide. Le résultat (et « Annuler ce changement ») reste à la pastille.
let der = null, pastille = null;
export const barreLot = () => {
  pastille = h('button', { type: 'button', class: 'btn petit lot-pastille', id: 'btn-lot' });
  barre = h('div', { class: 'panneau lot-barre', id: 'panneau-lot', role: 'region', 'aria-label': t('lot.barre'), hidden: true });
  der = deroulant({ bouton: pastille, panneau: barre, titre: t('lot.barre'), remplir: (corps) => charger('bulk-panel').then((m) => remplacer(corps, m.content())).catch((e) => erreur(e.message)) });
  return h('span', { class: 'lot-zone', hidden: true }, pastille, barre);
};
// Rien d'invisible n'est modifié : une tâche repliée ou filtrée quitte la sélection.
export function majLot() {
  if (!barre) return;
  const vis = new Set(ids());
  for (const i of sel) if (!vis.has(i)) sel.delete(i);
  if (tete) { const k = vis.size ? [...vis].filter((i) => sel.has(i)).length : 0; tete.checked = k > 0 && k === vis.size; tete.indeterminate = k > 0 && k < vis.size; }
  if (bulk.recap && bulk.recap.retenues.length + bulk.recap.exclues.length !== sel.size) bulk.recap = null;
  if (bulk.recapIA && bulk.recapIA.envoyees.length + bulk.recapIA.exclues.length !== sel.size) bulk.recapIA = null;
  const rien = !sel.size && !bulk.dernier;
  pastille.parentElement.hidden = rien;
  pastille.textContent = sel.size ? tn('lot.n_selection', sel.size) : t('lot.barre');
  if (rien) { der.fermer(); return; }
  if (!der.ouvert()) der.epingler(true); else der.redessiner();
}
