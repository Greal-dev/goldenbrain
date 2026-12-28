// Point d'entrée : rail, volets, sélection, paramètres, flux global.
import { store, h, api, attempt, banner, route, parseRoute, go, fmtTime, recall, remember } from './core.js';
import { Explorer, VIEWS, icon, conversationRoute, loadFavoris } from './lists.js';
import { watchLinks } from './links.js';
import { appareils, annoncerAppareils } from './appareils.js';
import { ChatPane, TaskView, NoteView, LevelView, DocView } from './detail.js';

const shell = document.getElementById('shell');
const titlebar = document.getElementById('titlebar');
const rail = document.getElementById('rail');
const tabbar = document.getElementById('tabbar');
const overlay = document.getElementById('overlay');
const panes = {
  explorer: document.getElementById('explorer'),
  chat: document.getElementById('chat'),
  viewer: document.getElementById('viewer'),
};
const PANES = [
  { id: 'explorer', label: 'Exploration', tab: 'Explorer', keys: 'Ctrl+B' },
  { id: 'chat', label: 'Discussion', tab: 'Discussion', keys: 'Ctrl+J' },
  { id: 'viewer', label: 'Affichage', tab: 'Document', keys: 'Ctrl+Alt+B' },
];
const narrow = matchMedia('(max-width: 927px)'); // 48 + 200 + 320 + 360 : trois volets au moins

let arbre = null;
let view = null;      // fiche affichée
let viewKey = null;
let selection = { type: 'niveau', arg: '', level: '' };

// ---------- Niveaux ----------
function findNode(chemin, node = arbre) {
  if (!node) return null;
  if (node.chemin === chemin) return node;
  for (const child of node.enfants || []) {
    if (chemin === child.chemin || chemin.startsWith(child.chemin + '/')) return findNode(chemin, child);
  }
  return null;
}
// Niveau qui contient un fichier : le plus profond de l'arbre sur son chemin.
function levelOf(path) {
  const parts = path.split('/').slice(0, -1);
  while (parts.length) {
    const candidate = parts.join('/');
    if (findNode(candidate)?.chemin === candidate) return candidate;
    parts.pop();
  }
  return '';
}
const currentLevel = () => (selection.type === 'tache' && view?.task ? view.task.niveau : selection.level);

const explorer = new Explorer(panes.explorer, {
  arbre: () => arbre,
  level: currentLevel,
  known: (path) => levelOf(path + '/'), // niveau le plus profond qui existe ici
  selected: () => (selection.type === 'niveau' || selection.type === 'parler'
    ? route('niveau', selection.arg) : selection.hash),
  reloadTree: () => loadTree(),
  openConversation: (cible) => openConversation(cible),
  unsaved: (hash) => hash === location.hash && Boolean(view?.dirty?.()),
  // L'élément affiché a changé d'adresse : la fiche le suit.
  onMoved: (before, after) => {
    if (before === location.hash) go(after);
    loadTree().then(() => explorer.refresh());
  },
});

// La conversation d'une cible passe au premier plan.
function openConversation(cible) {
  const hash = conversationRoute(cible);
  if (location.hash === hash) { reveal('chat'); return; }
  // Après la navigation, qui montrerait la fiche en une colonne.
  window.addEventListener('hashchange', () => reveal('chat'), { once: true });
  go(hash);
}
document.addEventListener('gb:today', () => {
  if (explorer.view === 'today') explorer.refresh();
  showView('today');
  if (!narrow.matches && hidden.explorer) setHidden('explorer', false);
  renderChrome();
});

const chat = new ChatPane(panes.chat, {
  onFiles: (cible, files) => {
    if (view instanceof TaskView && 't:' + view.id === cible) view.setEnded(files);
  },
});

// ---------- Volets : masquer, afficher, redimensionner ----------
let hidden = {};
try { hidden = JSON.parse(recall('gb0.volets')) || {}; } catch { hidden = {}; }
if (hidden.chat && hidden.viewer) hidden.chat = false;
let mobilePane = 'explorer';

const RAIL = 48;
const VIEW_MIN = 360;
const sizes = {
  explorer: { min: 200, max: 480, base: () => 300 },
  chat: { min: 320, max: 800, base: () => Math.round((shell.clientWidth - RAIL - (hidden.explorer ? 0 : 300)) * 0.45) },
};
const clamp = (v, min, max) => Math.max(min, Math.min(v, max));

