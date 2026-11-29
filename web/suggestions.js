// Rôle : suggestions de liens du formulaire « Nouvelle tâche » (INV-LIEN-3) — une case et un type par tâche proposée,
// une case par note ; rien n'est lié sans case cochée.
// Frontières : n'écrit qu'après la création, par les routes du bouton « Lier… » (liens.js) ; `choix` est tenu par l'appelant.
import { h } from './dom.js';
import { t } from './langues.js';
import { lier, lierNote, selectType } from './liens.js';

// `choix` : Map clé → { note, cible, type } ; clé « t:<id> » (tâche) ou « n:<chemin> » (note).
export function caseLien(choix, cle, titre, cible, note) {
  const sel = note ? null : selectType(titre, choix.get(cle)?.type);
  const coche = h('input', { type: 'checkbox', class: 'lier-case', 'data-lier': cible, checked: choix.has(cle) ? true : null,
    'aria-label': t('liens.lier_titre', { titre }) });
  const maj = () => (coche.checked ? choix.set(cle, { note, cible, type: sel ? sel.value : 'voir_aussi' }) : choix.delete(cle));
  coche.addEventListener('change', maj);
  sel?.addEventListener('change', () => { if (coche.checked) maj(); });
  return [coche, sel];
}

export function ligneNote(n, choix) {
  return h('li', { class: 'proche f-notes', 'data-note': n.chemin }, caseLien(choix, `n:${n.chemin}`, n.titre, n.chemin, true),
    h('span', { class: 'proche-titre' }, n.titre), ' ', h('span', { class: 'proche-meta' }, n.chemin));
}

// Une suggestion disparue de la liste (la saisie a changé) ne se lie pas : seules les cases visibles comptent.
export function garder(choix, cles) {
  for (const k of [...choix.keys()]) if (!cles.has(k)) choix.delete(k);
}

export async function poserLiens(ident, choix) {
  for (const c of choix.values()) await (c.note ? lierNote(ident, c.cible) : lier(ident, c.type, c.cible));
}
