// Rôle : section « Dictée » des Réglages (INV-DICTEE-1) : état des voies (locale opérationnelle, navigateur seul,
// indisponible), commande du programme local, « Enregistrer », « Tester », « Comment installer » (guide).
// Frontières : GET|PUT /api/dictee/reglage (le serveur écrit `[dictee] commande` de config.toml) et POST /api/dictee/tester
// (une seconde de silence passée à la commande) ; réservé au poste, refusé à un agent. Chargé à l'ouverture des Réglages.
import { h } from './dom.js';
import { t } from './langues.js';
import { api, post } from './api.js';
import { ouvrirGuide } from './guide.js';

const EXEMPLE = 'whisper-cli -m ~/whisper.cpp/models/ggml-base.bin -l {langue} -nt -f {fichier}';

export function sectionDictee() {
  const etat = h('p', { class: 'note', 'data-id': 'dictee-etat', 'aria-live': 'polite' });
  const resultat = h('p', { class: 'note', 'data-id': 'dictee-resultat', 'aria-live': 'polite' });
  const champ = h('input', { type: 'text', class: 'dictee-commande', 'data-id': 'dictee-commande', spellcheck: 'false', autocomplete: 'off',
    placeholder: EXEMPLE, translate: 'no', 'aria-label': t('dictee.commande') });
  const navigateur = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  const montrer = (d) => {
    const e = d.locale ? (d.programme ? 'locale' : 'introuvable') : navigateur ? 'navigateur' : 'aucune';
    etat.dataset.etat = e;
    etat.textContent = t(`dictee.etat_${e}`);
  };
  const ecrire = (cle, params) => { resultat.textContent = t(cle, params); };
  const tester = h('button', { class: 'btn', type: 'button', 'data-id': 'dictee-tester', onclick: async () => {
    tester.disabled = true;
    ecrire('dictee.test_en_cours');
    try {
      const r = await post('/dictee/tester', { commande: champ.value });
      ecrire('dictee.test_ok', { s: r.duree, texte: r.texte || t('dictee.test_vide') });
    } catch (e) { ecrire('dictee.test_echec', { motif: e.message }); } finally { tester.disabled = false; }
  } }, t('dictee.tester'));
  const enregistrer = h('button', { class: 'btn primaire', type: 'button', 'data-id': 'dictee-enregistrer', onclick: async () => {
    try { const d = await api('/dictee/reglage', { methode: 'PUT', corps: { commande: champ.value } }); champ.value = d.commande; montrer(d); ecrire('dictee.enregistre'); }
    catch (e) { ecrire('dictee.test_echec', { motif: e.message }); }
  } }, t('dictee.enregistrer'));
  api('/dictee/reglage').then((d) => { champ.value = d.commande; montrer(d); }).catch((e) => { etat.textContent = e.message; });
  return h('div', { class: 'dictee-reglage', 'data-id': 'dictee-reglage' }, etat,
    h('label', null, t('dictee.commande'), ' ', champ),
    h('p', { class: 'note' }, t('dictee.commande_aide')),
    h('div', { class: 'rg-mode' }, enregistrer, tester,
      h('button', { class: 'btn', type: 'button', 'data-id': 'dictee-guide', onclick: () => ouvrirGuide('dictee-whisper') }, t('dictee.comment_installer'))),
    resultat);
}