function applyLayout() {
  document.body.dataset.pane = mobilePane;
  for (const { id } of PANES) panes[id].classList.toggle('off', !narrow.matches && Boolean(hidden[id]));
  if (narrow.matches) {
    shell.style.gridTemplateColumns = '';
    for (const p of Object.values(sizes)) p.handle.hidden = true;
  } else {
    const flexible = !hidden.viewer ? 'viewer' : 'chat';
    const room = shell.clientWidth - RAIL;
    const width = {};
    for (const [id, p] of Object.entries(sizes)) {
      width[id] = hidden[id] ? 0 : clamp(p.wanted ?? p.base(), p.min, p.max);
    }
    // La largeur voulue est conservée ; celle affichée cède quand la fenêtre rétrécit.
    if (!hidden.viewer && !hidden.chat) {
      width.chat = clamp(width.chat, sizes.chat.min, room - width.explorer - VIEW_MIN);
    }
    const rest = flexible === 'viewer' ? (hidden.chat ? VIEW_MIN : width.chat + VIEW_MIN) : sizes.chat.min;
    if (!hidden.explorer) width.explorer = clamp(width.explorer, sizes.explorer.min, room - rest);
    for (const [id, p] of Object.entries(sizes)) p.width = width[id];
    const column = (id) => (hidden[id] ? '0px' : id === flexible ? 'minmax(0, 1fr)' : `${width[id]}px`);
    shell.style.gridTemplateColumns = `${RAIL}px ${column('explorer')} ${column('chat')} ${column('viewer')}`;
    const at = { explorer: RAIL + width.explorer, chat: RAIL + width.explorer + width.chat };
    for (const [id, p] of Object.entries(sizes)) {
      p.handle.hidden = hidden[id] || (id === 'explorer' ? hidden.chat && hidden.viewer : hidden.viewer);
      p.handle.style.left = `${at[id] - 5}px`;
      p.handle.setAttribute('aria-valuenow', width[id]);
      p.handle.setAttribute('aria-valuemax', limit(id));
    }
  }
  renderChrome();
}

function limit(id) {
  const room = shell.clientWidth - RAIL;
  const p = sizes[id];
  const others = id === 'explorer'
    ? (hidden.viewer ? sizes.chat.min : VIEW_MIN + (hidden.chat ? 0 : sizes.chat.min))
    : (sizes.explorer.width || 0) + VIEW_MIN;
  return Math.max(p.min, Math.min(p.max, room - others));
}
function setWidth(id, value) {
  sizes[id].wanted = value === null ? null : Math.round(clamp(value, sizes[id].min, limit(id)));
  applyLayout();
}
const saveWidth = (id) => remember(`gb0.largeur.${id}`, sizes[id].wanted ?? '');

for (const [id, p] of Object.entries(sizes)) {
  p.wanted = Number(recall(`gb0.largeur.${id}`)) || null;
  let drag = null;
  const stop = () => {
    if (!drag) return;
    if (drag.moved) saveWidth(id);
    drag = null;
    p.handle.classList.remove('dragging');
    document.body.classList.remove('resizing');
  };
  p.handle = h('div', {
    class: `splitter ${id}`, role: 'separator', tabindex: 0,
    'aria-label': id === 'explorer' ? 'Largeur du volet d’exploration' : 'Largeur du volet de discussion',
    'aria-orientation': 'vertical', 'aria-valuemin': p.min, title: 'Glisser pour redimensionner, double-clic pour rétablir',
    onpointerdown: (ev) => {
      if (ev.button !== 0) return;
      ev.preventDefault();
      p.handle.setPointerCapture(ev.pointerId);
      drag = { x: ev.clientX, width: p.width, moved: false };
      p.handle.classList.add('dragging');
      document.body.classList.add('resizing');
    },
    onpointermove: (ev) => {
      if (!drag) return;
      const delta = ev.clientX - drag.x;
      if (!delta && !drag.moved) return;
      drag.moved = true;
      setWidth(id, drag.width + delta);
    },
    onpointerup: stop,
    onpointercancel: stop,
    onlostpointercapture: stop,
    ondblclick: () => { setWidth(id, null); saveWidth(id); },
    onkeydown: (ev) => {
      if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') return;
      ev.preventDefault();
      setWidth(id, p.width + (ev.key === 'ArrowLeft' ? -16 : 16));
      saveWidth(id);
    },
  });
  shell.append(p.handle);
}

function setHidden(id, value) {
  hidden[id] = value;
  // Discussion et affichage : au moins l'un des deux reste visible.
  if (hidden.chat && hidden.viewer) hidden[id === 'chat' ? 'viewer' : 'chat'] = false;
  remember('gb0.volets', JSON.stringify(hidden));
  applyLayout();
  chat.shown();
}
// Montre un volet : en une colonne on y passe, sinon on le rouvre s'il était masqué.
function reveal(id) {
  if (narrow.matches) {
    mobilePane = id;
    applyLayout();
    if (id === 'chat') chat.shown();
    if (id === 'explorer') explorer.showSelected();
  } else if (hidden[id]) setHidden(id, false);
}

// ---------- Rail, barre de titre, barre d'onglets ----------
function showView(id) {
  if (explorer.view !== id) {
    explorer.setView(id);
    remember('gb0.vue', id);
  }
  reveal('explorer');
  renderChrome();
  if (id === 'search') explorer.el.querySelector('input')?.focus();
}

