// Rôle : contenu du déroulant « n sélectionnées », chargé à la première case cochée (INV-REACTIVITE-1) — statut, échéance, étiquettes, envoi à l'IA,
// récapitulatif avant d'appliquer, résultat et annulation en un clic.
// Frontières : appelé par lot.js, qui garde cases, sélection et pastille ; tout changement passe par POST /api/lots (tout ou rien, tâches occupées
// exclues par le serveur, INV-LOT-1). INV-WEB-1 : tout passe par h().
import { t, tn } from './langues.js';
import { h, libelleStatut, libelleBrut, ORDRE_STATUTS } from './dom.js';
import { api } from './api.js';
import { erreur, emit } from './store.js';
import { sel, bulk, clearSelection, majLot } from './lot.js';

async function apercu() {
  if (!bulk.brouillon.statut && !bulk.brouillon.echeance && !bulk.brouillon.plus && !bulk.brouillon.moins) return erreur(t('lot.rien'), 'info');
  try {
    const r = await api('/lots', { methode: 'POST', corps: { taches: [...sel], ...corpsChangement(), apercu: true } });
    bulk.recap = r;
  } catch (e) { return erreur(e.message); }
  majLot();
}
const corpsChangement = () => ({ ...(bulk.brouillon.statut ? { statut: bulk.brouillon.statut } : {}), ...(bulk.brouillon.echeance ? { echeance: bulk.brouillon.echeance } : {}),
  ...(bulk.brouillon.plus || bulk.brouillon.moins ? { etiquettes: { ajouter: bulk.brouillon.plus ? [bulk.brouillon.plus] : [], retirer: bulk.brouillon.moins ? [bulk.brouillon.moins] : [] } } : {}) }); // INV-ETIQUETTE-1
async function appliquer() {
  try {
    const r = await api('/lots', { methode: 'POST', corps: { taches: [...sel], ...corpsChangement() } });
    bulk.dernier = { lot: r.lot, n: r.changees.length, exclues: r.exclues, annule: null };
  } catch (e) { return erreur(e.message); }
  clearSelection(); bulk.recap = null; bulk.brouillon = { statut: '', echeance: '', plus: '', moins: '' }; bulk.ancre = null;
  emit('recharger-arbre'); majLot();
}
// « Confier / Renvoyer à l'IA » en bloc (INV-MAIN-5) : aperçu, puis envoi en file ; les tâches occupées ou sans attente de l'IA sont ignorées.
async function apercuIA() {
  try { bulk.recapIA = await api('/lots/ia', { methode: 'POST', corps: { taches: [...sel], apercu: true } }); } catch (e) { return erreur(e.message); }
  majLot();
}
async function envoyerIA() {
  try {
    const r = await api('/lots/ia', { methode: 'POST', corps: { taches: [...sel], consigne: bulk.consigneIA } });
    bulk.dernier = { lot: null, n: r.envoyees.length, exclues: r.exclues, annule: null, ia: true };
  } catch (e) { return erreur(e.message); }
  clearSelection(); bulk.recap = bulk.recapIA = null; bulk.consigneIA = ''; bulk.ancre = null;
  emit('recharger-arbre'); majLot();
}
async function annuler() {
  const lot = bulk.dernier.lot;
  try {
    const r = await api(`/lots/${lot}/annuler`, { methode: 'POST' });
    bulk.dernier = { ...bulk.dernier, annule: r };
  } catch (e) { return erreur(e.message); }
  emit('recharger-arbre'); majLot();
}

