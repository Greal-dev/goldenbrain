// Rôle : titres `##` à `######` repliables en cascade dans la vue « Mise en forme » (barre Tout replier / Niveaux 1–2 / Tout déplier).
// Frontières : DOM seulement ; réarrange les nœuds déjà rendus par md.js (le titre n'est jamais réécrit : il reste échappé) ;
//   la mémoire du choix est un localStorage par note. Appelé par md-vue.js ; ne touche pas au rendu des conversations ni des fiches.
// INV-MDVUE-2 : un `#` n'est jamais repliable ; sans `##` rien ne change (pas de barre) ; état initial « Niveaux 1–2 » (## dépliés,
//   ### et plus bas repliés) ; tout est déplié avant impression pour ne rien perdre.
import { h } from './dom.js';
import { t } from './langues.js';

const MODES = ['replie', 'niveaux', 'deplie'];
const stock = (cle) => `orch.mdvue.plis.${cle}`;
const ouvert = (mode, n) => mode === 'deplie' || (mode === 'niveaux' && n <= 2);

function regler(sec, vrai) {
  sec.querySelector(':scope > [data-n] > .mp-bt').setAttribute('aria-expanded', String(vrai));
  sec.querySelector(':scope > .mp-corps').hidden = !vrai;
}

/** Regroupe en sections les titres de `forme` ; renvoie sans effet s'il n'y a aucun `##`. */
export function plier(forme, cle) {
  const titres = [...forme.children].filter((e) => /^H[3-6]$/.test(e.tagName) && Number(e.dataset.n) >= 2);
  if (!titres.length) return;
  const racine = h('div', { class: 'mp-racine' }), pile = []; // pile : sections ouvertes { n, corps }
  const cible = () => (pile.length ? pile.at(-1).corps : racine);
  let k = 0;
  for (const el of [...forme.childNodes]) {
    const n = el.nodeType === 1 && /^H[3-6]$/.test(el.tagName) ? Number(el.dataset.n) : 0;
    if (n === 1) pile.length = 0;
    if (n >= 2) {
      while (pile.length && pile.at(-1).n >= n) pile.pop();
      const corps = h('div', { class: 'mp-corps', id: `mp-${cle.replace(/\W/g, '')}-${k++}` });
      const bt = h('button', { class: 'mp-bt', type: 'button', 'aria-label': t('md_vue.plis_section'), 'aria-controls': corps.id });
      const sec = h('div', { class: 'mp-sec', 'data-niveau': String(n) }, el, corps);
      el.prepend(bt);
      const basculer = () => regler(sec, bt.getAttribute('aria-expanded') !== 'true');
      bt.addEventListener('click', (e) => { e.stopPropagation(); basculer(); });
      el.addEventListener('click', (e) => { if (!e.target.closest('a, button')) basculer(); });
      cible().append(sec);
      pile.push({ n, corps });
    } else cible().append(el);
  }
  forme.replaceChildren(...racine.childNodes);
  const secs = () => [...forme.querySelectorAll('.mp-sec')];
  const appliquer = (mode) => secs().forEach((s) => regler(s, ouvert(mode, Number(s.dataset.niveau))));
  let mode;
  try { mode = localStorage.getItem(stock(cle)); } catch { mode = null; }
  if (!MODES.includes(mode)) mode = 'niveaux';
  const barre = h('div', { class: 'mp-barre', role: 'group', 'aria-label': t('md_vue.plis_aria'), 'data-id': 'md-plis' });
  const boutons = MODES.map((m) => h('button', { class: 'btn petit', type: 'button', 'data-id': `md-plis-${m}`, onclick: () => choisir(m) }, t(`md_vue.plis_${m}`)));
  const marquer = () => boutons.forEach((b, i) => b.setAttribute('aria-pressed', String(MODES[i] === mode)));
  function choisir(m) {
    mode = m;
    try { localStorage.setItem(stock(cle), m); } catch { /* stockage refusé : le choix vaut pour cet affichage */ }
    appliquer(m);
    marquer();
  }
  barre.append(...boutons);
  forme.prepend(barre);
  appliquer(mode);
  marquer();
  for (const v of vues) if (!v.forme.isConnected) vues.delete(v);
  vues.add({ forme, deplier: () => appliquer('deplie'), retablir: () => appliquer(mode) });
}

// Impression : tout déplier puis rétablir. Un seul couple d'écouteurs pour toutes les vues ; les vues détachées sont purgées à chaque rendu.
const vues = new Set();
window.addEventListener('beforeprint', () => vues.forEach((v) => v.deplier()));
window.addEventListener('afterprint', () => vues.forEach((v) => v.retablir()));