function chooseView(id) {
  closeOverlay();
  if (!narrow.matches && explorer.view === id) { setHidden('explorer', !hidden.explorer); return; }
  if (id === 'recents') {
    if (location.hash !== '#/recents') go('#/recents');
  } else if (location.hash === '#/recents') {
    // Quitter la vue : l'adresse redevient celle de l'élément affiché.
    history.replaceState(history.state, '', selection.hash || route('niveau', selection.arg));
  }
  showView(id);
}

const railButton = (id, label, onclick) => h('button', {
  class: 'rail-btn', 'aria-label': label, title: label, dataset: { view: id }, onclick,
}, icon(id));
rail.replaceChildren(
  ...VIEWS.map((v) => railButton(v.id, v.label, () => chooseView(v.id))),
  h('span', { class: 'spacer' }),
  railButton('settings', 'Paramètres', openSettings));

const brand = h('a', { class: 'brand', href: route('niveau', '') });
const toggles = PANES.map((p) => h('button', {
  class: 'icon toggle-pane', 'aria-label': `Volet ${p.label.toLowerCase()}`, title: `${p.label} (${p.keys})`,
  onclick: () => setHidden(p.id, !hidden[p.id]),
}, icon(p.id)));
titlebar.replaceChildren(brand,
  h('button', { class: 'btn primary small mobile-new', 'data-new-task': '' }, '+ Nouveau'),
  h('div', { class: 'toggles', role: 'group', 'aria-label': 'Volets affichés' }, toggles));

const tabs = PANES.map((p) => h('button', { dataset: { pane: p.id }, onclick: () => reveal(p.id) }, p.tab));
tabbar.replaceChildren(h('button', { class: 'views', 'aria-haspopup': 'menu', onclick: openViews }, 'Vues'), ...tabs);

function renderChrome() {
  brand.replaceChildren(h('span', { class: 'seal', 'aria-hidden': 'true' }, h('i'), h('i'), h('i')),
    h('strong', {}, store.etat?.cerveau?.nom || arbre?.nom || 'Cerveau'));
  for (const b of rail.querySelectorAll('.rail-btn')) {
    b.setAttribute('aria-pressed', String(b.dataset.view === explorer.view && !hidden.explorer));
    if (b.dataset.view === 'today') {
      const cut = store.etat?.interrompues || 0;
      b.classList.toggle('flagged', cut > 0);
      const label = cut > 0 ? `Aujourd’hui : ${cut} exécution${cut > 1 ? 's interrompues' : ' interrompue'}` : 'Aujourd’hui';
      b.title = label;
      b.setAttribute('aria-label', label);
    }
  }
  PANES.forEach((p, i) => toggles[i].setAttribute('aria-pressed', String(!hidden[p.id])));
  for (const t of tabs) t.setAttribute('aria-pressed', String(t.dataset.pane === mobilePane));
  tabbar.querySelector('.views').classList.toggle('flagged', (store.etat?.interrompues || 0) > 0);
}
const renderRail = renderChrome;

function openViews() {
  openOverlay('menu', h('div', { class: 'panel', role: 'menu', 'aria-label': 'Vues' },
    VIEWS.map((v) => h('button', {
      role: 'menuitem', 'aria-current': v.id === explorer.view ? 'true' : null,
      onclick: () => chooseView(v.id),
    }, icon(v.id), v.label)),
    h('button', { role: 'menuitem', onclick: openSettings }, icon('settings'), 'Paramètres')));
}

// ---------- Lectures globales ----------
async function loadTree() {
  try {
    arbre = await api('GET', '/arbre');
    panes.explorer.querySelector(':scope > .banner')?.remove();
    explorer.render();
  } catch (e) {
    banner(panes.explorer, e.message, loadTree);
  }
}

async function loadEtat() {
  try {
    store.etat = await api('GET', '/etat');
    renderChrome();
  } catch (e) {
    banner(panes.explorer, e.message, loadEtat);
  }
}

// ---------- Sélection ----------
function select() {
  const { type, arg } = parseRoute(location.hash);
  const next = type === 'today' ? { type: 'niveau', arg: '' } : { type, arg };
  if (next.type === 'niveau' || next.type === 'parler') next.level = next.arg;
  else if (next.type === 'doc') {
    const cut = arg.indexOf('/');
    next.source = arg.slice(0, cut);
    next.path = arg.slice(cut + 1);
    next.level = levelOf(next.path);
  } else next.level = levelOf(arg);
  next.hash = type === 'today' ? '' : location.hash;
  selection = next;
}

const keyOf = ({ type, arg }) => (type === 'recents' ? viewKey : type === 'today' ? 'niveau:'
  : `${type === 'parler' ? 'niveau' : type}:${arg}`);

