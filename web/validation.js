// Rôle : réglage « Validation » d'un projet (manuelle / automatique / intégrale), partagé par la note contexte.md, l'en-tête du projet (cascade) et la mention des Réglages.
// Frontières : POST /validation-auto/reglage, GET /validation-auto/reglage et /perimetres ; la décision de clôture vit au serveur (validation_auto.py).
// Invariant : INV-VALID-2 (l'accord est un geste humain confirmé, tracé dans le contexte ; automatique et intégrale demandent confirmation).
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';

const MODES = ['manuelle', 'automatique', 'integrale'];
const CONFIRMER = { automatique: 'note_vue.confirmer_auto', integrale: 'note_vue.confirmer_integrale' };

// `reglage` = { mode, accord } ; `apres(reponse)` reçoit le réglage posé par le serveur.
export function selecteurValidation(conteneur, reglage, apres) {
  const mode = MODES.includes(reglage?.mode) ? reglage.mode : '';
  const choix = h('select', { 'aria-label': t('note_vue.validation_aria'), 'data-validation': '' },
    h('option', { value: '' }, t('note_vue.validation_heritee')),
    ...MODES.map((m) => h('option', { value: m }, t(`note_vue.validation_${m}`))));
  choix.value = mode;
  choix.onchange = async () => {
    const v = choix.value;
    if (!v || (CONFIRMER[v] && !confirm(t(CONFIRMER[v])))) { choix.value = mode; return; }
    try { apres(await post('/validation-auto/reglage', { conteneur, mode: v })); } catch (e) { erreur(e.message); choix.value = mode; }
  };
  return h('label', { class: 'n-validation', title: reglage?.accord || t('note_vue.cloture_titre') }, choix);
}

// En-tête d'un projet (cascade) : réglage lu au changement de nœud seulement.
let vu = null;
export async function majValidationConteneur(zone, cont) {
  const cible = cont?.type === 'conteneur' ? cont.id : null;
  if (cible === vu) return;
  vu = cible; remplacer(zone);
  if (!cible) return;
  const poser = (r) => { if (vu === cible) remplacer(zone, selecteurValidation(cible, r, poser)); };
  try { poser(await api(`/validation-auto/reglage?conteneur=${encodeURIComponent(cible)}`)); } catch (e) { erreur(e.message); }
}

// Réglages : projets qui clôturent sans l'utilisateur (automatique, intégrale).
export function sectionValidationPerimetres() {
  const liste = h('ul', { class: 'rg-perimetres', 'data-id': 'validation-perimetres' });
  api('/validation-auto/perimetres').then((l) => remplacer(liste, l.length
    ? l.map((p) => h('li', { 'data-conteneur': p.conteneur, title: p.accord || null }, `${p.titre} — ${t(`note_vue.validation_${p.mode}`)}`))
    : h('li', { class: 'vide' }, t('validation.aucun_perimetre')))).catch((e) => erreur(e.message));
  return liste;
}
