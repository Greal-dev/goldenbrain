// Volet d'exploration (arbre, Aujourd'hui, recherche) et briques partagées avec les fiches.
import {
  store, h, api, q, attempt, banner, skeleton, route, enc,
  fmtDay, fmtTime, isoDay, statusInfo, statusKind,
} from './core.js';
import { Drag } from './glisser.js';

export const roleLabel = (role) => ({
  management: 'Direction générale', direction: 'Direction',
  operationnel: 'Opérationnel', 'opérationnel': 'Opérationnel',
})[role] || role || '';

// Trois marches : la place du niveau dans l'entreprise.
export function rankGlyph(role) {
  const rank = { 'Direction générale': 3, Direction: 2, 'Opérationnel': 1 }[roleLabel(role)] || 0;
  return h('span', { class: `rank r${rank}`, 'aria-hidden': 'true' }, h('i'), h('i'), h('i'));
}

// Le dossier dit déjà une partie du titre : les listes ne le répètent pas.
export const shortTitle = (t) => t.titre_court || t.titre;

// Avancement du déroulé et priorité, en marques discrètes.
export const taskMarks = (t) => [
  t.etapes_total > 0 && h('span', { class: 'steps', title: 'Étapes faites' }, `${t.etapes_faites}/${t.etapes_total}`),
  t.priorite === 'haute' && h('span', { class: 'prio high', title: 'Priorité haute' }, '↑'),
  t.priorite === 'basse' && h('span', { class: 'prio low', title: 'Priorité basse' }, '↓'),
];

export const statusDot = (value, groupe) =>
  h('span', { class: `dot ${statusKind(value, groupe)}`, title: statusInfo(value).libelle });