function showViewer() {
  const { type, arg, level, source, path } = selection;
  const kind = type === 'parler' ? 'niveau' : type;
  const key = keyOf(selection);
  if (key === viewKey) return;
  view?.destroy();
  viewKey = key;
  panes.viewer.querySelector(':scope > .banner')?.remove();
  const deleted = () => {
    store.documents.clear();
    loadFavoris().catch(() => { /* relus à la prochaine ouverture de la vue */ });
    go(route('niveau', level));
    loadTree().then(() => explorer.refresh());
  };
  if (kind === 'tache') {
    view = new TaskView(panes.viewer, arg, {
      level,
      onConversation: openConversation,
      // Validée : la tâche quitte les listes, on revient à son niveau.
      onArchived: (niveau) => {
        go(route('niveau', niveau));
        loadTree().then(() => explorer.refresh());
      },
      levels: levelOptions,
      onMoved: (id) => { go(route('tache', id)); loadTree().then(() => explorer.refresh()); },
      // Confier la tâche : la discussion passe au premier plan.
      onRun: (talk) => {
        chat.conversation?.setActive(true);
        if (talk) { reveal('chat'); chat.conversation?.bottom(); }
      },
    });
  } else if (kind === 'note') {
    const note = new NoteView(panes.viewer, arg, { level });
    note.onDeleted = deleted;
    view = note;
    const write = writing === arg;
    writing = null;
    note.refresh().then(() => { if (write && view === note && note.loaded) note.editButton.click(); });
  }
  else if (kind === 'doc') view = new DocView(panes.viewer, source, path, { level, onDeleted: deleted });
  else view = new LevelView(panes.viewer, arg, { node: () => findNode(arg) });
}

// Niveau et tâche fixent l'interlocuteur ; note et document gardent celui de leur niveau.
function navigate(initial = false) {
  closeOverlay();
  if (parseRoute(location.hash).type === 'recents') {
    showView('recents');
    // La discussion et l'affichage restent ; au premier chargement, ceux de la racine.
    if (initial) {
      chat.show('d:');
      showViewer();
    }
    return;
  }
  select();
  const { type, arg, level } = selection;
  chat.show(type === 'tache' ? 't:' + arg : 'd:' + level);
  showViewer();
  if (view instanceof TaskView && chat.cible === 't:' + arg && chat.conversation.ended.length) view.setEnded(chat.conversation.ended);
  explorer.reveal(selection);
  if (!initial || location.hash.length > 2) {
    reveal(type === 'niveau' || type === 'parler' ? 'chat' : 'viewer');
    if (type === 'parler' && !narrow.matches) chat.focus();
  }
}

let returning = false; // retour provoqué par un refus de quitter
window.addEventListener('hashchange', () => {
  // history.back() revient sur une entrée déjà comptée.
  const back = history.state?.gb !== undefined;
  if (returning) { returning = false; return; }
  if (view?.dirty?.() && keyOf(parseRoute(location.hash)) !== viewKey) {
    if (!confirm('Des modifications ne sont pas enregistrées. Les abandonner ?')) {
      returning = true;
      if (back && history.state.gb < store.depth) history.forward(); else history.back();
      return;
    }
    view.discard?.();
  }
  store.depth = back ? history.state.gb : store.depth + 1;
  if (!back) history.replaceState({ gb: store.depth }, '');
  navigate();
});

watchLinks();

// Lien vers la sélection en cours : revenir à son volet.
document.addEventListener('click', (ev) => {
  const link = ev.target.closest?.('a[href^="#/"]');
  if (link && link.getAttribute('href') === location.hash && location.hash !== '#/recents') {
    const { type } = parseRoute(location.hash);
    reveal(type === 'niveau' || type === 'parler' || type === 'today' ? 'chat' : 'viewer');
  }
});

// ---------- Fenêtres superposées ----------
let overlayKind = null;
let opener = null;

function openOverlay(kind, panel) {
  if (!overlayKind) opener = document.activeElement;
  overlayKind = kind;
  overlay.className = kind;
  overlay.hidden = false;
  overlay.replaceChildren(panel);
}
function closeOverlay() {
  if (!overlayKind) return;
  overlayKind = null;
  overlay.hidden = true;
  overlay.replaceChildren();
  opener?.focus?.();
}
overlay.addEventListener('mousedown', (ev) => { if (ev.target === overlay) closeOverlay(); });

