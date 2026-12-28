// Socle de l'interface : DOM, API, formats, Markdown sûr, état partagé.

// Réglages mémorisés d'une visite à l'autre.
export function recall(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
export function remember(key, value) {
  try { localStorage.setItem(key, value); } catch { /* stockage indisponible */ }
}

export const store = {
  etat: null,
  drafts: new Map(),   // saisies en cours, conservées d'une vue à l'autre
  showClosed: false,
  documents: new Map(), // documents déjà listés, par route
  folds: new Map(),    // chevrons manipulés à la main
  favoris: null,       // fichiers favoris, ou null avant lecture

  depth: 0,            // navigations internes (pour le bouton retour)
};

// ---------- DOM ----------
export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'html') el.innerHTML = v; // uniquement la sortie de md()
    else if (k === 'value') el.value = v;
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false || kid === '') continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

// Ne reconstruit une zone que si ses données ont changé et qu'on n'y saisit rien.
export function patch(zone, data, build) {
  const sig = JSON.stringify(data);
  if (zone.dataset.sig === sig) return false;
  const focus = document.activeElement;
  if (zone.contains(focus) && focus.matches('input:not([type=checkbox]),textarea,select')) return false;
  zone.dataset.sig = sig;
  zone.replaceChildren(...[build()].flat(Infinity).filter(Boolean));
  return true;
}

// ---------- API ----------
export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

// Posés par la coquille mobile : coupure() -> vrai si l'ordinateur est injoignable, confirmer(message),
// refus(erreur) pour 401 et 403. Une erreur `muet` est déjà dite à l'écran.
export const crochets = {};

async function silence() {
  const e = new ApiError('Le serveur ne répond pas.', 0);
  e.muet = Boolean(await crochets.coupure?.());
  return e;
}

export async function api(method, path, body) {
  const opts = { method, headers: {} };
  const brut = body instanceof Blob;
  if (method !== 'GET') {
    opts.headers = { 'X-GB': '1', 'Content-Type': brut ? body.type || 'application/octet-stream' : 'application/json' };
    opts.body = brut ? body : JSON.stringify(body ?? {});
  }
  if (crochets.coupure && !brut) opts.signal = AbortSignal.timeout(method === 'GET' ? 20000 : 60000);
  let res;
  try { res = await fetch('/api' + path, opts); }
  catch { throw await silence(); }
  // Relais joint, ordinateur ou service muet derrière lui.
  if (crochets.coupure && [502, 503, 504].includes(res.status)) throw await silence();
  let data = null;
  try { data = await res.json(); } catch { /* réponse vide ou illisible */ }
  if (res.status === 428 && crochets.confirmer && !brut && !body?.confirmer) {
    if (await crochets.confirmer(data?.erreur)) return api(method, path, { ...body, confirmer: true });
    const e = new ApiError('Geste abandonné.', 428);
    e.muet = true;
    throw e;
  }
  if (!res.ok) {
    const e = new ApiError(data?.erreur || `Erreur ${res.status}`, res.status);
    crochets.refus?.(e);
    throw e;
  }
  if (data === null) throw new ApiError('Réponse illisible du serveur.', res.status);
  return data;
}

export const q = (params) => '?' + new URLSearchParams(params).toString();

export function banner(host, message, retry) {
  host.querySelector(':scope > .banner')?.remove();
  const el = h('div', { class: 'banner', role: 'alert' },
    h('span', {}, message),
    retry && h('button', { class: 'btn small', onclick: () => { el.remove(); retry(); } }, 'Réessayer'),
    h('button', { class: 'icon', 'aria-label': 'Fermer', onclick: () => el.remove() }, '×'));
  host.prepend(el);
  return el;
}

// Exécute un geste ; en cas d'échec, bandeau avec « Réessayer ».
export async function attempt(host, action) {
  try { await action(); return true; }
  catch (e) { if (!e.muet) banner(host, e.message, () => attempt(host, action)); return false; }
}

// Retour bref d'un geste sans effet visible à l'écran.
let toastTimer;
export function toast(message, failed = false, action = null, ms = action ? 10000 : failed ? 7000 : 3000) {
  document.querySelector('.toast')?.remove();
  const el = h('div', { class: failed ? 'toast failed' : 'toast', role: failed ? 'alert' : 'status' }, message,
    action && h('button', { class: 'link', onclick: () => { el.remove(); action.run(); } }, action.label));
  document.body.append(el);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.remove(), ms);
}

export function skeleton(n = 5) {
  return h('div', { class: 'skeleton', 'aria-label': 'Chargement' },
    Array.from({ length: n }, (_, i) => h('i', { style: `width:${92 - (i * 17) % 40}%` })));
}

// ---------- Routes ----------
export const enc = (p) => String(p).split('/').map(encodeURIComponent).join('/');
export const route = (type, arg) => type === 'today' ? '#/' : `#/${type}/${enc(arg ?? '')}`;
export function parseRoute(hash) {
  const m = /^#\/(niveau|tache|note|parler|doc|recents)(?:\/(.*))?$/.exec(hash);
  if (!m) return { type: 'today', arg: '' };
  let arg = m[2] || '';
  try { arg = arg.split('/').map(decodeURIComponent).join('/'); } catch { /* URL mal formée */ }
  return { type: m[1], arg };
}
export const go = (hash) => { location.hash = hash; };
export const parentOf = (path) => path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '';