const nextFormat = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' });
function fmtNext(iso) {
  const d = new Date(iso || '');
  if (isNaN(d)) return 'non planifiée';
  return `${nextFormat.format(d)} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

// Étoile à gauche du titre : pleine, la tâche figure dans la vue « Importantes ».
export function star(t) {
  const roles = store.etat?.roles;
  const over = t.groupe === 'clos' && !(roles?.valide && t.statut === roles.termine); // validée ou annulée
  if (over) return h('span', { class: 'star' });
  const on = Boolean(t.importante);
  const label = on ? 'Retirer des tâches importantes' : 'Marquer comme importante';
  const button = h('button', {
    type: 'button', class: on ? 'star on' : 'star', 'aria-pressed': String(on), 'aria-label': `${label} : ${t.titre}`, title: label,
    dataset: { key: 'star:' + t.id },
    onclick: async () => {
      button.disabled = true;
      const ok = await attempt(button.closest('section, main') || document.body,
        () => api('PATCH', '/tache', { id: t.id, importante: on ? '' : 'oui' }));
      button.disabled = false;
      if (!ok) return;
      t.importante = !on;
      button.replaceWith(star(t));
      document.dispatchEvent(new CustomEvent('gb:star'));
    },
  }, icon('importantes'));
  return button;
}
// ---------- Fichiers favoris ----------
export async function loadFavoris() {
  store.favoris = (await api('GET', '/favoris')).fichiers;
  document.dispatchEvent(new CustomEvent('gb:favoris'));
}
// Marque-page d'une note ou d'un document : plein, le fichier figure dans la vue « Favoris ».
export function bookmark(chemin, source, nom) {
  const isOn = () => Boolean(store.favoris?.some((f) => f.chemin === chemin && f.source === source));
  const button = h('button', { type: 'button', dataset: { key: `fav:${source}|${chemin}`, favori: chemin } }, icon('favoris'));
  const draw = () => {
    const on = isOn();
    const label = on ? 'Retirer des fichiers favoris' : 'Ajouter aux fichiers favoris';
    button.className = on ? 'star fav on' : 'star fav';
    button.title = label;
    button.setAttribute('aria-pressed', String(on));
    button.setAttribute('aria-label', `${label} : ${nom}`);
  };
  let placed = false;
  const follow = () => { // l'écoute cesse quand le bouton a quitté la page
    if (button.isConnected) placed = true;
    else if (placed) { document.removeEventListener('gb:favoris', follow); return; }
    draw();
  };
  document.addEventListener('gb:favoris', follow);
  button.addEventListener('click', async (ev) => {
    ev.preventDefault();
    button.disabled = true;
    await attempt(button.closest('section, main') || document.body, async () => {
      await api('POST', '/favori', { chemin, source, favori: !isOn() });
      await loadFavoris();
    });
    button.disabled = false;
  });
  draw();
  if (!store.favoris) loadFavoris().catch(() => { /* l'état se lira au prochain clic */ });
  return button;
}
const starred = (t, row) => h('div', { class: 'starred' }, star(t), row);

export function taskRow(t, { showLevel = false, folded = 0, next = false } = {}) {
  const libelle = t.libelle || statusInfo(t.statut).libelle;
  const late = t.echeance && t.groupe !== 'clos' && t.echeance < isoDay();
  const href = route('tache', t.id);
  return starred(t, h('a', { class: `row task ${t.groupe || ''}`, href, title: t.titre, dataset: { href, key: 't:' + t.id } },
    t.active ? h('span', { class: 'dot running', title: 'Exécution en cours' }) : statusDot(t.statut, t.groupe),
    h('span', { class: 'row-main' },
      h('span', { class: 'row-title' }, shortTitle(t)),
      (showLevel || t.a_trier > 0 || folded > 0 || next) && h('span', { class: 'row-sub' },
        next && h('span', { class: 'next' }, fmtNext(t.prochaine)),
        folded > 0 && h('span', { class: 'folded' }, plural(folded)),
        showLevel && h('span', { class: 'path', title: t.niveau }, t.niveau.split('/').pop() || 'racine'),
        t.a_trier > 0 && h('span', { class: 'to-sort' }, `${t.a_trier} à trier`))),
    h('span', { class: 'row-meta' },
      taskMarks(t),
      t.routine_active && h('span', { class: 'mark', title: 'Routine : ' + t.routine }, '↻'),
      t.echeance && h('span', { class: late ? 'due late' : 'due' }, fmtDay(t.echeance)),
      h('span', { class: 'status-label' }, libelle))));
}

const plural = (n) => `${n} tâche${n > 1 ? 's' : ''}`;

// Rattache les filles à leur mère (dans un même niveau), récursivement, sans boucle.
function forest(tasks) {
  const ids = new Set(tasks.map((t) => t.id));
  const seen = new Set();
  const build = (t) => {
    seen.add(t.id);
    const kids = tasks.filter((c) => c.parent === t.id && !seen.has(c.id)).map(build);
    return { t, kids, count: kids.reduce((n, k) => n + 1 + k.count, 0) };
  };
  const roots = tasks.filter((t) => !ids.has(t.parent)).map(build);
  for (const t of tasks) if (!seen.has(t.id)) roots.push(build(t)); // parenté circulaire
  return roots;
}

function twist(key, open, label, rerender) {
  return h('button', {
    class: 'twist', 'aria-expanded': String(open), dataset: { key: 'fold:' + key },
    'aria-label': (open ? 'Replier ' : 'Déplier ') + label,
    onclick: () => { store.folds.set(key, !open); rerender(); },
  }, '›');
}

// Cascade de tâches : filles sous leur mère, dépliées jusqu'à la limite demandée.
export function cascadeTasks(tasks, { prefix, rerender, limit, depth = 0 }) {
  const draw = ({ t, kids, count }, level) => {
    const key = `${prefix}:${t.id}`;
    const open = store.folds.get(key) ?? level + 1 <= limit;
    return h('div', { class: 'branch' },
      h('div', { class: 'branch-line' },
        kids.length ? twist(key, open, 'les sous-tâches de ' + t.titre, rerender) : h('span', { class: 'twist' }),
        taskRow(t, { folded: open ? 0 : count })),
      kids.length > 0 && open && h('div', { class: 'org-body' }, kids.map((k) => draw(k, level + 1))));
  };
  return forest(tasks).map((n) => draw(n, depth));
}

// Sous-niveaux repliables, leurs tâches, leur responsable.
export function orgTree(nodes, { prefix, rerender, limit, depth = 1 }) {
  return (nodes || []).map((node) => {
    const key = `${prefix}:${node.chemin}/`;
    const open = store.folds.get(key) ?? depth <= limit;
    const talk = route('parler', node.chemin);
    return h('div', { class: 'org' },
      h('div', { class: 'org-head' },
        twist(key, open, node.nom, rerender),
        h('a', { class: 'org-name', href: route('niveau', node.chemin), title: 'Aller à ce niveau' }, node.nom),
        open ? h('span', { class: 'count', title: 'Tâches ouvertes' }, node.ouvertes_total)
          : h('span', { class: 'folded' }, plural(node.ouvertes_total)),
        node.active && h('span', { class: 'dot running', title: 'Exécution en cours' }),
        h('a', { class: 'talk-link', href: talk, dataset: { href: talk }, title: 'Parler au responsable de ' + node.nom },
          'Parler')),
      open && h('div', { class: 'org-body' },
        cascadeTasks(node.taches || [], { prefix, rerender, limit, depth }),
        orgTree(node.enfants, { prefix, rerender, limit, depth: depth + 1 })));
  });
}

export function sortButtons(host, item, done) {
  return ['garder', 'supprimer'].map((action) => h('button', {
    class: action === 'garder' ? 'btn small' : 'btn small ghost danger',
    onclick: () => attempt(host, async () => {
      const who = item.cible ? { cible: item.cible } : { id: item.id };
      await api('POST', '/tri', { ...who, chemin: item.chemin, action });
      done?.();
    }),
  }, action === 'garder' ? 'Garder' : 'Supprimer'));
}

// ---------- Icônes ----------
const paths = {
  recents: '<circle cx="8" cy="8" r="6"/><path d="M8 4.5V8l2.5 1.5"/>',
  today: '<circle cx="8" cy="8" r="3"/><path d="M8 1.5v1.8M8 12.7v1.8M1.5 8h1.8M12.7 8h1.8M3.4 3.4l1.3 1.3M11.3 11.3l1.3 1.3M12.6 3.4l-1.3 1.3M4.7 11.3l-1.3 1.3"/>',
  importantes: '<path d="M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.6l-3.8 2 .7-4.3-3.1-3 4.3-.6z"/>',
  favoris: '<path d="M4.2 2h7.6v12L8 11.2 4.2 14z"/>',
  all: '<path d="M8 2l6 3-6 3-6-3zM2 8l6 3 6-3M2 11l6 3 6-3"/>',
  taches: '<rect x="2.5" y="2.5" width="11" height="11" rx="2"/><path d="M5.2 8.2l2 2 3.6-4"/>',
  notes: '<path d="M4 2h6l2.5 2.5V14H4zM6 7h4.5M6 9.5h4.5M6 12h2.5"/>',
  documents: '<path d="M6 4.5h5l2.5 2.5v7H6zM6 2h4M3 4v8"/>',
  search: '<circle cx="7" cy="7" r="4.3"/><path d="M10.2 10.2L14 14"/>',
  settings: '<path d="M2 4.5h7M12 4.5h2M2 11.5h2M7 11.5h7"/><circle cx="10.5" cy="4.5" r="1.6"/><circle cx="5.5" cy="11.5" r="1.6"/>',
  level: '<path d="M2 4h4l1.5 1.5H14V13H2z"/>',
  note: '<path d="M4 2h5.5L12 4.5V14H4zM6 7h4M6 9.5h4"/>',
  explorer: '<rect x="1.5" y="2.5" width="13" height="11" rx="2"/><path d="M6 2.5v11"/>',
  chat: '<path d="M3 3h10a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H8l-3 2.5V11H3a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/>',
  viewer: '<rect x="1.5" y="2.5" width="13" height="11" rx="2"/><path d="M10 2.5v11"/>',
};
export const icon = (name) => h('span', {
  class: 'svg', 'aria-hidden': 'true',
  html: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">${paths[name]}</svg>`,
});