// ---------- Paramètres ----------
function openSettings() {
  closeOverlay();
  const panel = h('aside', { class: 'panel', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Paramètres' },
    h('div', { class: 'zone-head' }, h('h1', {}, 'Paramètres'),
      h('button', { class: 'icon', 'aria-label': 'Fermer', onclick: closeOverlay }, '×')),
    h('section', {}, h('h2', {}, 'Interface'), ...[['', 'Ancienne', 'Celle que vous utilisez depuis le début.'], ['volets', 'Volets', 'Une liste à gauche, la fiche à droite.'],
      ['atelier', 'Atelier', 'Dense, au clavier : onglets, tableau filtrable, palette de commandes.']].map(([id, nom, dit]) => h('p', { class: 'state' }, h('label', {},
      h('input', { type: 'radio', name: 'interface', value: id, checked: !id, onchange: () => { remember('gb0.coque', id); remember('gb0.interface', 'nouvelle'); location.reload(); } }), h('strong', {}, ' ' + nom), ' : ' + dit)))),
    h('section', { class: 'set-harness' }), h('section', { class: 'set-routines' }),
    // À distance, associer ou révoquer un autre appareil est réservé au poste.
    !store.etat?.distant?.a_distance && h('section', { class: 'set-devices' }), h('section', { class: 'set-telegram' }));
  openOverlay('drawer-right', panel);
  renderSettings();
  panel.querySelector('button')?.focus();
  loadEtat().then(renderSettings);
  const devices = panel.querySelector('.set-devices');
  if (devices) appareils(devices);
}

function renderSettings() {
  if (overlayKind !== 'drawer-right') return;
  renderHarness();
  const panel = overlay.firstElementChild;
  const paused = Boolean(store.etat?.routines_en_pause);
  const telegram = store.etat?.telegram;
  const set = (pause) => attempt(panel, async () => {
    await api('POST', '/routines', { pause });
    await loadEtat();
    renderSettings();
    explorer.refresh();
  });
  panel.querySelector('.set-routines').replaceChildren(
    h('h2', {}, 'Routines'),
    h('p', { class: paused ? 'state warn' : 'state' }, paused ? 'En pause : aucun déclenchement' : 'Actives'),
    h('button', {
      class: paused ? 'btn small primary' : 'btn small',
      onclick: () => {
        if (!paused) set(true);
        else if (confirm('Reprendre les routines ? Elles se déclencheront de nouveau automatiquement.')) set(false);
      },
    }, paused ? 'Reprendre' : 'Mettre en pause'));
  let state = 'État inconnu';
  if (telegram) {
    state = telegram.erreur ? 'En erreur : ' + telegram.erreur
      : telegram.actif ? 'Actif' : telegram.configure ? 'Configuré, inactif' : 'Non configuré';
  }
  panel.querySelector('.set-telegram').replaceChildren(
    h('h2', {}, 'Telegram'),
    h('p', { class: telegram?.erreur ? 'state warn' : 'state' }, state),
    h('p', { class: 'hint' }, 'Le bot se configure dans le fichier de configuration'));
}

// ---------- Nouveau : tâche, note, routine ou projet ----------
// Liste éditable : Entrée ajoute, × retire.
function lineList(label, placeholder, hint, ordered = false) {
  const rows = h(ordered ? 'ol' : 'ul');
  const add = () => {
    const text = input.value.trim();
    if (!text) return;
    const line = h('input', {
      type: 'text', value: text, maxlength: 200, 'aria-label': label,
      onkeydown: (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); input.focus(); } },
    });
    const li = h('li', {}, h('div', {}, line, h('button', {
      type: 'button', class: 'icon', 'aria-label': 'Retirer', onclick: () => { li.remove(); input.focus(); },
    }, '×')));
    rows.append(li);
    input.value = '';
  };
  const input = h('input', {
    type: 'text', placeholder, maxlength: 200, autocomplete: 'off', 'aria-label': placeholder,
    onkeydown: (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); add(); } },
  });
  return {
    el: h('fieldset', { class: 'lines' }, h('legend', {}, label), hint && h('p', { class: 'hint' }, hint), rows, input),
    // Une ligne saisie sans Entrée compte aussi.
    values: () => [...rows.querySelectorAll('input'), input].map((i) => i.value.trim()).filter(Boolean),
  };
}

function levelOptions(selected, withRoot = false) {
  const options = [];
  const capture = withRoot ? '' : store.etat?.capture;
  const walk = (node, depth) => {
    // Avec un niveau de capture, la racine ne porte pas de tâche.
    if (depth || !capture) options.push(h('option', { value: node.chemin, selected: node.chemin === selected },
      '\u00a0\u00a0\u00a0'.repeat(capture ? Math.max(depth - 1, 0) : depth) + (capture && node.chemin === capture ? `${node.nom} (projet à choisir plus tard)` : depth ? node.nom : withRoot ? 'À la racine' : `${node.nom} (direction générale)`)));
    for (const child of node.enfants || []) walk(child, depth + 1);
  };
  if (arbre) walk(arbre, 0);
  if (capture && !options.some((o) => o.value === capture)) { // vide, son dossier peut manquer
    options.unshift(h('option', { value: capture, selected: selected === capture }, `${capture} (projet à choisir plus tard)`));
  }
  return options;
}

