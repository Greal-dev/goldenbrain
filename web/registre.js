// Registre d'état de la tâche, en tête du panneau Notes : état cumulé réécrit par l'IA à chaque tour, corrigé librement par l'utilisateur.
// Rôle : afficher la version courante (Markdown) et son repère d'auteur, l'éditer, montrer la version précédente et la « Rétablir ».
// Frontières : n'écrit que par l'API (PUT /registre, POST /registre/retablir) avec la version lue ; notes_tache.js le place et le redessine.
// Invariant porté : INV-REGISTRE-1 (l'humain écrit sur la version qu'il a lue ; un conflit est signalé, jamais écrasé en silence).
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { rendreMd } from './md.js';
import { t } from './langues.js';

const enc = encodeURIComponent;
const repere = (x) => t(x.auteur === 'ia' ? 'registre.par_ia' : 'registre.par_vous', { quand: x.quand });

export function creerRegistre(apres, erreur) {
  const el = h('section', { class: 'registre-etat', 'aria-label': t('registre.titre') });
  let id = null, reg = null;
  const geste = async (fn, bouton) => {
    bouton.disabled = true;
    try { await fn(); apres(); } catch (e) { erreur(e.message); apres(); } finally { bouton.disabled = false; }
  };

  function editer() {
    const zone = h('textarea', { rows: 8, 'aria-label': t('registre.texte') });
    zone.value = reg?.texte || '';
    const ok = h('button', { class: 'btn primaire petit', type: 'button' }, t('notes_tache.enregistrer'));
    // La version lue part avec le texte : une écriture de l'IA entre-temps rend un conflit, pas un écrasement.
    ok.addEventListener('click', () => geste(async () => {
      await api(`/taches/${enc(id)}/registre`, { methode: 'PUT', corps: { texte: zone.value, version: reg?.version || '' } });
      el.querySelector('.registre-edition')?.remove();
    }, ok));
    const annuler = h('button', { class: 'btn petit', type: 'button', onclick: () => dessiner({ id, registre: reg }, true) }, t('notes_tache.annuler'));
    remplacer(corps(), h('div', { class: 'registre-edition note-edition' }, zone, h('div', { class: 'note-gestes' }, annuler, ok)));
    zone.focus();
  }
  const corps = () => el.querySelector('.registre-corps');

  // Une relecture (tour d'agent, flux) ne détruit pas une édition en cours, sauf geste explicite.
  function dessiner(tk, force = false) {
    if (!force && tk.id === id && el.querySelector('.registre-edition')) { reg = tk.registre || null; return; }
    id = tk.id; reg = tk.registre || null;
    const prec = reg?.precedent;
    const retablir = prec ? h('button', { class: 'btn petit registre-retablir', type: 'button', title: t('registre.retablir_titre') }, t('registre.retablir')) : null;
    retablir?.addEventListener('click', () => geste(() => post(`/taches/${enc(id)}/registre/retablir`, { version: reg.version }), retablir));
    remplacer(el,
      h('div', { class: 'registre-tete' }, h('h4', null, t('registre.titre')),
        reg ? h('span', { class: 'registre-repere', 'data-auteur': reg.auteur }, repere(reg)) : null,
        h('button', { class: 'btn petit registre-modifier', type: 'button', onclick: editer }, t('notes_tache.modifier'))),
      h('div', { class: 'registre-corps' }, reg ? rendreMd(h('div', { class: 'md' }), reg.texte) : h('p', { class: 'vide' }, t('registre.vide'))),
      prec ? h('details', { class: 'registre-precedent' },
        h('summary', null, t('registre.precedente'), ' · ', repere(prec)), rendreMd(h('div', { class: 'md' }), prec.texte), h('div', { class: 'note-gestes' }, retablir)) : null);
  }
  return { el, dessiner };
}