export const VIEWS = [
  { id: 'recents', label: 'Récent' },
  { id: 'today', label: 'Aujourd’hui' },
  { id: 'importantes', label: 'Importantes' },
  { id: 'favoris', label: 'Fichiers favoris' },
  { id: 'all', label: 'Tout' },
  { id: 'taches', label: 'Tâches', total: 'ouvertes_total', none: 'Aucune tâche ouverte' },
  { id: 'notes', label: 'Notes', total: 'notes_total', none: 'Aucune note' },
  { id: 'documents', label: 'Documents', total: 'documents_total', none: 'Aucun document' },
  { id: 'search', label: 'Recherche' },
];

// Adresse de la conversation d'une cible « t:<tâche> » ou « d:<niveau> ».
export const conversationRoute = (cible) => (cible.startsWith('d:')
  ? route('parler', cible.slice(2)) : route('tache', cible.slice(2)));

export const docRoute = (doc) => `#/doc/${encodeURIComponent(doc.source || 'cerveau')}/${enc(doc.chemin)}`;
export const extension = (name) => (name.lastIndexOf('.') > 0 ? name.slice(name.lastIndexOf('.') + 1) : '');
export const extPill = (name) => extension(name) && h('span', { class: 'ext' }, extension(name).toUpperCase());

function todayDate() {
  return new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date());
}