const KINDS = {
  tache: { label: 'Tâche', title: 'Nouvelle tâche', submit: 'Créer la tâche', name: 'Titre', hint: 'Que faut-il faire ?', where: 'Projet' },
  note: { label: 'Note', title: 'Nouvelle note', submit: 'Créer la note', name: 'Titre', hint: 'De quoi parle cette note ?', where: 'Projet' },
  routine: { label: 'Routine', title: 'Nouvelle routine', submit: 'Créer la routine', name: 'Titre', hint: 'Qu’est-ce qui revient ?', where: 'Projet' },
  projet: { label: 'Projet', title: 'Nouveau projet', submit: 'Créer le projet', name: 'Nom', hint: 'Nom du projet', where: 'Dans' },
};
const DAYS = [['lun', 'Lundi'], ['mar', 'Mardi'], ['mer', 'Mercredi'], ['jeu', 'Jeudi'], ['ven', 'Vendredi'], ['sam', 'Samedi'], ['dim', 'Dimanche']];

// Rythme d'une routine, en clair ; « Autre » laisse écrire l'expression.
function rhythm(field) {
  const pick = (options) => h('select', { onchange: () => show() }, options.map(([value, label]) => h('option', { value }, label)));
  const often = pick([['quotidien', 'Chaque jour'], ['ouvre', 'Du lundi au vendredi'], ['hebdo', 'Chaque semaine'], ['mensuel', 'Chaque mois'], ['autre', 'Autre rythme']]);
  const day = field('Jour', pick(DAYS));
  const date = field('Jour du mois', h('input', { type: 'number', min: 1, max: 28, value: '1' }));
  const time = field('Heure', h('input', { type: 'time', value: '08:00' }));
  const free = field('Expression', h('input', { type: 'text', class: 'mono', placeholder: '0 8 1 2 *', title: 'minute, heure, jour, mois, jour de la semaine' }));
  const of = (f) => f.lastElementChild;
  const show = () => {
    const shown = { hebdo: [day, time], mensuel: [date, time], autre: [free] }[often.value] || [time];
    for (const f of [day, date, time, free]) { f.hidden = !shown.includes(f); of(f).required = !f.hidden; of(f).disabled = f.hidden; }
  };
  show();
  return {
    el: h('div', { class: 'fields' }, field('Fréquence', often), day, date, time, free),
    value: () => {
      const at = of(time).value;
      const [hour, minute] = at.split(':').map(Number);
      return { quotidien: `quotidien ${at}`, ouvre: `${minute} ${hour} * * 1-5`, hebdo: `hebdo ${of(day).value} ${at}`,
        mensuel: `mensuel ${of(date).value} ${at}`, autre: of(free).value.trim() }[often.value];
    },
  };
}

let writing = null; // note créée vide : elle s'ouvre prête à écrire