// ---------- Formats ----------
const pad = (n) => String(n).padStart(2, '0');
export const isoDay = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const shortDate = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short' });
const longDate = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });

export function fmtDay(s) {
  if (!s) return '';
  const d = new Date(s.length === 10 ? s + 'T12:00:00' : s.replace(' ', 'T'));
  if (isNaN(d)) return s;
  const diff = Math.round((new Date(isoDay(d) + 'T12:00') - new Date(isoDay() + 'T12:00')) / 864e5);
  if (diff === 0) return 'aujourd’hui';
  if (diff === 1) return 'demain';
  if (diff === -1) return 'hier';
  return (d.getFullYear() === new Date().getFullYear() ? shortDate : longDate).format(d);
}
export function fmtTime(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return '';
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return isoDay(d) === isoDay() ? time : `${shortDate.format(d)} ${time}`;
}
export function statusInfo(value) {
  const s = store.etat?.statuts?.find((x) => x.valeur === value);
  return { libelle: s?.libelle || value || '—', groupe: s?.groupe || 'ouvert' };
}
export function statusKind(value, groupe) {
  if (value && value === store.etat?.roles?.lancement) return 'encours';
  return groupe || statusInfo(value).groupe;
}
export const profileLabel = (id) => store.etat?.profils?.find((p) => p.id === id)?.libelle || id || '';

// ---------- Markdown (le HTML est échappé avant toute transformation) ----------
const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