// Récence : intertitre, puis heure ou date relative.
function age(iso) {
  const date = new Date(iso);
  if (isNaN(date)) return { group: 'Plus ancien', label: '' };
  const now = new Date();
  const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const days = Math.round((day(now) - day(date)) / 864e5);
  const time = `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
  if (days <= 0) return { group: 'Aujourd’hui', label: time };
  if (days === 1) return { group: 'Hier', label: 'hier ' + time };
  const label = new Intl.DateTimeFormat('fr-FR', {
    day: 'numeric', month: 'short', ...(date.getFullYear() !== now.getFullYear() && { year: 'numeric' }),
  }).format(date);
  if (days <= (now.getDay() + 6) % 7) return { group: 'Cette semaine', label };
  const sameMonth = date.getMonth() === now.getMonth() && date.getFullYear() === now.getFullYear();
  return { group: sameMonth ? 'Ce mois-ci' : 'Plus ancien', label };
}

export class Explorer {
  // context : { arbre(), level() (niveau de la sélection), reloadTree() }
  constructor(el, context) {
    this.el = el;
    this.context = context;
    this.head = h('header', { class: 'x-head' });
    this.body = h('div', { class: 'scroll' });
    el.replaceChildren(this.head, this.body);
    this.view = 'all';
    this.levels = new Map();  // chemin → tâches et notes, lues au dépliage
    this.docs = new Map();    // chemin|sous-dossier → documents
    this.today = null;
    this.query = '';
    this.results = null;
    this.seq = 0;       // recherche
    this.todaySeq = 0;
    this.todayShown = 0;
    this.recents = null;
    this.recentSeq = 0;
    this.recentShown = 0;
    this.important = null;
    this.importantSeq = 0;
    this.drag = new Drag(this, context);
    document.addEventListener('gb:favoris', () => { if (this.view === 'favoris') this.render(); });
    this.body.addEventListener('keydown', (ev) => {
      if (this.view !== 'recents' || (ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp')) return;
      ev.preventDefault();
      this.move(ev.key === 'ArrowDown' ? 1 : -1);
    });
  }

  setView(view) {
    this.view = view;
    this.body.scrollTop = 0;
    this.head.replaceChildren();
    this.body.replaceChildren();
    this.render();
    if (view === 'recents') this.loadRecents();
    if (view === 'today') this.loadToday();
    if (view === 'importantes') this.loadImportant();
    if (view === 'favoris') this.loadFavoris();
    if (view === 'search') { this.search(); this.head.querySelector('input').focus(); }
  }

  // Rechargement global : tout ce qui est à l'écran est relu.
  refresh() {
    this.loadFavoris(); // les marque-pages de l'arbre en dépendent aussi
    if (this.view === 'favoris') return undefined;
    if (this.view === 'recents') return this.loadRecents();
    if (this.view === 'today') return this.loadToday();
    if (this.view === 'importantes') return this.loadImportant();
    if (this.view === 'search') return this.search();
    for (const chemin of this.levels.keys()) this.loadLevel(chemin);
    for (const e of this.docs.values()) this.loadDocs(e.chemin, e.sous);
    this.render();
  }

  render() {
    if (this.drag.item) { this.stale = true; return; } // ce qu'on tient reste sous le pointeur
    const top = this.body.scrollTop;
    const active = this.el.contains(document.activeElement) ? document.activeElement : null;
    const key = active?.dataset.key;
    const at = active?.selectionStart;
    if (this.view === 'recents') this.renderRecents();
    else if (this.view === 'today') this.renderToday();
    else if (this.view === 'importantes') this.renderImportant();
    else if (this.view === 'favoris') this.renderFavoris();
    else if (this.view === 'search') this.renderSearch();
    else this.renderTree();
    this.body.scrollTop = top;
    if (key && !this.el.contains(active)) {
      const next = [...this.el.querySelectorAll('[data-key]')].find((n) => n.dataset.key === key);
      next?.focus({ preventScroll: true });
      if (next && at != null) next.setSelectionRange(at, at);
    }
    this.markSelected();
    this.showSelected();
  }

  markSelected() {
    const current = this.context.selected();
    for (const a of this.el.querySelectorAll('[data-href]')) a.classList.toggle('selected', a.dataset.href === current);
  }

  title(text, subtitle) {
    return h('div', { class: 'x-title' }, h('h1', {}, text), subtitle && h('small', {}, subtitle),
      h('button', { class: 'btn primary small', 'data-new-task': '', title: 'Créer une tâche, une note, une routine ou un projet (n)', dataset: { key: 'new' } },
        '+ Nouvelle tâche'));
  }

  // ----- Arbre -----
  // Arrivée sur un élément : déplier son chemin, puis défiler jusqu'à lui.
  reveal(selection) {
    const { type, arg, level, path } = selection;
    const parts = level ? level.split('/') : [];
    store.folds.delete('n:');
    for (let i = 1; i <= parts.length; i++) store.folds.delete('n:' + parts.slice(0, i).join('/'));
    const base = this.context.known(level);
    if ((type === 'niveau' || type === 'parler') && base !== level) {
      const inside = (base ? level.slice(base.length + 1) : level).split('/');
      for (let i = 1; i <= inside.length; i++) store.folds.set(`d:${base}|${inside.slice(0, i).join('/')}`, true);
    }
    if (type === 'doc') {
      const inside = (level ? path.slice(level.length + 1) : path).split('/').slice(0, -1);
      for (let i = 1; i <= inside.length; i++) store.folds.set(`d:${level}|${inside.slice(0, i).join('/')}`, true);
    }
    this.target = { type, arg, level };
    this.scrollTo = this.context.selected();
    this.render();
  }

  // Les lignes arrivent au fil des lectures : on attend que la sélection soit là.
  showSelected() {
    if (!this.scrollTo) return;
    const row = [...this.body.querySelectorAll('[data-href]')].find((a) => a.dataset.href === this.scrollTo);
    if (!row || !row.offsetParent) return;
    row.scrollIntoView({ block: 'nearest' });
    this.scrollTo = null;
  }

  renderTree() {
    const view = VIEWS.find((v) => v.id === this.view);
    const arbre = this.context.arbre();
    const tasks = this.view === 'all' || this.view === 'taches';
    const notes = this.view === 'all' || this.view === 'notes';
    const level = this.context.level();

    const closed = tasks && h('label', { class: 'toggle' },
      h('input', {
        type: 'checkbox', checked: store.showClosed, dataset: { key: 'closed' },
        onchange: (ev) => { store.showClosed = ev.target.checked; this.render(); },
      }), 'Afficher les closes');

    const nom = level ? level.split('/').pop() : 'la direction générale';
    const draftKey = 'new:note:' + level;
    const input = notes && h('input', {
      type: 'text', maxlength: 200, autocomplete: 'off', placeholder: 'Nouvelle note dans ' + nom,
      'aria-label': 'Nouvelle note dans ' + nom, value: store.drafts.get(draftKey) || '',
      dataset: { key: draftKey }, oninput: () => store.drafts.set(draftKey, input.value),
    });
    const quick = notes && h('form', {
      class: 'quick',
      onsubmit: async (ev) => {
        ev.preventDefault();
        const titre = input.value.trim();
        if (!titre) return;
        await attempt(this.el, async () => {
          const { chemin } = await api('POST', '/note', { dossier: level, titre });
          store.drafts.delete(draftKey);
          input.value = '';
          location.hash = route('note', chemin);
          this.context.reloadTree();
        });
      },
    }, h('span', { 'aria-hidden': 'true' }, '+'), input);

    this.head.replaceChildren(...[this.title(view.label), closed, quick].filter(Boolean));

    if (!arbre) { this.body.replaceChildren(skeleton(8)); return; }
    this.used = { levels: new Set(), docs: new Set() };
    const rows = [this.levelNode(arbre, 0, true)];
    if (view.total && !arbre[view.total] && !(this.view === 'documents' && store.etat?.cerveau?.miroirs)
      && !(this.view === 'taches' && store.showClosed)) {
      rows.push(h('p', { class: 'empty' }, view.none + ' dans ce cerveau.'));
    }
    this.body.replaceChildren(h('div', { class: 'xtree', role: 'tree' }, rows));
    // Ce qui n'est plus déplié ne sera plus relu.
    for (const key of this.levels.keys()) if (!this.used.levels.has(key)) this.levels.delete(key);
    for (const key of this.docs.keys()) if (!this.used.docs.has(key)) this.docs.delete(key);
  }

  shown(node) {
    const view = VIEWS.find((v) => v.id === this.view);
    if (!view.total) return true;
    if (this.view === 'documents' && store.etat?.cerveau?.miroirs) return true;
    if (this.view === 'taches' && store.showClosed) return true;
    const level = this.context.level();
    return node[view.total] > 0 || level === node.chemin || level.startsWith(node.chemin + '/');
  }

  toggle(key, open) { store.folds.set(key, !open); this.render(); }

  twist(key, open, label) {
    return h('button', {
      class: 'twist', 'aria-expanded': String(open), dataset: { key: 'fold:' + key },
      'aria-label': (open ? 'Replier ' : 'Déplier ') + label, onclick: () => this.toggle(key, open),
    }, '›');
  }

  // move : ce que la ligne représente, si elle se déplace.
  line({ twist, href, lead, label, meta, extra = '', title, move, add, mark }) {
    const link = h('a', { class: 'xlink', href, title: title || label, draggable: String(Boolean(move)), dataset: { href, key: href } },
      h('span', { class: 'xlead' }, lead), h('span', { class: 'xlabel' }, label));
    if (move) this.drag.source(link, { ...move, label, href });
    return h('div', { class: 'xrow ' + extra, role: 'treeitem' },
      twist || h('span', { class: 'twist' }), mark, link, add, meta && h('span', { class: 'xmeta' }, meta));
  }

  levelNode(node, depth, isRoot = false) {
    const view = VIEWS.find((v) => v.id === this.view);
    const key = 'n:' + node.chemin;
    const level = this.context.level();
    const onPath = level === node.chemin || (node.chemin === '' || level.startsWith(node.chemin + '/'));
    const open = store.folds.get(key) ?? (depth <= 1 || onPath);
    const nom = isRoot ? 'Direction générale' : node.nom;
    const count = node[view.total || 'ouvertes_total'];
    const running = store.etat?.actives?.includes('d:' + node.chemin);
    const row = this.line({
      twist: this.twist(key, open, nom), href: route('niveau', node.chemin), lead: icon('level'), label: nom,
      extra: 'level',
      add: h('button', {
        class: 'xadd', tabindex: -1, 'data-new-task': '', dataset: { level: node.chemin },
        title: 'Créer dans ' + nom, 'aria-label': 'Créer dans ' + nom,
      }, '+'),
      meta: [running && h('span', { class: 'dot running', title: 'Exécution en cours' }),
        count > 0 && h('span', { class: 'count', title: view.total ? view.label : 'Tâches ouvertes' }, count)],
    });
    const el = h('div', { class: isRoot || this.shown(node) ? 'xnode' : 'xnode void', dataset: { level: node.chemin } }, row,
      open && h('div', { class: 'kids' },
        (node.enfants || []).map((c) => this.levelNode(c, depth + 1)), this.items(node, depth)));
    if (!open) el.unfold = () => { store.folds.set(key, true); return this.levelNode(node, depth, isRoot); };
    return el;
  }

  note(content) { return h('p', { class: 'item-note' }, content); }

  failed(entry, retry) {
    return this.note([entry.error, ' ', h('button', { class: 'link', onclick: retry }, 'Réessayer')]);
  }

  // Contenu propre d'un niveau : tâches (et sous-tâches), notes, documents.
  items(node, depth) {
    const tasks = this.view === 'all' || this.view === 'taches';
    const notes = this.view === 'all' || this.view === 'notes';
    const docs = this.view === 'all' || this.view === 'documents';
    const out = [];
    const needLevel = (tasks && (node.ouvertes > 0 || store.showClosed || this.target?.level === node.chemin))
      || (notes && node.notes > 0);
    if (needLevel) {
      this.used.levels.add(node.chemin);
      let entry = this.levels.get(node.chemin);
      if (!entry) entry = this.loadLevel(node.chemin);
      if (entry.error) out.push(this.failed(entry, () => this.loadLevel(node.chemin)));
      else if (!entry.data) out.push(this.note('Lecture…'));
      else {
        if (tasks) {
          const chosen = this.target?.type === 'tache' ? this.target.arg : null;
          out.push(this.taskNodes((entry.data.taches || [])
            .filter((t) => store.showClosed || t.groupe !== 'clos' || t.id === chosen)));
        }
        if (notes) {
          out.push((entry.data.notes || []).map((n) => this.line({
            href: route('note', n.chemin), lead: icon('note'), label: n.titre, mark: bookmark(n.chemin, 'cerveau', n.titre),
            move: { kind: 'note', chemin: n.chemin, source: 'cerveau', from: node.chemin },
          })));
        }
      }
    }
    if (docs && (node.documents > 0 || store.etat?.cerveau?.miroirs)) out.push(this.docNodes(node.chemin, ''));
    return out;
  }

  taskNodes(list) {
    // Mères de la tâche sélectionnée.
    const byId = new Map(list.map((t) => [t.id, t]));
    this.pathTasks = new Set();
    let current = this.target?.type === 'tache' ? byId.get(this.target.arg) : null;
    while (current?.parent && byId.has(current.parent) && !this.pathTasks.has(current.parent)) {
      this.pathTasks.add(current.parent);
      current = byId.get(current.parent);
    }
    const draw = ({ t, kids, count }, level) => {
      const key = 't:' + t.id;
      if (this.scrollTo && this.pathTasks.has(t.id)) store.folds.delete(key);
      const open = store.folds.get(key) ?? true;
      const late = t.echeance && t.groupe !== 'clos' && t.echeance < isoDay();
      const row = this.line({
        twist: kids.length > 0 && this.twist(key, open, 'les sous-tâches de ' + t.titre),
        move: { kind: 'tache', id: t.id, from: t.niveau },
        mark: star(t),
        href: route('tache', t.id), label: shortTitle(t), extra: 'task ' + (t.groupe || ''),
        lead: t.active ? h('span', { class: 'dot running', title: 'Exécution en cours' }) : statusDot(t.statut, t.groupe),
        title: `${t.titre} · ${t.libelle || statusInfo(t.statut).libelle}`,
        meta: [kids.length > 0 && !open && h('span', { class: 'folded' }, plural(count)),
          taskMarks(t),
          t.a_trier > 0 && h('span', { class: 'to-sort', title: 'Fichiers à trier' }, `${t.a_trier} à trier`),
          t.routine_active && h('span', { class: 'mark', title: 'Routine : ' + t.routine }, '↻'),
          t.echeance && h('span', { class: late ? 'due late' : 'due' }, fmtDay(t.echeance))],
      });
      return h('div', { class: 'xnode' }, row,
        open && kids.length > 0 && h('div', { class: 'kids' }, kids.map((k) => draw(k, level + 1))));
    };
    return forest(list).map((n) => draw(n, 0));
  }

  docNodes(chemin, sous) {
    const key = `${chemin}|${sous}`;
    this.used.docs.add(key);
    let entry = this.docs.get(key);
    if (!entry) entry = this.loadDocs(chemin, sous);
    if (entry.error) return this.failed(entry, () => this.loadDocs(chemin, sous));
    if (!entry.items) return this.note('Lecture…');
    return [
      entry.folders.map((folder) => {
        const folderKey = `d:${chemin}|${folder.sous}`;
        const open = store.folds.get(folderKey) === true;
        const path = `${chemin}/${folder.sous}`.replace(/^\//, '');
        // Un dossier seulement en ligne s'ouvre et reçoit comme un projet : il le devient au premier geste.
        return h('div', { class: 'xnode', dataset: { folder: path, ...(folder.niveau && { accueille: '' }) } },
          folder.niveau ? this.line({
            twist: this.twist(folderKey, open, folder.nom), href: route('niveau', path), lead: icon('level'), label: folder.nom, extra: 'folder',
            add: h('button', { class: 'xadd', tabindex: -1, 'data-new-task': '', dataset: { level: path }, title: 'Créer dans ' + folder.nom, 'aria-label': 'Créer dans ' + folder.nom }, '+'),
            meta: store.etat?.actives?.includes('d:' + path) && h('span', { class: 'dot running', title: 'Exécution en cours' }),
          }) : h('div', { class: 'xrow folder', role: 'treeitem' }, this.twist(folderKey, open, folder.nom),
            h('button', { class: 'xlink', dataset: { key: folderKey }, onclick: () => this.toggle(folderKey, open) },
              h('span', { class: 'xlead' }, icon('level')), h('span', { class: 'xlabel' }, folder.nom))),
          open && h('div', { class: 'kids' }, this.docNodes(chemin, folder.sous),
            this.docs.get(`${chemin}|${folder.sous}`)?.items?.length === 0
              && !this.docs.get(`${chemin}|${folder.sous}`).folders.length && this.note('Dossier vide.')));
      }),
      entry.items.map((doc) => this.line({
        href: docRoute(doc), lead: h('span', { class: 'ext' }, extension(doc.nom).toUpperCase().slice(0, 4) || '?'),
        label: doc.nom, extra: 'doc', mark: bookmark(doc.chemin, doc.source, doc.nom),
        move: { kind: 'document', chemin: doc.chemin, source: doc.source, from: null },
      })),
    ];
  }

  loadLevel(chemin) {
    const entry = this.levels.get(chemin) || {};
    this.levels.set(chemin, entry);
    api('GET', '/niveau' + q({ chemin })).then(
      (data) => { entry.data = data; entry.error = ''; },
      (e) => { entry.error = e.message; },
    ).then(() => this.later());
    return entry;
  }

  loadDocs(chemin, sous) {
    const key = `${chemin}|${sous}`;
    const entry = this.docs.get(key) || { chemin, sous };
    this.docs.set(key, entry);
    api('GET', '/documents' + q({ chemin, sous })).then(
      (data) => {
        entry.folders = data.dossiers || [];
        entry.items = data.documents || [];
        entry.error = '';
        for (const doc of entry.items) store.documents.set(docRoute(doc), doc);
      },
      (e) => { entry.error = e.message; },
    ).then(() => this.later());
    return entry;
  }

  // Regroupe les arrivées de plusieurs lectures.
  later() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.render(), 30);
  }

  // ----- Aujourd'hui -----
  async loadToday() {
    const seq = ++this.todaySeq;
    try {
      const data = await api('GET', '/aujourdhui');
      if (seq < this.todayShown) return;
      this.todayShown = seq;
      this.el.querySelector(':scope > .banner')?.remove();
      this.today = data;
      if (this.view === 'today') this.render();
    } catch (e) {
      if (seq === this.todaySeq) banner(this.el, e.message, () => this.loadToday());
    }
  }

  renderToday() {
    const d = this.today;
    this.head.replaceChildren(this.title('Aujourd’hui', todayDate()));
    if (!d) { this.body.replaceChildren(skeleton(8)); return; }
    const section = (title, items, rows) => h('section', { class: 'group' },
      h('h2', {}, title, h('span', { class: 'count' }, items.length)), rows);
    const groups = [['Attend ma réponse', d.attente, 'attention'], ['En cours d’exécution', d.actives],
      ['Échéances', d.echeances]]
      .filter(([, items]) => items?.length)
      .map(([title, items, cls]) => {
        const s = section(title, items, items.map((t) => taskRow(t, { showLevel: true })));
        if (cls) s.classList.add(cls);
        return s;
      });
    if (d.interrompues?.length) groups.unshift(this.interrupted(d.interrompues));
    if (d.routines?.length || d.routines_en_pause) groups.push(this.routines(d));
    if (d.a_trier?.length) {
      groups.push(section('Fichiers à trier', d.a_trier, d.a_trier.map((f) => {
        const level = f.cible?.startsWith('d:') ? f.cible.slice(2) : null;
        return h('div', { class: 'sortfile' },
          h('code', {}, f.chemin),
          level !== null
            ? h('a', { href: route('parler', level) }, f.titre || `Responsable · ${level || 'racine'}`)
            : h('a', { href: route('tache', f.id) }, f.titre || f.id),
          h('span', { class: 'actions' }, sortButtons(this.el, f, () => this.loadToday())));
      })));
    }
    this.body.replaceChildren(...(groups.length ? groups
      : [h('p', { class: 'empty' }, 'Rien ne vous attend : créez une tâche ou parlez à la direction générale.')]));
  }

  // Exécutions coupées par un arrêt du service : relancer ou écarter.
  interrupted(items) {
    const act = (i, action) => attempt(this.el, async () => {
      await api('POST', '/reprise', { i, action });
      await this.loadToday();
    });
    return h('section', { class: 'group interrupted' },
      h('h2', {}, 'Interrompues', h('span', { class: 'count' }, items.length)),
      items.map((x) => h('div', { class: 'cut' },
        h('a', {
          class: 'cut-open', href: conversationRoute(x.cible), title: x.texte, dataset: { key: 'cut:' + x.i },
          onclick: (ev) => { ev.preventDefault(); this.context.openConversation(x.cible); },
        },
        h('span', { class: 'cut-head' }, h('strong', {}, x.titre), h('time', {}, fmtTime(x.quand))),
        h('span', { class: 'cut-text' }, x.texte)),
        h('span', { class: 'actions' },
          h('button', { class: 'btn small', onclick: () => act(x.i, 'relancer') }, 'Relancer'),
          h('button', {
            class: 'btn small ghost danger',
            onclick: () => { if (confirm('Écarter cette exécution interrompue ? Elle ne sera pas relancée.')) act(x.i, 'ecarter'); },
          }, 'Écarter')))));
  }

  routines(d) {
    const paused = d.routines_en_pause;
    const set = (pause) => attempt(this.el, async () => {
      await api('POST', '/routines', { pause });
      await this.loadToday();
    });
    const sorted = [...(d.routines || [])].sort((a, b) => String(a.prochaine || '9').localeCompare(String(b.prochaine || '9')));
    return h('section', { class: paused ? 'group routines paused' : 'group routines' },
      h('h2', {}, 'Routines', h('span', { class: 'count' }, sorted.length),
        !paused && h('button', { class: 'btn small ghost', dataset: { key: 'routines' }, onclick: () => set(true) }, 'Mettre en pause')),
      paused && h('div', { class: 'pause', role: 'alert' },
        h('strong', {}, 'Routines en pause : aucun déclenchement'),
        h('button', {
          class: 'btn small primary', dataset: { key: 'routines' },
          onclick: () => {
            if (confirm('Reprendre les routines ? Elles se déclencheront de nouveau automatiquement.')) set(false);
          },
        }, 'Reprendre')),
      sorted.map((t) => taskRow(t, { showLevel: true, next: true })));
  }

  // ----- Importantes -----
  async loadImportant() {
    const seq = ++this.importantSeq;
    try {
      const data = await api('GET', '/importantes');
      if (seq !== this.importantSeq) return;
      this.el.querySelector(':scope > .banner')?.remove();
      this.important = data.taches;
      if (this.view === 'importantes') this.render();
    } catch (e) {
      if (seq === this.importantSeq) banner(this.el, e.message, () => this.loadImportant());
    }
  }

  renderImportant() {
    this.head.replaceChildren(this.title('Importantes'));
    if (!this.important) { this.body.replaceChildren(skeleton(8)); return; }
    this.body.replaceChildren(this.important.length
      ? h('section', { class: 'group listed' }, this.important.map((t) => taskRow(t, { showLevel: true })))
      : h('p', { class: 'empty' }, 'Aucune tâche importante : cliquez sur l’étoile à gauche d’un titre.'));
  }

  // ----- Fichiers favoris -----
  async loadFavoris() {
    try { await loadFavoris(); this.favorisError = ''; } catch (e) { this.favorisError = e.message; if (this.view === 'favoris') this.render(); }
  }

  renderFavoris() {
    this.head.replaceChildren(this.title('Fichiers favoris'));
    if (this.favorisError) { this.body.replaceChildren(this.failed({ error: this.favorisError }, () => this.loadFavoris())); return; }
    if (!store.favoris) { this.body.replaceChildren(skeleton(8)); return; }
    this.body.replaceChildren(store.favoris.length
      ? h('section', { class: 'group listed' }, store.favoris.map((f) => {
        const href = f.note ? route('note', f.chemin) : docRoute(f);
        const site = f.lien && { href: f.lien, target: '_blank', rel: 'noopener noreferrer', title: 'Ouvrir ' + f.lien };
        const text = h('span', { class: 'row-main' }, h('span', { class: 'row-title' }, f.nom),
          h('span', { class: 'row-sub' }, h('span', { class: 'path', title: f.dossier }, f.absent ? 'introuvable' : f.dossier || 'racine')));
        return h('div', { class: 'starred' }, bookmark(f.chemin, f.source, f.nom),
          f.absent ? h('span', { class: 'row clos', title: f.chemin }, icon('note'), text)
            : h('a', { class: 'row', href, title: f.chemin, dataset: { href, key: href }, ...site }, icon(f.note ? 'note' : 'documents'), text));
      }))
      : h('p', { class: 'empty' }, 'Aucun fichier favori : cliquez sur le marque-page d’une note ou d’un document.'));
  }

  // ----- Récent -----
  async loadRecents() {
    const seq = ++this.recentSeq;
    try {
      const data = await api('GET', '/recents' + q({ closes: store.showClosed ? 1 : 0 }));
      if (seq < this.recentShown) return;
      this.recentShown = seq;
      this.el.querySelector(':scope > .banner')?.remove();
      this.recents = data;
      if (this.view === 'recents') this.render();
    } catch (e) {
      if (seq === this.recentSeq) banner(this.el, e.message, () => this.loadRecents());
    }
  }

  renderRecents() {
    this.head.replaceChildren(this.title('Récent'), h('label', { class: 'toggle' },
      h('input', {
        type: 'checkbox', checked: store.showClosed, dataset: { key: 'closed' },
        onchange: (ev) => { store.showClosed = ev.target.checked; this.loadRecents(); },
      }), 'Afficher les closes'));
    if (!this.recents) { this.body.replaceChildren(skeleton(8)); return; }
    const tasks = this.recents.taches || [];
    const groups = new Map();
    for (const t of tasks) {
      const when = age(t.activite);
      // Les tâches en cours d'exécution viennent en tête, sous « Aujourd'hui ».
      const name = t.active ? 'Aujourd’hui' : when.group;
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push(this.recentRow(t, when.label));
    }
    this.body.replaceChildren(...(tasks.length
      ? [...groups].map(([name, rows]) => h('section', { class: 'group' }, h('h2', {}, name), rows))
      : [h('p', { class: 'empty' }, 'Aucune tâche récente.')]));
  }

  recentRow(t, when) {
    const href = route('tache', t.id);
    return starred(t, h('a', { class: `row task recent ${t.groupe || ''}`, href, title: t.titre, dataset: { href, key: href } },
      t.active ? h('span', { class: 'dot running', title: 'Exécution en cours' }) : statusDot(t.statut, t.groupe),
      h('span', { class: 'row-main' },
        h('span', { class: 'row-title' }, shortTitle(t)),
        h('span', { class: 'row-sub' }, [t.niveau.split('/').pop() || 'racine', when].filter(Boolean).join(' · '))),
      h('span', { class: 'row-meta' },
        taskMarks(t),
        t.a_trier > 0 && h('span', { class: 'to-sort' }, `${t.a_trier} à trier`),
        t.routine_active && h('span', { class: 'mark', title: 'Routine : ' + t.routine }, '↻'))));
  }

  // ↑ ↓ : passer d'une tâche à la suivante ; Entrée ouvre celle qui a le focus.
  move(delta) {
    const rows = [...this.body.querySelectorAll('a.recent')];
    if (!rows.length) return;
    let at = rows.indexOf(document.activeElement);
    if (at < 0) at = rows.findIndex((r) => r.classList.contains('selected'));
    const next = rows[at < 0 ? 0 : Math.max(0, Math.min(rows.length - 1, at + delta))];
    next.focus();
    next.scrollIntoView({ block: 'nearest' });
  }

  // ----- Recherche -----
  renderSearch() {
    if (!this.head.querySelector('input')) {
      const input = h('input', {
        type: 'search', placeholder: 'Chercher une tâche ou une note…', 'aria-label': 'Rechercher',
        value: this.query, dataset: { key: 'search' },
        oninput: () => {
          this.query = input.value;
          clearTimeout(this.typing);
          this.typing = setTimeout(() => this.search(), 160);
        },
        onkeydown: (ev) => {
          const items = [...this.body.querySelectorAll('a.row')];
          let i = items.findIndex((a) => a.getAttribute('aria-selected') === 'true');
          if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
            ev.preventDefault();
            if (!items.length) return;
            i = (i + (ev.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
            items.forEach((a, k) => a.setAttribute('aria-selected', String(k === i)));
            items[i].scrollIntoView({ block: 'nearest' });
          } else if (ev.key === 'Enter' && items[i]) {
            ev.preventDefault();
            location.hash = items[i].getAttribute('href');
          }
        },
      });
      this.head.replaceChildren(this.title('Recherche'), h('div', { class: 'x-search' }, input));
    }
    const r = this.results;
    if (!this.query.trim() || !r) {
      this.body.replaceChildren(h('p', { class: 'empty' }, 'Saisissez quelques lettres.'));
      return;
    }
    const make = (href, lead, title, path, full = title) => h('a', { href, class: 'row', title: full, dataset: { href } },
      lead, h('span', { class: 'row-main' }, h('span', { class: 'row-title' }, title), h('span', { class: 'row-sub path' }, path)));
    const tasks = (r.taches || []).map((t) => starred(t,
      make(route('tache', t.id), statusDot(t.statut, t.groupe), shortTitle(t), t.niveau || 'racine', t.titre)));
    const notes = (r.notes || []).map((n) => make(route('note', n.chemin), icon('note'), n.titre, n.chemin));
    this.body.replaceChildren(h('div', { class: 'group' }, [
      tasks.length > 0 && h('h2', {}, 'Tâches'), ...tasks,
      notes.length > 0 && h('h2', {}, 'Notes'), ...notes,
      !tasks.length && !notes.length && h('p', { class: 'empty' }, `Aucun résultat pour « ${this.query.trim()} ».`),
    ].filter(Boolean)));
    this.body.querySelector('a.row')?.setAttribute('aria-selected', 'true');
  }

  async search() {
    const text = this.query.trim();
    const seq = ++this.seq;
    try {
      const data = text ? await api('GET', '/recherche' + q({ q: text })) : null;
      if (seq !== this.seq || this.view !== 'search') return;
      this.results = data;
      this.render();
    } catch (e) {
      if (seq === this.seq) banner(this.el, e.message, () => this.search());
    }
  }
}