async function openNew(at = null) {
  let kind = explorer.view === 'notes' ? 'note' : 'tache';
  const level = at ?? currentLevel();
  if (!arbre) await loadTree();
  const titre = h('input', {
    type: 'text', required: true, maxlength: 200, autocomplete: 'off',
    value: store.drafts.get('new-task') || '', oninput: () => store.drafts.set('new-task', titre.value),
  });
  const niveau = h('select', {}, levelOptions(level || store.etat?.capture || ''));
  const parent = h('select', {}, levelOptions(level || store.etat?.capture || '', true)); // la racine admet note et projet
  const objectif = h('textarea', { rows: 3, placeholder: 'Pourquoi ce projet, en une phrase ou deux' });
  const echeance = h('input', { type: 'date' });
  const priorite = h('select', {}, [['', '—'], ['haute', 'Haute'], ['basse', 'Basse']]
    .map(([value, label]) => h('option', { value }, label)));
  const fini = lineList('Fini quand', 'Ajouter un critère de fin', 'Au moins une ligne conseillée.');
  const etapes = lineList('Déroulé', 'Ajouter une étape', '', true);
  const field = (label, control) => h('label', { class: 'field' }, h('span', {}, label), control);
  const rythme = rhythm(field);
  const each = h('input', { type: 'checkbox' });
  const heading = h('h1');
  const submit = h('button', { class: 'btn primary', type: 'submit' });
  const nameField = field('', titre);
  const whereField = field('', niveau);
  const parentField = field('Dans', parent);
  const goalField = field('Objectif (facultatif)', objectif);
  const contenu = h('textarea', { rows: 7, placeholder: 'Vide, la note s’ouvre prête à écrire' });
  const textField = field('Contenu (facultatif)', contenu);
  const routineFields = h('div', { class: 'routine-fields' }, rythme.el,
    h('label', { class: 'toggle' }, each, 'Une sous-tâche par occurrence'),
    store.etat?.routines_en_pause && h('p', { class: 'hint' }, 'Les routines sont en pause : celle-ci attendra leur reprise.'));
  const planFields = h('div', { class: 'fields' }, field('Échéance (facultative)', echeance), field('Priorité', priorite));
  const choices = Object.entries(KINDS).map(([id, k]) => h('button', {
    type: 'button', role: 'radio', dataset: { kind: id }, onclick: () => choose(id), onkeydown: (ev) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[ev.key];
      if (!step) return;
      ev.preventDefault();
      const next = choices[(choices.indexOf(ev.currentTarget) + step + choices.length) % choices.length];
      choose(next.dataset.kind);
      next.focus();
    },
  }, k.label));
  const choose = (id) => {
    kind = id;
    const k = KINDS[kind];
    for (const b of choices) { b.setAttribute('aria-checked', String(b.dataset.kind === kind)); b.tabIndex = b.dataset.kind === kind ? 0 : -1; }
    heading.textContent = k.title;
    submit.textContent = k.submit;
    panel.setAttribute('aria-label', k.title);
    nameField.firstElementChild.textContent = k.name;
    whereField.firstElementChild.textContent = k.where;
    titre.placeholder = k.hint;
    const task = kind === 'tache' || kind === 'routine';
    for (const el of [whereField, fini.el, etapes.el]) el.hidden = !task;
    parentField.hidden = task;
    parentField.firstElementChild.textContent = k.where;
    goalField.hidden = kind !== 'projet';
    textField.hidden = kind !== 'note';
    routineFields.hidden = kind !== 'routine';
    // Un champ masqué ne doit pas bloquer l'envoi.
    for (const el of routineFields.querySelectorAll('input,select')) el.disabled = routineFields.hidden || Boolean(el.closest('[hidden]'));
    planFields.hidden = kind !== 'tache';
  };
  let busy = false;
  const panel = h('form', {
    class: 'panel', role: 'dialog', 'aria-modal': 'true',
    onsubmit: async (ev) => {
      ev.preventDefault();
      if (!titre.value.trim() || busy) return;
      busy = true;
      await attempt(panel, async () => {
        if (kind === 'note') {
          const texte = contenu.value.trim();
          const { chemin } = await api('POST', '/note', { dossier: parent.value, titre: titre.value.trim(), contenu: texte });
          store.drafts.delete('new-task');
          if (!texte) writing = chemin;
          await loadTree();
          closeOverlay();
          go(route('note', chemin));
          return;
        }
        if (kind === 'projet') {
          const { chemin } = await api('POST', '/projet', { niveau: parent.value, nom: titre.value.trim(), objectif: objectif.value.trim() });
          store.drafts.delete('new-task');
          await loadTree();
          closeOverlay();
          go(route('niveau', chemin));
          return;
        }
        const body = { niveau: niveau.value, titre: titre.value.trim() };
        if (kind === 'routine') {
          body.routine = rythme.value();
          if (each.checked) body.occurrence = 'tache';
        } else {
          if (echeance.value) body.echeance = echeance.value;
          if (priorite.value) body.priorite = priorite.value;
        }
        if (fini.values().length) body.fini = fini.values();
        if (etapes.values().length) body.etapes = etapes.values();
        const task = await api('POST', '/tache', body);
        store.drafts.delete('new-task');
        closeOverlay();
        go(route('tache', task.id));
      });
      busy = false;
    },
  },
  heading,
  h('div', { class: 'segmented', role: 'radiogroup', 'aria-label': 'Que créer ?' }, choices),
  nameField, whereField, parentField, goalField, textField, routineFields, fini.el, etapes.el, planFields,
  h('div', { class: 'actions' }, submit,
    h('button', { class: 'btn ghost', type: 'button', onclick: closeOverlay }, 'Annuler')));
  choose(kind);
  openOverlay('create', panel);
  titre.focus();
}
document.addEventListener('click', (ev) => {
  const button = ev.target.closest?.('[data-new-task]');
  if (button) openNew(button.dataset.level);
});

function renderHarness() {
  const panel = overlayKind === 'drawer-right' && overlay.querySelector('.set-harness');
  if (!panel) return;
  const profiles = store.etat?.profils || [];
  const order = [...(store.etat?.ordre || [])];
  for (const p of profiles) if (!order.includes(p.id)) order.push(p.id);
  const byId = new Map(profiles.map((p) => [p.id, p]));
  const send = (body) => attempt(panel, async () => {
    store.etat = await api('POST', '/profils', body);
    chat.conversation?.refreshState();
    renderRail();
    renderHarness();
  });
  const move = (i, delta) => {
    const next = [...order];
    [next[i], next[i + delta]] = [next[i + delta], next[i]];
    send({ ordre: next });
  };
  const rows = order.filter((id) => byId.has(id)).map((id, i, all) => {
    const p = byId.get(id);
    return h('li', { class: p.defaut ? 'profile default' : 'profile' },
      h('span', { class: 'num' }, i + 1),
      h('div', { class: 'row-main' },
        h('strong', {}, p.libelle),
        h('span', { class: 'path' }, p.harnais),
        h('span', { class: 'chips' },
          p.defaut && h('span', { class: 'chip accent' }, 'Par défaut'),
          h('span', { class: p.installe ? 'chip' : 'chip warn' }, p.installe ? 'Installé' : 'Non installé'),
          p.verifie === false && h('span', { class: 'chip' }, 'Non vérifié'),
          p.epuise_jusqua && h('span', { class: 'chip warn' }, 'Épuisé jusqu’à ' + (fmtTime(p.epuise_jusqua) || p.epuise_jusqua))),
        h('span', { class: 'actions' },
          !p.defaut && h('button', { class: 'btn small', disabled: !p.installe, onclick: () => send({ defaut: p.id }) }, 'Choisir par défaut'),
          p.epuise_jusqua && h('button', { class: 'btn small', onclick: () => send({ reactiver: p.id }) }, 'Réactiver'))),
      h('span', { class: 'arrows' },
        h('button', { class: 'icon', 'aria-label': 'Monter ' + p.libelle, disabled: i === 0, onclick: () => move(i, -1) }, '↑'),
        h('button', { class: 'icon', 'aria-label': 'Descendre ' + p.libelle, disabled: i === all.length - 1, onclick: () => move(i, 1) }, '↓')));
  });
  panel.replaceChildren(
    h('h2', {}, 'Harnais'),
    h('p', { class: 'hint' }, 'Quand un profil atteint sa limite, le suivant dans l’ordre de repli prend le relais.'),
    rows.length ? h('ol', {}, rows) : h('p', { class: 'empty' }, 'Aucun profil configuré.'));
}