const noms = (l) => l.map((x) => x.titre).join(', ');
export function content() {
  if (!sel.size) {
    if (!bulk.dernier) return [];
    if (bulk.dernier.annule) return [h('span', { class: 'lot-etat' }, t('lot.annule')), bulk.dernier.annule.ignorees.length ? h('span', { class: 'lot-note' }, t('lot.ignorees', { liste: noms(bulk.dernier.annule.ignorees) })) : null, fermer()];
    return [h('span', { class: 'lot-etat', role: 'status' }, tn(bulk.dernier.ia ? 'lot.ia_fait' : 'lot.fait', bulk.dernier.n)),
      bulk.dernier.exclues.length ? h('span', { class: 'lot-note' }, t('lot.exclues', { liste: noms(bulk.dernier.exclues) })) : null,
      bulk.dernier.ia ? null : h('button', { type: 'button', class: 'btn petit', id: 'lot-annuler', onclick: annuler }, t('lot.annuler')), fermer()];
  }
  const compte = h('span', { class: 'lot-n', role: 'status', 'aria-live': 'polite' }, tn('lot.n_selection', sel.size));
  if (bulk.recapIA) {
    return [compte, h('span', { class: 'lot-recap', id: 'lot-ia-recap' }, tn('lot.ia_n', bulk.recapIA.envoyees.length)),
      bulk.recapIA.exclues.length ? h('span', { class: 'lot-note' }, t('lot.exclues', { liste: noms(bulk.recapIA.exclues) })) : null,
      h('input', { type: 'text', class: 'lot-ia-consigne', id: 'lot-ia-consigne', 'aria-label': t('main.consigne'), placeholder: t('main.consigne'), value: bulk.consigneIA, oninput: (e) => { bulk.consigneIA = e.target.value; } }),
      bulk.recapIA.envoyees.length ? h('button', { type: 'button', class: 'btn primaire', id: 'lot-ia-confirmer', onclick: envoyerIA }, t('lot.ia_confirmer')) : null,
      h('button', { type: 'button', class: 'btn petit', onclick: () => { bulk.recapIA = null; majLot(); } }, t('lot.retour'))];
  }
  if (bulk.recap) {
    const vers = [bulk.brouillon.statut ? libelleStatut(bulk.brouillon.statut) : null, bulk.brouillon.echeance ? t('lot.vers_echeance', { date: bulk.brouillon.echeance }) : null, bulk.brouillon.plus ? `+#${bulk.brouillon.plus}` : null, bulk.brouillon.moins ? `−#${bulk.brouillon.moins}` : null].filter(Boolean).join(', ');
    const de = Object.entries(bulk.recap.de).map(([s, k]) => `${k} ${libelleBrut(s)}`).join(', ');
    return [compte, h('span', { class: 'lot-recap', id: 'lot-recap' }, `${tn('lot.n_taches', bulk.recap.retenues.length)} : ${de} → ${vers}`),
      bulk.recap.exclues.length ? h('span', { class: 'lot-note' }, t('lot.exclues', { liste: noms(bulk.recap.exclues) })) : null,
      bulk.recap.retenues.length ? h('button', { type: 'button', class: 'btn primaire', id: 'lot-confirmer', onclick: appliquer }, t('lot.confirmer')) : null,
      h('button', { type: 'button', class: 'btn petit', onclick: () => { bulk.recap = null; majLot(); } }, t('lot.retour'))];
  }
  const choix = h('select', { id: 'lot-statut', 'aria-label': t('lot.statut'), onchange: () => { bulk.brouillon.statut = choix.value; } },
    h('option', { value: '' }, t('lot.garder')), ORDRE_STATUTS.map((s) => h('option', { value: s, ...(s === bulk.brouillon.statut ? { selected: '' } : {}) }, libelleStatut(s))));
  const date = h('input', { type: 'date', id: 'lot-echeance', 'aria-label': t('lot.echeance'), value: bulk.brouillon.echeance, onchange: () => { bulk.brouillon.echeance = date.value; } });
  const etiq = (id, cle, cleBrouillon) => h('input', { type: 'text', id, class: 'lot-etiq', list: 'lot-etiq-liste', maxlength: 31, autocomplete: 'off', 'aria-label': t(cle), placeholder: t(cle), value: bulk.brouillon[cleBrouillon], onchange: (e) => { bulk.brouillon[cleBrouillon] = e.target.value.trim().replace(/^#/, ''); } });
  return [compte, choix, date, etiq('lot-plus', 'lot.etiq_poser', 'plus'), etiq('lot-moins', 'lot.etiq_retirer', 'moins'), completionTardive('lot-etiq-liste'),
    h('button', { type: 'button', class: 'btn primaire', id: 'lot-appliquer', onclick: apercu }, t('lot.appliquer')),
    h('button', { type: 'button', class: 'btn', id: 'lot-ia', title: t('lot.ia_titre'), onclick: apercuIA }, t('lot.ia')),
    h('button', { type: 'button', class: 'btn petit', onclick: () => { clearSelection(); bulk.recap = bulk.recapIA = null; majLot(); } }, t('lot.vider'))];
}
const fermer = () => h('button', { type: 'button', class: 'btn-discret', 'aria-label': t('lot.fermer'), onclick: () => { bulk.dernier = null; majLot(); } }, '×');
function completionTardive(id) {
  const c = h('span');
  import('./etiquettes.js').then((m) => c.replaceChildren(m.completion(id)));
  return c;
}
