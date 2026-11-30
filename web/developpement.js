// Rôle : réglage « Développement » d'un projet (tâches séparées / tâche unique + journal) dans l'en-tête de la cascade,
// accès au journal, aperçu puis geste « Mutualiser les tâches de ce projet », « Défaire la mutualisation ».
// Frontières : GET /developpement, POST /developpement/reglage, GET|POST /developpement/mutualisation, POST …/defaire ;
// le classement et les écritures vivent au serveur (tache_unique.py, mutualisation.py).
// Invariants : INV-UNIQUE-1, INV-UNIQUE-2, INV-EXEC-5 (chaque geste est confirmé par l'utilisateur).
import { h, remplacer, libelleStatut } from './dom.js';
import { api, post } from './api.js';
import { erreur, emit, ouvrir, ouvrirNote } from './store.js';
import { formulaire } from './dialogue.js';
import { info } from './info.js';
import { t } from './langues.js';

const MODES = { normal: 'developpement.mode_normal', 'tache-unique': 'developpement.mode_unique' };

function selecteur(r, poser) {
  const choix = h('select', { 'aria-label': t('developpement.aria'), 'data-developpement': '' },
    h('option', { value: '' }, t('developpement.herite')),
    ...Object.entries(MODES).map(([v, cle]) => h('option', { value: v }, t(cle))));
  choix.value = r.mode || '';
  choix.onchange = async () => {
    const v = choix.value;
    if (!v || (v === 'tache-unique' && !confirm(t('developpement.confirmer')))) { choix.value = r.mode || ''; return; }
    try { poser(await post('/developpement/reglage', { conteneur: r.conteneur, mode: v })); emit('recharger'); } catch (e) { erreur(e.message); choix.value = r.mode || ''; }
  };
  return h('label', { class: 'n-developpement', title: r.accord || t('developpement.titre') }, choix);
}

const liste = (cle, items, motif = false) => (items.length ? h('details', { 'data-genre': cle },
  h('summary', null, t(`developpement.${cle}`, { n: items.length })),
  h('ul', null, items.map((x) => h('li', null, x.titre, ' · ', libelleStatut(x.statut), motif ? ` · ${t(`developpement.motif_${x.motif}`)}` : '')))) : null);

async function mutualiser(r, poser) {
  let p;
  try { p = await api(`/developpement/mutualisation?conteneur=${encodeURIComponent(r.conteneur)}`); } catch (e) { erreur(e.message); return; }
  const n = p.archiver.length + p.convertir.length + p.questions.length;
  const comptes = Object.entries(p.comptes).map(([s, k]) => `${libelleStatut(s)} ${k}`).join(', ');
  const corps = h('div', { class: 'mutualisation', 'data-id': 'mutualisation-apercu' },
    h('p', null, t('developpement.comptes', { liste: comptes || '—' })),
    n ? null : h('p', null, t('developpement.rien')),
    liste('archiver', p.archiver), liste('convertir', p.convertir), liste('questions', p.questions), liste('laisser', p.laisser, true));
  const ok = await formulaire({ titre: t('developpement.mutualiser'), texte: t('developpement.apercu_texte'), corps, large: true,
    valider: n ? t('developpement.mutualiser_court') : t('dialogue.valider') });
  if (!ok || !n) return;
  try {
    const fin = await post('/developpement/mutualisation', { conteneur: r.conteneur });
    info(t('developpement.fait', { n: fin.total, m: fin.laissees }));
    emit('recharger');
    poser(await api(`/developpement?conteneur=${encodeURIComponent(r.conteneur)}`));
  } catch (e) { erreur(e.message); }
}

async function defaire(r, poser) {
  if (!confirm(t('developpement.defaire_confirmer'))) return;
  try {
    const fin = await post('/developpement/mutualisation/defaire', { conteneur: r.conteneur });
    info(t('developpement.defait', { n: fin.total }));
    emit('recharger');
    poser(await api(`/developpement?conteneur=${encodeURIComponent(r.conteneur)}`));
  } catch (e) { erreur(e.message); }
}

function rendu(r, poser) {
  const ici = r.perimetre && r.perimetre === r.conteneur;
  return [selecteur(r, poser),
    r.journal ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'journal-dev', title: t('developpement.journal_titre'), onclick: () => ouvrirNote(r.journal) }, t('developpement.journal')) : null,
    r.tache ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'tache-unique', onclick: () => ouvrir(r.tache) }, r.titre_tache) : null,
    ici ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'mutualiser', title: t('developpement.mutualiser'), onclick: () => mutualiser(r, poser) }, t('developpement.mutualiser_court')) : null,
    ici && r.mutualisation?.annulable ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'defaire-mutualisation', onclick: () => defaire(r, poser) }, t('developpement.defaire')) : null];
}

// En-tête d'un projet (cascade) : réglage lu au changement de nœud seulement (comme la validation).
let vu = null;
export async function majDeveloppementConteneur(zone, cont) {
  const cible = cont?.type === 'conteneur' ? cont.id : null;
  if (cible === vu) return;
  vu = cible; remplacer(zone);
  if (!cible) return;
  const poser = (r) => { if (vu === cible) remplacer(zone, rendu(r, poser)); };
  try { poser(await api(`/developpement?conteneur=${encodeURIComponent(cible)}`)); } catch (e) { erreur(e.message); }
}
