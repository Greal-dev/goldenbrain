// Barre IA du fichier ouvert dans le lecteur (INV-LECTEUR-IA-1, INV-COEDIT-1) : une proposition par POST /lecteur/ia. Elle ne bloque
// pas l'éditeur : pendant l'attente, l'utilisateur continue d'écrire. Au retour, la proposition est appliquée par `deps.appliquer`
// (fusion à trois voies rebasée sur le texte courant, dans lecteur.js) ; « Annuler » rejoue la fusion en sens inverse.
// Frontières : rien n'est écrit ici ; l'écriture, la co-édition et le choix des passages restent dans lecteur.js (deps.appliquer).
import { h, remplacer } from './dom.js';
import { post } from './api.js';
import { t } from './langues.js';

const GESTES = [['reformuler', t('notes_chat.reformuler')], ['reorganiser', t('notes_chat.reorganiser')], ['resumer', t('notes_chat.resumer')]];
const LIBELLE = Object.fromEntries([...GESTES, ['libre', t('notes_chat.libre')]]);

// `deps` : { appliquer(base, proposition) : promesse de booléen (vrai = appliquée) ; erreur(msg) }
export function creerBarreIA(i, deps) {
  const zone = h('div', { class: 'chat-zone', 'aria-live': 'polite', 'data-id': 'lecteur-ia-zone' });
  const champ = h('input', { type: 'text', class: 'chat-champ', 'data-id': 'lecteur-ia-consigne', maxlength: 2000,
    placeholder: t('notes_chat.placeholder'), 'aria-label': t('notes_chat.champ_aria') });
  const pied = h('div', { class: 'chat-gestes', 'data-id': 'lecteur-ia-pied' }); // « Annuler » tant qu'une application IA peut être défaite
  const fermer = () => remplacer(zone);
  const bouton = (txt, f, cls = '', attrs = {}) => h('button', { class: `btn petit ${cls}`.trim(), type: 'button', onclick: f, ...attrs }, txt);
  let seq = 0, avant = null; // avant : { contenu, nouveau } de la dernière application (contenu = avant la proposition)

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
    try {
      await deps.appliquer(avant.nouveau, avant.contenu); // rejoue la fusion : une saisie faite depuis reste conservée
      avant = null; majPied(); fermer();
    } catch (e) { deps.erreur(e.message); ev.target.disabled = false; }
  }

  async function lancer(action) {
    const consigne = champ.value.trim();
    if (action === 'libre' && !consigne) { champ.focus(); return; }
    const mon = ++seq;
    remplacer(zone, h('div', { class: 'ia-prop' }, h('div', { class: 'ia-tete' }, h('b', null, LIBELLE[action]), h('span', null, t('notes_chat.en_cours')))));
    try {
      const r = await post('/lecteur/ia', { chemin: i.chemin, action, consigne });
      if (mon !== seq) return; // une demande plus récente
      champ.value = '';
      if (r.erreur) { remplacer(zone, h('div', { class: 'ia-prop' }, tete(action, r), h('p', { class: 'erreur' }, r.erreur), h('div', { class: 'note-gestes' }, bouton(t('notes_chat.fermer'), fermer)))); return; }
      const appliquee = await deps.appliquer(r.contenu, r.nouveau); // r.contenu : la version sur laquelle la proposition repose
      if (!appliquee) { fermer(); return; }
      avant = { contenu: r.contenu, nouveau: r.nouveau };
      majPied();
      remplacer(zone, h('div', { class: 'ia-fait', 'data-id': 'lecteur-ia-fait' }, tete(action, r), h('span', null, t('notes_chat.appliquee')), bouton(t('notes_chat.fermer'), fermer)));
    } catch (e) { if (mon === seq) { fermer(); deps.erreur(e.message); } }
  }

  champ.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); lancer('libre'); } });
  const barre = h('div', { class: 'chat-barre', role: 'toolbar', 'aria-label': t('notes_chat.barre') },
    h('div', { class: 'chat-gestes' }, ...GESTES.map(([a, lib]) => h('button', { class: 'btn petit', type: 'button', 'data-chat-geste': a, onclick: () => lancer(a) }, lib))),
    h('div', { class: 'chat-saisie' }, champ, bouton(t('notes_chat.envoyer'), () => lancer('libre'), 'primaire')));
  return h('div', { class: 'chat-note lec-ia', 'data-id': 'lecteur-ia' }, zone, barre, pied);
}