window.addEventListener('beforeunload', (ev) => {
  if (view?.dirty?.()) ev.preventDefault();
});

// ---------- Clavier ----------
document.addEventListener('keydown', (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && ev.code === 'KeyS') {
    if (view?.save) { ev.preventDefault(); view.save(); }
    return;
  }
  if ((ev.ctrlKey || ev.metaKey) && !ev.shiftKey && (ev.code === 'KeyB' || ev.code === 'KeyJ')) {
    const id = ev.code === 'KeyJ' ? (ev.altKey ? null : 'chat') : ev.altKey ? 'viewer' : 'explorer';
    if (id) {
      ev.preventDefault();
      if (!narrow.matches) setHidden(id, !hidden[id]);
      return;
    }
  }
  if (ev.key === 'Escape') {
    if (overlayKind) { ev.preventDefault(); closeOverlay(); }
    else if (document.activeElement?.matches('input,textarea,select')) document.activeElement.blur();
    else if (selection.type !== 'niveau') go(route('niveau', currentLevel()));
    return;
  }
  if (overlayKind || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.target.matches?.('input,textarea,select,[contenteditable]')) return;
  if (explorer.view === 'recents' && (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') && !ev.defaultPrevented
    && (ev.target === document.body || ev.target.closest?.('#rail'))) {
    ev.preventDefault();
    explorer.move(ev.key === 'ArrowDown' ? 1 : -1);
    return;
  }
  if (ev.key === '/') {
    ev.preventDefault();
    if (explorer.view !== 'search') chooseView('search');
    else { reveal('explorer'); explorer.el.querySelector('input').focus(); }
  } else if (ev.key === 'n') { ev.preventDefault(); openNew(); }
});

// ---------- Flux global ----------
let pending;
async function reload() {
  await loadEtat();
  await loadTree();
  explorer.refresh();
  view?.refresh();
  chat.refresh();
  renderSettings();
  annoncerAppareils(store.etat?.distant?.actif && !store.etat.distant.a_distance);
}
function scheduleReload() {
  clearTimeout(pending);
  pending = setTimeout(reload, 200);
}
document.addEventListener('gb:star', scheduleReload);
let lost = false;
let flux;
function listen() {
  flux?.close();
  flux = new EventSource('/api/flux?cible=*');
  flux.onmessage = (msg) => {
    let ev;
    try { ev = JSON.parse(msg.data); } catch { return; /* message ignoré */ }
    if (ev.t === 'etat') scheduleReload();
    // Clic sur une notification du poste : la tâche, discussion ouverte.
    if (ev.t === 'aller' && !store.etat?.distant?.a_distance) openConversation(ev.cible);
  };
  flux.onerror = () => { lost = true; };
  flux.onopen = () => { if (lost) { lost = false; scheduleReload(); } };
}
// Les flux se ferment quand l'onglet est masqué : plusieurs onglets restent utilisables.
function pause() {
  flux?.close();
  chat.pause();
}
function resume() {
  listen();
  chat.resume();
  scheduleReload();
}
document.addEventListener('visibilitychange', () => (document.hidden ? pause() : resume()));
window.addEventListener('pagehide', pause);
window.addEventListener('pageshow', (ev) => { if (ev.persisted) resume(); });
listen();

// ---------- Démarrage ----------
narrow.addEventListener('change', () => { applyLayout(); chat.shown(); });
window.addEventListener('resize', applyLayout);
history.replaceState({ gb: 0 }, '');
const stored = recall('gb0.vue');
await loadEtat();
await loadTree();
annoncerAppareils(store.etat?.distant?.actif && !store.etat.distant.a_distance);
explorer.setView(VIEWS.some((v) => v.id === stored) ? stored : 'all');
applyLayout();
navigate(true);
document.title = `${store.etat?.cerveau?.nom || 'Cerveau'} · GoldenBrain Zéro`;
