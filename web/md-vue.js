// Rôle : vue partagée d'un fichier Markdown — bascule « Mise en forme » / « Source », encart « Propriétés » replié pour le frontmatter.
// Frontières : DOM seulement ; le rendu est celui de md.js (aucun second moteur) ; ne lit ni n'écrit aucun fichier : l'écran fournit le texte
//   (`texte()`) et, s'il édite, son propre élément source (textarea), simplement masqué en vue mise en forme.
// INV-MDVUE-1 : le texte du fichier n'atteint le DOM que par md() (tout échappé, INV-WEB-1) ou textContent ; le frontmatter n'est jamais
//   réécrit (INV-VAULT-1) — il est seulement montré à part, l'écriture reste celle de l'écran hôte, sur le fichier entier.
import { h } from './dom.js';
import { rendreMd } from './md.js';
import { t } from './langues.js';
import { plier } from './md-plis.js';

const FRONT = /^﻿?---[ \t]*\r?\n([\s\S]*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/;
export function separerFrontmatter(texte) {
  const m = FRONT.exec(texte);
  return m ? { tete: m[1], corps: texte.slice(m[0].length) } : { tete: '', corps: texte };
}

const stock = (cle) => `orch.mdvue.${cle}`;
const lire = (cle) => { try { return localStorage.getItem(stock(cle)); } catch { return null; } };

/** `cle` : écran (choix mémorisé par écran) ; `texte()` : contenu courant ; `source` : élément d'édition de l'écran (sinon un `<pre>` en lecture) ;
 *  `ctx` : contexte de md() (objet ou fonction) ; `proprietes: false` si l'écran montre déjà les propriétés ; `classe` : celle du rendu.
 *  Renvoie `{ el, maj, mode }` ; `maj()` redessine après un changement du texte. */
export function vueMd({ cle, texte, source = null, ctx = {}, proprietes = true, classe = 'md', defaut = 'forme', clePlis = cle }) {
  const m0 = lire(cle);
  let mode = m0 === 'source' || m0 === 'forme' ? m0 : defaut;
  const forme = h('div', { class: classe, 'data-id': 'md-rendu' });
  const src = source || h('pre', { class: 'mv-pre', 'data-id': 'md-pre' });
  const bouton = (m) => h('button', { class: 'btn petit', type: 'button', 'data-id': `md-${m}`, onclick: () => choisir(m) }, t(`md_vue.${m}`));
  const boutons = { forme: bouton('forme'), source: bouton('source') };
  const barre = h('div', { class: 'mv-barre', role: 'group', 'aria-label': t('md_vue.aria') }, boutons.forme, boutons.source);
  const maj = () => {
    for (const [m, b] of Object.entries(boutons)) b.setAttribute('aria-pressed', String(m === mode));
    forme.hidden = mode !== 'forme';
    src.hidden = mode !== 'source';
    if (mode === 'forme') {
      const { tete, corps } = separerFrontmatter(texte());
      rendreMd(forme, corps, typeof ctx === 'function' ? ctx() : ctx);
      plier(forme, clePlis);
      if (tete && proprietes) forme.prepend(h('details', { class: 'mv-props', 'data-id': 'md-props' }, h('summary', null, t('md_vue.proprietes')), h('pre', null, tete)));
    } else if (!source) src.textContent = texte();
  };
  function choisir(m) {
    mode = m;
    try { localStorage.setItem(stock(cle), m); } catch { /* stockage refusé : le choix vaut pour cet affichage */ }
    maj();
  }
  maj();
  return { el: h('div', { class: 'mv' }, barre, forme, src), maj, mode: () => mode };
}
