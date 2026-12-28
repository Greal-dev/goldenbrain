// Liens cités dans les textes : le serveur dit lesquels existent, seuls ceux-là deviennent cliquables.
import { h, api, toast, route, parseRoute } from './core.js';
import { docRoute } from './lists.js';

const RETRY = 30_000;        // un chemin introuvable peut être créé plus tard
const BATCH = 200;
const known = new Map();     // « base\nréférence » -> { info, at }
const waiting = new Map();   // base -> éléments à résoudre
let timer = 0;

// Dossier de départ des chemins relatifs : la conversation affichée, sinon ce qui est sélectionné.
function baseOf(el) {
  const own = el.closest('[data-base]');
  if (own) return own.dataset.base;
  const { type, arg } = parseRoute(location.hash);
  return type === 'doc' ? arg.replace(/^[^/]*\//, '') : arg;
}

function target(info) {
  if (info.type === 'niveau' || info.type === 'tache' || info.type === 'note') return route(info.type, info.chemin);
  if (info.type === 'document') return docRoute(info);
  return null;               // dossier ou fichier du poste : ouvert par l'application par défaut
}

const HINT = { niveau: 'Aller au niveau', tache: 'Ouvrir la tâche', note: 'Ouvrir la note', document: 'Ouvrir le document',
  dossier: 'Ouvrir le dossier', poste: 'Ouvrir le fichier' };

let elsewhere = null;       // téléphone : adresse d'un dossier ou fichier du poste ; null, il n'est pas consultable

function activate(el, info, base) {
  if (!el.isConnected || !info) return;
  const ref = el.dataset.ref;
  const href = target(info) || elsewhere?.(info);
  if (href === null && elsewhere) return;
  const link = h('a', {
    class: 'ref', title: `${HINT[info.type]} · ${info.absolu}`,
    href: href || 'file://' + info.absolu.split('/').map(encodeURIComponent).join('/'),
    onclick: href ? null : async (ev) => {
      ev.preventDefault();   // le navigateur refuse file:// : l'ouverture passe par le poste
      try { toast((await api('POST', '/lien', { ref, base })).message); } catch (e) { toast(e.message, true); }
    },
  });
  el.replaceWith(link);
  el.removeAttribute('data-ref');
  if (el.tagName === 'CODE') link.append(el); else link.append(...el.childNodes);
}

// Dossier distant lent à répondre : nouvel essai, trois au plus.
function later(base, els) {
  const again = els.filter((el) => (el.dataset.seen = Number(el.dataset.seen) + 1) <= 4);
  if (again.length) setTimeout(() => { queueUp(base, again.filter((el) => el.isConnected)); }, 6000);
}

function queueUp(base, els) {
  if (!waiting.has(base)) waiting.set(base, []);
  waiting.get(base).push(...els);
  timer ||= setTimeout(flush, 30);
}

async function flush() {
  timer = 0;
  const jobs = [...waiting];
  waiting.clear();
  for (const [base, els] of jobs) {
    const key = (ref) => base + '\n' + ref;
    const fresh = (ref) => { const k = known.get(key(ref)); return k && (k.info || Date.now() - k.at < RETRY); };
    const missing = [...new Set(els.map((el) => el.dataset.ref))].filter((ref) => !fresh(ref));
    for (let i = 0; i < missing.length; i += BATCH) {
      const refs = missing.slice(i, i + BATCH);
      try {
        const { liens, attente } = await api('POST', '/liens', { refs, base });
        for (const ref of refs) if (!attente.includes(ref)) known.set(key(ref), { info: liens[ref] || null, at: Date.now() });
        if (attente.length) later(base, els.filter((el) => attente.includes(el.dataset.ref)));
      } catch { /* serveur injoignable : le texte reste lisible, sans lien */ }
    }
    for (const el of els) activate(el, known.get(key(el.dataset.ref))?.info, base);
  }
}

function collect(root) {
  const found = root.matches?.('[data-ref]') ? [root] : root.querySelectorAll?.('[data-ref]') || [];
  for (const el of found) {
    if (el.dataset.seen || el.closest('a') || el.parentElement?.closest('[data-ref]')) continue;
    el.dataset.seen = '1';
    queueUp(baseOf(el), [el]);
  }
}

export function watchLinks(root = document.body, poste = null) {
  elsewhere = poste;
  collect(root);
  new MutationObserver((changes) => {
    for (const c of changes) for (const n of c.addedNodes) if (n.nodeType === 1) collect(n);
  }).observe(root, { childList: true, subtree: true });
}
