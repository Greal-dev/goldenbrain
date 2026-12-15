// Barre IA du fichier ouvert dans le lecteur (INV-LECTEUR-IA-1) : une proposition par POST /lecteur/ia, affichée en différence ;
// elle n'est écrite que sur « Appliquer » (PUT /lecteur/edition, contrôle mtime_ns, INV-NOTE-2) et reste annulable d'une étape
// (réécriture de la version lue avant l'application).
// Frontières : rien n'est écrit sans geste ; l'écriture et la co-édition restent dans lecteur.js (deps.ecrire), jamais ici.
import { h, remplacer } from './dom.js';
import { post } from './api.js';
import { rendreMd } from './md.js';
import { difference } from './notes_ia.js';
import { t } from './langues.js';

const GESTES = [['reformuler', t('notes_chat.reformuler')], ['reorganiser', t('notes_chat.reorganiser')], ['resumer', t('notes_chat.resumer')]];
const LIBELLE = Object.fromEntries([...GESTES, ['libre', t('notes_chat.libre')]]);

// `deps` : { modifie() : vrai si le texte saisi n'est pas enregistré ; ecrire(contenu, mtime_ns) : écrit et rend le document ; erreur(msg) }
export function creerBarreIA(i, deps) {
  const zone = h('div', { class: 'chat-zone', 'aria-live': 'polite', 'data-id': 'lecteur-ia-zone' });
  const champ = h('input', { type: 'text', class: 'chat-champ', 'data-id': 'lecteur-ia-consigne', maxlength: 2000,
    placeholder: t('notes_chat.placeholder'), 'aria-label': t('notes_chat.champ_aria') });
  const pied = h('div', { class: 'chat-gestes', 'data-id': 'lecteur-ia-pied' }); // « Annuler » tant qu'une version antérieure existe
  const fermer = () => remplacer(zone);
  const bouton = (txt, f, cls = '', attrs = {}) => h('button', { class: `btn petit ${cls}`.trim(), type: 'button', onclick: f, ...attrs }, txt);
  const erreurDe = (e) => (e.statut === 409 ? t('lecteur.edition_conflit') : e.message);
  let seq = 0, avant = null; // avant : { contenu, mtime_ns } de la version à rétablir

  function tete(action, r) {
    const cout = r.cout == null ? t('notes_chat.cout_inconnu') : t('notes_chat.cout', { cout: r.cout.toFixed(4) });
    return h('div', { class: 'ia-tete' }, h('b', null, LIBELLE[action]), h('span', { class: 'ia-cout' }, `${cout} · ${r.harnais}${r.modele ? ' / ' + r.modele : ''}`));
  }

  function majPied() {
    pied.replaceChildren(...(avant ? [bouton(t('notes_chat.annuler_modif'), defaire, '', { 'data-id': 'lecteur-ia-annuler' })] : []));
  }

  async function defaire(ev) {
    if (!avant) return;
    ev.target.disabled = true;
    try { await deps.ecrire(avant.contenu, avant.mtime_ns); avant = null; majPied(); fermer(); }
    catch (e) { deps.erreur(erreurDe(e)); ev.target.disabled = false; }
  }

  function montrerRetouche(action, r) {
    const appliquer = async (b) => {
      if (deps.modifie()) { deps.erreur(t('lecteur.ia_local')); return; }
      b.disabled = true;
      try {
        const doc = await deps.ecrire(r.nouveau, r.mtime_ns); // r.mtime_ns : version sur laquelle la proposition repose
        avant = { contenu: r.contenu, mtime_ns: doc.mtime_ns };
        majPied();
        remplacer(zone, h('div', { class: 'ia-fait', 'data-id': 'lecteur-ia-fait' }, h('span', null, t('notes_chat.appliquee')), bouton(t('notes_chat.fermer'), fermer)));
      } catch (e) { deps.erreur(erreurDe(e)); b.disabled = false; }
    };
    const ok = bouton(t('notes_chat.appliquer'), () => appliquer(ok), 'primaire', { 'data-id': 'lecteur-ia-appliquer' });
    remplacer(zone, h('div', { class: 'ia-prop', 'data-id': 'lecteur-ia-prop' }, tete(action, r),
      difference(r.original, r.proposition) || rendreMd(h('div', { class: 'md' }), r.proposition),
      h('div', { class: 'note-gestes' }, bouton(t('notes_chat.refuser'), fermer), ok)));
  }

  async function lancer(action) {
    const consigne = champ.value.trim();
    if (action === 'libre' && !consigne) { champ.focus(); return; }
    if (deps.modifie()) { deps.erreur(t('lecteur.ia_local')); return; }
    const mon = ++seq;
    remplacer(zone, h('div', { class: 'ia-prop' }, h('div', { class: 'ia-tete' }, h('b', null, LIBELLE[action]), h('span', null, t('notes_chat.en_cours')))));
    try {
      const r = await post('/lecteur/ia', { chemin: i.chemin, action, consigne });
      if (mon !== seq) return; // une demande plus récente
      champ.value = '';
      if (r.erreur) remplacer(zone, h('div', { class: 'ia-prop' }, tete(action, r), h('p', { class: 'erreur' }, r.erreur), h('div', { class: 'note-gestes' }, bouton(t('notes_chat.fermer'), fermer))));
      else montrerRetouche(action, r);
    } catch (e) { if (mon === seq) { fermer(); deps.erreur(e.message); } }
  }

  champ.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); lancer('libre'); } });
  const barre = h('div', { class: 'chat-barre', role: 'toolbar', 'aria-label': t('notes_chat.barre') },
    h('div', { class: 'chat-gestes' }, ...GESTES.map(([a, lib]) => h('button', { class: 'btn petit', type: 'button', 'data-chat-geste': a, onclick: () => lancer(a) }, lib))),
    h('div', { class: 'chat-saisie' }, champ, bouton(t('notes_chat.envoyer'), () => lancer('libre'), 'primaire')));
  return h('div', { class: 'chat-note lec-ia', 'data-id': 'lecteur-ia' }, zone, barre, pied);
}