// Ce qui ressemble à un chemin : une barre oblique, ou une extension en fin de nom.
const PATH = /^(?!https?:)[^\n]{1,600}$(?<=\/.*|\.[A-Za-z][A-Za-z0-9]{1,4})/;
const BARE_URL = /\b(?:https?:\/\/|www\.(?=[\w-]+\.))(?:(?!&lt;|&gt;|&quot;)[^\s\u0000])*[^\s\u0000.,;:!?&*]/g;
// Chemin écrit sans accents graves : absolu, ou relatif et terminé par une extension.
const BARE_PATH = /(^|[\s(«“])((?:file:\/\/|~\/|\/(?=[\w.@-]+\/))(?:(?!&lt;|&gt;|&quot;)[^\s\u0000»”])+|(?:[\p{L}\p{N}_.-]+\/)+[\p{L}\p{N}_.-]+\.[A-Za-z][A-Za-z0-9]{1,4}(?![\w/]))/gu;

function inline(src) {
  const kept = [];
  const keep = (html) => `\u0000${kept.push(html) - 1}\u0000`;
  // Un attribut ne reçoit jamais un segment protégé : restauré, il en refermerait les guillemets.
  const nu = (t) => t.replace(/\u0000\d+\u0000/g, '');
  const web = (url, label) => keep(`<a href="${nu(url)}" target="_blank" rel="noopener noreferrer">${label}</a>`);
  // `data-ref` : référence à un fichier, activée par links.js si le serveur la trouve.
  let s = src.replace(/(`+)([\s\S]*?[^`])\1(?!`)/g, (_, _t, code) => {
    const text = code.trim();
    if (/^(https?:\/\/|mailto:)[^\s]+$/i.test(text)) return web(text, `<code>${code}</code>`);
    return keep(PATH.test(text) ? `<code data-ref="${text}">${code}</code>` : `<code>${code}</code>`);
  });
  s = s.replace(/!?\[\[([^\]\n]+)\]\]/g, (_, t) =>
    keep(`<span class="wiki" data-ref="${nu(t).split('|')[0].trim()}">${t.split('|').pop()}</span>`));
  // Cible d'un lien : parenthèses équilibrées admises, espaces aussi pour un chemin.
  s = s.replace(/!?\[([^\]\n]*)\]\(((?:[^()\n\u0000]|\([^()\n\u0000]*\))+)\)/g, (all, label, inside) => {
    const url = inside.trim().replace(/\s+&quot;.*&quot;$/, '').replace(/^&lt;(.*)&gt;$/, '$1');
    if (/^(https?:\/\/|mailto:)/i.test(url)) return /\s/.test(url) ? all : web(url, emphasis(label || url));
    return keep(`<span class="wiki" data-ref="${nu(url)}" title="${nu(url)}">${emphasis(label || url)}</span>`);
  });
  s = s.replace(BARE_URL, (url) => {
    // Une parenthèse fermante n'appartient à l'adresse que si elle y a été ouverte.
    let end = url;
    while (end.endsWith(')') && end.split(')').length > end.split('(').length) end = end.slice(0, -1).replace(/[.,;:!?*]+$/, '');
    return web(/^www/i.test(end) ? 'https://' + end : end, end) + url.slice(end.length);
  });
  s = s.replace(BARE_PATH, (all, before, path) => {
    const end = path.replace(/[.,;:!?*)\]»’”]+$/, '');
    return end.length < 4 ? all : before + keep(`<span data-ref="${nu(end)}">${end}</span>`) + path.slice(end.length);
  });
  s = emphasis(s);
  // Les segments protégés peuvent s'emboîter (code dans un libellé de lien).
  const restore = (t) => t.replace(/\u0000(\d+)\u0000/g, (_, i) => restore(kept[+i]));
  return restore(s);
}
function emphasis(s) {
  return s
    .replace(/\*\*([^\n]+?)\*\*|__([^\n]+?)__/g, (_, a, b) => `<strong>${a || b}</strong>`)
    .replace(/(^|[^\w*])\*([^\s*](?:[^*\n]*?[^\s*])?)\*(?![\w*])/g, '$1<em>$2</em>')
    .replace(/(^|[^\w])_([^\s_](?:[^_\n]*?[^\s_])?)_(?!\w)/g, '$1<em>$2</em>')
    .replace(/~~([^\n]+?)~~/g, '<del>$1</del>');
}

const LIST = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;
const cells = (l) => l.trim().replace(/^\||\|$/g, '').split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, '|'));
const isTableSep = (l) => l !== undefined && l.includes('|') && /^[\s|:-]+$/.test(l) && l.includes('-');
const startsBlock = (l, next) => /^\s*(```|~~~|#{1,6}\s|&gt;)/.test(l) || LIST.test(l) || RULE.test(l)
  || (l.includes('|') && isTableSep(next));

function blocks(lines, depth = 0) {
  if (depth > 12) return `<p>${lines.join('<br>')}</p>`;
  let out = '';
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (!line.trim()) { i++; continue; }
    if ((m = /^\s*(```|~~~)/.exec(line))) {
      const code = [];
      for (i++; i < lines.length && !lines[i].trim().startsWith(m[1]); i++) code.push(lines[i]);
      i++;
      out += `<pre><code>${code.join('\n')}</code></pre>`;
    } else if ((m = /^\s*(#{1,6})\s+(.*)$/.exec(line))) {
      const level = Math.min(m[1].length + 1, 6);
      out += `<h${level}>${inline(m[2])}</h${level}>`;
      i++;
    } else if (RULE.test(line)) {
      out += '<hr>';
      i++;
    } else if (/^\s*&gt;/.test(line)) {
      const quote = [];
      while (i < lines.length && /^\s*&gt;/.test(lines[i])) quote.push(lines[i++].replace(/^\s*&gt; ?/, ''));
      out += `<blockquote>${blocks(quote, depth + 1)}</blockquote>`;
    } else if (LIST.test(line)) {
      const [, indent, marker] = LIST.exec(line);
      const ordered = /\d/.test(marker);
      const items = [];
      while (i < lines.length) {
        const it = LIST.exec(lines[i]);
        if (it && it[1].length <= indent.length + 1) {
          if (it[1].length < indent.length || /\d/.test(it[2]) !== ordered) break;
          items.push({ text: it[3], sub: [] });
        } else if (items.length && /^\s{2,}|^\t/.test(lines[i])) {
          items.at(-1).sub.push(lines[i].slice(Math.min(indent.length + 2, lines[i].search(/\S|$/))));
        } else break;
        i++;
      }
      const lis = items.map((item) => {
        const box = /^\[([ xX])\]\s+(.*)$/.exec(item.text);
        const body = box
          ? `<input type="checkbox" disabled${box[1] === ' ' ? '' : ' checked'}> ${inline(box[2])}`
          : inline(item.text);
        return `<li${box ? ' class="task"' : ''}>${body}${item.sub.length ? blocks(item.sub, depth + 1) : ''}</li>`;
      }).join('');
      const start = ordered ? parseInt(marker, 10) : 1;
      out += ordered ? `<ol${start > 1 ? ` start="${start}"` : ''}>${lis}</ol>` : `<ul>${lis}</ul>`;
    } else if (line.includes('|') && isTableSep(lines[i + 1])) {
      const head = cells(line);
      const rows = [];
      for (i += 2; i < lines.length && lines[i].includes('|') && lines[i].trim(); i++) rows.push(cells(lines[i]));
      out += `<div class="table"><table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>`
        + rows.map((r) => `<tr>${head.map((_, k) => `<td>${inline(r[k] || '')}</td>`).join('')}</tr>`).join('')
        + '</tbody></table></div>';
    } else {
      const para = [line];
      for (i++; i < lines.length && lines[i].trim() && !startsBlock(lines[i], lines[i + 1]); i++) para.push(lines[i]);
      out += `<p>${inline(para.join('\n')).replace(/\n/g, '<br>')}</p>`;
    }
  }
  return out;
}

// Les commentaires HTML ne s'affichent pas ; dans un bloc ou un segment de code, ils restent.
export const stripComments = (text) => String(text ?? '')
  .replace(/(```[\s\S]*?(?:```|$)|~~~[\s\S]*?(?:~~~|$)|`[^`\n]*`)|<!--[\s\S]*?-->/g, (_, code) => code || '');

export function md(source) {
  const clean = stripComments(source).replace(/\u0000/g, '').replace(/\r\n?/g, '\n');
  return blocks(escapeHtml(clean).split('\n'));
}
