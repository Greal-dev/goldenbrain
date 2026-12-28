// Volets de discussion et d'affichage : conversation, fiches, documents.
import {
  store, h, patch, api, q, attempt, banner, skeleton, route, enc, md, stripComments, parentOf,
  fmtDay, fmtTime, statusKind, profileLabel, toast,
} from './core.js';
import { star, bookmark, sortButtons, roleLabel, rankGlyph, taskRow, orgTree, statusDot, extPill, extension, icon, shortTitle } from './lists.js';

function backLink(fallback) {
  return h('a', {
    class: 'icon back', href: fallback, 'aria-label': 'Retour',
    onclick: (ev) => { if (store.depth > 0) { ev.preventDefault(); history.back(); } },
  }, '‹');
}

// Occurrence d'une routine : le chemin vers la routine, où une remarque vaut pour toutes les suivantes.
function routineLink(mere, short) {
  if (!mere?.routine) return null;
  return h('a', {
    class: short ? 'chip routine-link' : 'routine-link', href: route('tache', mere.id),
    title: `Aller à la routine « ${mere.titre} » : une remarque faite là vaut pour les prochaines occurrences`,
  }, '↻ ', short ? 'Routine' : ['Routine : ', mere.titre]);
}

function crumbs(path) {
  const parts = path ? path.split('/') : [];
  return h('nav', { class: 'crumbs', 'aria-label': 'Niveaux' },
    h('a', { href: route('niveau', '') }, store.etat?.cerveau?.nom || 'Racine'),
    parts.flatMap((p, i) => [h('span', {}, '/'), h('a', { href: route('niveau', parts.slice(0, i + 1).join('/')) }, p)]));
}

// Corps Markdown modifiable, avec gestion du conflit d'écriture (409).
class Editable {
  constructor(key, { save, reload, host, frontmatter = true }) {
    Object.assign(this, { key, save, reload, host, frontmatter });
    this.title = '';
    this.el = h('div', { class: 'editable' });
    this.draft = store.drafts.get(key) || null; // { texte, base, mtime }
    this.text = '';
    this.mtime = null;
  }

  update(text, mtime) {
    this.text = text;
    this.mtime = mtime;
    // Contenu inchangé sur disque (ligne de registre, statut…) : pas de faux conflit.
    if (this.draft && text === this.draft.base) this.draft.mtime = mtime;
    if (!this.draft) this.view();
    else if (!this.el.querySelector('textarea')) this.edit();
  }

  view() {
    patch(this.el, ['view', this.text, this.title], () => {
      const front = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(this.text);
      let body = stripComments(front ? this.text.slice(front[0].length) : this.text);
      // La page porte déjà ce titre : le premier « # » ne le répète pas.
      const first = /^\s*#\s+(.+?)[ \t]*(\n|$)/.exec(body);
      if (first && first[1].toLowerCase() === this.title.toLowerCase()) body = body.slice(first[0].length);
      return [
        front && this.frontmatter && h('details', { class: 'props' }, h('summary', {}, 'Propriétés'), h('pre', {}, front[1])),
        this.decorate ? this.decorated(body)
          : body.trim() ? h('div', { class: 'md', html: md(body) })
            : h('p', { class: 'empty' }, 'Pas encore de contenu.'),
      ];
    });
  }

  decorated(body) {
    const el = h('div', { class: 'md', html: md(body) });
    this.decorate(el);
    return el;
  }

  start() {
    if (this.mtime === null) return;
    this.draft = { texte: this.text, base: this.text, mtime: this.mtime };
    store.drafts.set(this.key, this.draft);
    this.edit();
    // Saisie aussi longue que le texte : ouvrir en haut, sans filer vers la fin.
    const area = this.el.querySelector('textarea');
    area.setSelectionRange(0, 0);
    area.focus({ preventScroll: true });
  }

  close() {
    this.draft = null;
    store.drafts.delete(this.key);
    if (this.el.contains(document.activeElement)) document.activeElement.blur();
    delete this.el.dataset.sig;
    this.view();
  }

  edit() {
    delete this.el.dataset.sig;
    const area = h('textarea', {
      class: 'source', 'aria-label': 'Contenu', spellcheck: 'true', value: this.draft.texte,
      oninput: () => { this.draft.texte = area.value; unfold(area, 600); },
      onkeydown: (ev) => {
        if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); this.commit(); }
      },
    });
    this.conflict = h('div');
    this.el.replaceChildren(this.conflict, area, h('div', { class: 'actions' },
      h('button', { class: 'btn primary', onclick: () => this.commit() }, 'Enregistrer'),
      h('button', {
        class: 'btn ghost',
        onclick: () => {
          if (this.draft.texte === this.draft.base || confirm('Abandonner vos modifications ?')) this.close();
        },
      }, 'Annuler'),
      h('span', { class: 'hint' }, 'Ctrl+Entrée enregistre')));
    requestAnimationFrame(() => unfold(area, 600));
  }

  async commit() {
    const draft = this.draft;
    if (!draft) return;
    try {
      const mtime = await this.save(draft.texte, draft.mtime);
      this.text = draft.texte;
      this.mtime = mtime;
      this.close();
      await this.reload();
    } catch (e) {
      if (e.status === 409) this.showConflict();
      else banner(this.host, e.message, () => this.commit());
    }
  }

  showConflict() {
    this.conflict.replaceChildren(h('div', { class: 'conflict', role: 'alert' },
      h('strong', {}, 'Le fichier a été modifié entre-temps.'),
      h('p', {}, 'Votre saisie est conservée ci-dessous. Chargez la version actuelle pour la comparer avant d’enregistrer.'),
      h('button', {
        class: 'btn small',
        onclick: () => attempt(this.host, async () => {
          await this.reload();
          this.draft.mtime = this.mtime;
          this.draft.base = this.text;
          this.conflict.replaceChildren(h('div', { class: 'conflict' },
            h('strong', {}, 'Version actuelle chargée.'),
            h('p', {}, 'Reportez ce qui vous manque : « Enregistrer » remplacera cette version par votre saisie.'),
            h('pre', {}, this.text)));
        }),
      }, 'Charger la version actuelle')));
    this.conflict.scrollIntoView({ block: 'nearest' });
  }
}

// Un texte long se déplie en entier (field-sizing, app.css) : seul le volet défile. À défaut, hauteur bornée.
function unfold(area, max) {
  if (!CSS.supports('field-sizing', 'content')) grow(area, max);
}

function grow(area, max) {
  if (!area.offsetParent) return; // masqué : hauteur naturelle conservée
  area.style.height = 'auto';
  area.style.height = Math.min(area.scrollHeight + 2, max) + 'px';
}

const eventKey = (e) => `${e.h}|${e.t}|${e.texte}`;

const catalogue = new Map(); // commandes relevées, une fois par profil
let applicationCommands = [];
const ALIASES = { profil: 'harnais', harness: 'harnais', modele: 'model', 'modèle': 'model' };
const norm = (s) => String(s).normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

// Préfixe d'abord, puis inclusion.
function rank(items, needle, keys) {
  const n = norm(needle);
  const score = (item) => {
    const words = keys(item).map(norm);
    if (words.some((w) => w.startsWith(n))) return 0;
    return words.some((w) => w.includes(n)) ? 1 : 2;
  };
  return items.map((item) => [score(item), item]).filter(([s]) => s < 2)
    .sort((a, b) => a[0] - b[0]).map(([, item]) => item);
}

export class Conversation {
  constructor(cible, { scroller, host, onEnd, onFiles, onState }) {
    Object.assign(this, { cible, scroller, host, onEnd, onFiles, onState });
    this.effectiveProfile = '';  // profil que le serveur utilisera réellement
    this.pending = Promise.resolve();
    this.models = {};           // modèle mémorisé par profil, côté serveur
    this.known = new Map();     // modèles proposés par profil
    this.ended = []; // fichiers relevés par la dernière exécution
    this.active = false;
    this.log = h('div', { class: 'log', 'aria-live': 'polite', dataset: { base: cible.slice(2) } }, skeleton(3));
    this.running = h('div', { class: 'running-line', hidden: true },
      h('span', { class: 'dot running' }), h('span', {}, 'Exécution en cours…'));
    this.el = h('div', { class: 'conversation' }, this.log, this.running);
    this.composer = this.buildComposer();
    this.syncProfile(true);
    this.stick = false;
    this.onScroll = () => {
      const s = this.scroller;
      this.stick = s.scrollHeight - s.scrollTop - s.clientHeight < 48;
    };
    scroller.addEventListener('scroll', this.onScroll, { passive: true });
    this.connect();
  }

  // Le flux est ouvert avant la lecture de l'historique pour ne rien perdre.
  connect() {
    let pending = [];
    let lost = false;
    let seen = new Map();
    const push = (ev) => {
      const k = eventKey(ev);
      if (seen.get(k) > 0) { seen.set(k, seen.get(k) - 1); return; } // déjà dans l'historique
      this.add(ev, true);
    };
    const load = async () => {
      pending ||= [];
      try {
        const data = await api('GET', '/conversation' + q({ cible: this.cible }));
        if (this.dead) return;
        this.log.replaceChildren();
        this.raw = null;
        this.ended = [];
        seen = new Map();
        for (const ev of data.evenements || []) {
          seen.set(eventKey(ev), (seen.get(eventKey(ev)) || 0) + 1);
          this.add(ev, false);
        }
        this.applyState(data);
        this.empty();
        if (!data.en_attente) this.releaseQueue();
        this.showQueue();
        this.setActive(data.active);
        this.onFiles?.();
        const queued = pending || [];
        pending = null;
        queued.forEach(push);
        if (this.stick) this.bottom();
        this.onLoad?.();
      } catch (e) {
        if (this.dead) return;
        this.log.replaceChildren();
        if (!e.muet) banner(this.host, e.message, load);
      }
    };
    this.source = new EventSource('/api/flux' + q({ cible: this.cible }));
    this.source.onmessage = (msg) => {
      let ev;
      try { ev = JSON.parse(msg.data); } catch { return; }
      if (!ev?.t || ev.t === 'etat') return;
      if (pending) pending.push(ev); else push(ev);
    };
    this.source.onerror = () => { lost = true; };
    this.source.onopen = () => { if (lost) { lost = false; load(); } };
    load();
  }

  empty() {
    if (this.log.childElementCount) return;
    this.log.append(h('p', { class: 'empty' }, this.cible.startsWith('d:')
      ? 'Vous parlez au responsable de ce niveau. Il voit ses tâches et supervise les niveaux inférieurs.'
      : 'Aucun échange : écrivez à l’exécutant de cette tâche.'));
  }

  add(ev, live) {
    this.log.querySelector(':scope > .empty')?.remove();
    const afterCommand = this.commandShown;
    this.commandShown = ev.t === 'utilisateur' && Boolean(ev.commande);
    if (ev.t !== 'brut') this.raw = null;
    const node = this.render(ev, afterCommand);
    if (node) this.log.append(node);
    this.showQueue();
    if (!live) return;
    if (ev.t === 'fin') {
      if (!ev.suite) this.setActive(false); // « suite » : l'exécution reprend aussitôt
      this.onFiles?.();
      this.onEnd?.(ev);
    }
    else if (ev.attente_ressources || (ev.t !== 'erreur' && ev.t !== 'systeme' && !ev.commande)) this.setActive(true);
    if (this.stick) this.bottom();
  }

  render(ev, afterCommand) {
    let node;
    switch (ev.t) {
      case 'utilisateur':
        if (ev.commande) {
          node = h('div', { class: 'msg command', title: fmtTime(ev.h) }, ev.texte);
          break;
        }
        node = h('div', { class: 'msg user' }, h('div', { class: 'bubble' }, ev.texte),
          h('small', {}, [profileLabel(ev.profil), ev.modele, fmtTime(ev.h)].filter(Boolean).join(' · '),
            ev.en_attente && h('span', { class: 'waiting' }, ' · en attente')));
        break;
      case 'texte':
        node = h('div', { class: 'msg agent' },
          h('div', { class: 'md', html: md(ev.texte) }),
          h('small', {}, [profileLabel(ev.profil), fmtTime(ev.h)].filter(Boolean).join(' · ')));
        break;
      case 'outil': {
        const text = String(ev.texte ?? '');
        node = h('details', { class: 'tool' }, h('summary', {}, text.split('\n')[0] || 'outil'), h('pre', {}, text));
        break;
      }
      case 'erreur':
        node = h('div', { class: 'msg error' }, h('pre', {}, ev.texte), ev.limite && h('small', {}, 'Limite d’usage atteinte'),
          ev.interrompue && h('a', {
            class: 'link', href: '#/',
            onclick: (ev2) => { ev2.preventDefault(); this.host.dispatchEvent(new CustomEvent('gb:today', { bubbles: true })); },
          }, 'Voir les exécutions interrompues'));
        break;
      case 'brut':
        if (!this.raw) {
          this.raw = h('pre');
          this.log.append(h('details', { class: 'raw' }, h('summary', {}, 'détails'), this.raw));
        }
        this.raw.append((ev.texte ?? '') + '\n');
        break;
      case 'fin': {
        // La file part maintenant, ou elle a été annulée : plus rien n'attend.
        this.releaseQueue();
        this.ended = ev.fichiers || [];
        const failed = ev.code !== undefined && ev.code !== null && ev.code !== 0;
        node = h('div', { class: failed || ev.limite ? 'end failed' : 'end' },
          h('span', {}, [
            ev.limite ? 'Limite d’usage atteinte' : failed ? `Exécution terminée en échec (code ${ev.code})` : 'Exécution terminée',
            ev.texte, fmtTime(ev.h)].filter(Boolean).join(' · ')));
        break;
      }
      default:
        node = ev.attente_ressources
          ? h('div', { class: 'system resources', role: 'status' },
            h('strong', {}, 'En attente de ressources…'), ev.texte && h('span', {}, ev.texte))
          : ev.alerte
          ? h('div', { class: 'system warning', role: 'alert' }, ev.texte)
          : h('div', { class: afterCommand ? 'system result' : 'system' }, ev.texte);
    }
    return node;
  }

  setActive(active) {
    this.active = Boolean(active);
    this.running.hidden = !this.active;
    this.stopButton.hidden = !this.active;
    // L'envoi reste possible : pendant une exécution, le message prend la file.
    this.sendButton.textContent = this.active ? 'Envoyer ensuite' : 'Envoyer';
    this.sendButton.title = this.active ? 'Le message partira dès la fin du traitement en cours (Ctrl+Entrée)' : 'Ctrl+Entrée';
  }

  releaseQueue() {
    for (const mark of this.log.querySelectorAll('.waiting')) mark.remove();
  }

  showQueue() {
    const n = this.log.querySelectorAll('.waiting').length;
    this.queueNote.hidden = !n;
    this.queueNote.textContent = n > 1 ? `${n} messages en attente` : `${n} message en attente`;
  }

  bottom() {
    this.scroller.scrollTop = this.scroller.scrollHeight;
    this.stick = true;
  }

  effective() {
    return this.effectiveProfile || store.etat?.profils?.find((p) => p.defaut)?.id || '';
  }

  // Ce que le serveur a mémorisé pour cette conversation.
  applyState(data) {
    this.models = data.modeles || {};
    this.effectiveProfile = data.profil_effectif || data.profil || '';
    this.syncProfile(true);
    this.onState?.(data);
  }

  async refreshState() {
    try {
      const data = await api('GET', '/conversation' + q({ cible: this.cible }));
      if (this.dead) return;
      this.models = data.modeles || {};
      this.effectiveProfile = data.profil_effectif || data.profil || '';
      this.syncProfile();
      if (data.en_attente === 0) { this.releaseQueue(); this.showQueue(); }
      this.onState?.(data);
    } catch { /* la prochaine lecture recalera les sélecteurs */ }
  }

  // La pastille résume le choix ; le menu le change.
  syncProfile(force = false) {
    const id = this.effective();
    const signature = JSON.stringify([id, store.etat?.profils, this.models]);
    if (!force && signature === this.signature) return;
    this.signature = signature;
    this.renderPill();
    this.loadModels(id);
  }

  async loadModels(id) {
    if (!id || this.known.has(id)) return;
    this.known.set(id, null); // lecture en cours
    try {
      const { modeles } = await api('GET', '/modeles' + q({ profil: id }));
      this.known.set(id, modeles || []);
    } catch (e) {
      this.known.delete(id);
      toast('Modèles indisponibles : ' + e.message, true);
    }
    if (this.dead) return;
    if (this.effective() === id) this.renderPill();
    this.suggest();
  }

  renderPill() {
    const id = this.effective();
    const model = this.models[id];
    const text = [profileLabel(id) || 'Harnais', model].filter(Boolean).join(' · ');
    this.pill.textContent = text;
    this.pill.title = 'Harnais et modèle : ' + text;
    if (!this.picker.hidden) this.renderPicker();
  }

  togglePicker(open = this.picker.hidden) {
    this.custom = false;
    this.picker.hidden = !open;
    this.pill.setAttribute('aria-expanded', String(open));
    document.removeEventListener('pointerdown', this.outside, true);
    if (!open) return;
    this.outside = (ev) => {
      if (!this.picker.contains(ev.target) && ev.target !== this.pill) this.togglePicker(false);
    };
    document.addEventListener('pointerdown', this.outside, true);
    this.menu.hidden = true;
    this.renderPicker();
    (this.picker.querySelector('[aria-checked=true]') || this.picker.querySelector('button:not(:disabled)'))?.focus();
  }

  choose(command) {
    this.togglePicker(false);
    this.pill.focus();
    this.command(command);
  }

  renderPicker() {
    const id = this.effective();
    const current = this.models[id] || '';
    const list = this.known.get(id) || [];
    const focused = this.picker.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    const item = (key, label, note, checked, action, disabled = false) => h('button', {
      type: 'button', role: 'menuitemradio', 'aria-checked': String(checked), disabled, dataset: { key }, onclick: action,
    }, h('span', {}, label), note && h('small', {}, note));
    const models = [{ id: '', libelle: 'Modèle par défaut' }, ...list];
    if (current && !list.some((m) => m.id === current)) models.push({ id: current, libelle: current });
    const input = this.custom && h('input', {
      type: 'text', class: 'mono', 'aria-label': 'Nom exact du modèle', placeholder: 'Nom exact du modèle',
      autocomplete: 'off', spellcheck: 'false', dataset: { key: 'saisie' },
      onkeydown: (ev) => {
        if (ev.key !== 'Enter') return;
        ev.preventDefault();
        const name = input.value.trim();
        if (name) this.choose('/model ' + name);
      },
    });
    this.picker.replaceChildren(...[
      h('h3', {}, 'Harnais'),
      ...(store.etat?.profils || []).map((p) => item('p:' + p.id, p.libelle, [p.defaut && 'défaut',
        p.epuise_jusqua && 'épuisé jusqu’à ' + fmtTime(p.epuise_jusqua), !p.installe && 'non installé'].filter(Boolean).join(' · '),
      p.id === id, () => this.choose('/harnais ' + p.id), !p.installe)),
      h('h3', {}, 'Modèle'),
      ...models.map((m) => item('m:' + m.id, m.libelle, '', m.id === current, () => this.choose('/model ' + (m.id || 'defaut')))),
      item('autre', 'Autre…', '', false, () => { this.custom = true; this.renderPicker(); this.picker.querySelector('input').focus(); }),
      input,
    ].filter(Boolean));
    if (focused) [...this.picker.querySelectorAll('[data-key]')].find((n) => n.dataset.key === focused)?.focus();
  }

  pickerKey(ev) {
    if (ev.key === 'Escape') {
      ev.preventDefault();
      ev.stopPropagation();
      this.togglePicker(false);
      this.pill.focus();
    } else if (ev.key === 'Tab') this.togglePicker(false);
    else if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') {
      ev.preventDefault();
      const items = [...this.picker.querySelectorAll('button:not(:disabled), input')];
      const at = items.indexOf(document.activeElement);
      items[(at + (ev.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus();
    }
  }

  // Les envois se suivent : un changement de sélecteur précède le message qui le suit.
  command(texte) {
    this.pending = this.pending.then(async () => {
      const ok = await attempt(this.host, () => this.post(texte));
      if (!ok) this.syncProfile(true);
    });
    return this.pending;
  }

  async post(texte) {
    const res = await api('POST', '/message', { cible: this.cible, texte });
    if (res.commande) {
      if (res.profil) {
        this.effectiveProfile = res.profil;
        this.models[res.profil] = res.modele || '';
      }
      this.syncProfile(true);
    } else if (res.profil) this.setActive(true);
    this.bottom();
  }

  // ----- Commandes « / » -----
  async loadCommands(id) {
    if (catalogue.has(id)) return;
    catalogue.set(id, null); // lecture en cours
    try {
      const data = await api('GET', '/commandes' + q({ cible: this.cible, ...(id && { profil: id }) }));
      applicationCommands = data.application || [];
      catalogue.set(id, { natif: data.natif, harnais: data.harnais || [] });
    } catch (e) {
      catalogue.delete(id);
      toast('Commandes indisponibles : ' + e.message, true);
      return;
    }
    if (!this.dead) this.suggest();
  }

  // Propositions pour la saisie : { items, notes, complete }.
  proposals(value) {
    const match = /^\/([^\s]*)(\s+(.*))?$/.exec(value);
    if (!match) return null;
    const [, typed, spaced, arg = ''] = match;
    const name = ALIASES[typed.toLowerCase()] || typed.toLowerCase();
    const id = this.effective();
    const profile = store.etat?.profils?.find((p) => p.id === id);
    const head = spaced === undefined ? `/${typed} ` : value.slice(0, value.length - arg.length);
    const wanted = arg.trim();
    if (name === 'harnais') {
      const items = rank(store.etat?.profils || [], wanted, (p) => [p.libelle, p.id]).map((p) => ({
        insert: head + p.libelle, also: [head + p.id], title: p.libelle, args: p.id, disabled: !p.installe,
        desc: !p.installe ? 'non installé' : [p.defaut && 'par défaut', p.id === id && 'utilisé ici',
          p.epuise_jusqua && 'épuisé jusqu’à ' + fmtTime(p.epuise_jusqua)].filter(Boolean).join(' · '),
      }));
      const exact = (store.etat?.profils || []).some((p) => [p.id, p.libelle].map(norm).includes(norm(wanted)));
      return { items, notes: [], complete: exact || spaced === undefined };
    }
    if (name === 'model') {
      const models = this.known.get(id);
      if (!models) this.loadModels(id);
      const all = [{ id: 'defaut', libelle: 'Modèle par défaut' }, ...(models || [])];
      const items = rank(all, wanted, (m) => [m.id, m.libelle]).map((m) => ({
        insert: head + m.id, title: m.id, desc: m.libelle === m.id ? '' : m.libelle,
      }));
      return { items, notes: models ? [] : ['Lecture des modèles…'], complete: spaced === undefined || all.some((m) => m.id === wanted) };
    }
    if (spaced !== undefined) return null; // arguments d'une commande : saisie libre
    this.loadCommands(id);
    const known = catalogue.get(id);
    const app = rank(applicationCommands, typed, (c) => [c.nom]).map((c) => ({
      insert: `/${c.nom}${c.arguments ? ' ' : ''}`, title: '/' + c.nom, args: c.arguments, desc: c.description,
    }));
    const native = rank(known?.harnais || [], typed, (n) => [n]).map((n) => ({
      insert: '/' + n, title: '/' + n, group: `Commandes de ${profile?.libelle || id}`,
    }));
    const notes = [];
    if (!known) notes.push('Lecture des commandes…');
    else if (known.natif === false) notes.push(`${profile?.libelle || id} n’accepte pas de commande “/”`);
    const complete = applicationCommands.some((c) => c.nom === name) || (known?.harnais || []).includes(typed);
    return { items: [...app, ...native], notes, complete };
  }

  suggest(keep = false) {
    const area = this.area;
    if (!area) return;
    const value = area.value;
    const found = this.dismissed === value || document.activeElement !== area ? null : this.proposals(value);
    this.found = found;
    this.items = found?.items || [];
    const usable = this.items.filter((i) => !i.disabled);
    // Une commande déjà complète part sur Entrée : rien n'est présélectionné.
    if (!keep || !usable.includes(this.selected)) {
      const previous = keep && this.items.find((i) => i.insert === this.selected?.insert && !i.disabled);
      this.selected = previous || (found?.complete ? null : usable[0] || null);
    }
    this.renderMenu(found);
    this.renderGhost(found);
  }

  renderGhost(found) {
    const value = this.area.value;
    let ghost = '';
    this.accept = null;
    if (found && this.area.selectionStart === value.length) {
      const candidates = [this.selected, ...this.items].filter((i) => i && !i.disabled);
      for (const item of candidates) {
        const text = [item.insert, ...(item.also || [])].find((t) => norm(t).startsWith(norm(value)) && t.trim().length > value.length);
        if (!text) continue;
        ghost = text.slice(value.length).trimEnd();
        this.accept = text;
        break;
      }
    }
    this.ghost.replaceChildren(h('span', {}, value), h('em', {}, ghost));
    this.ghost.scrollTop = this.area.scrollTop;
  }

  renderMenu(found) {
    this.menu.hidden = !found || (!found.items.length && !found.notes.length);
    if (this.menu.hidden) return this.menu.replaceChildren();
    const rows = [];
    let group = '';
    // La ligne d'information se place sous les commandes de l'application.
    for (const item of found.items) {
      if (item.group && item.group !== group) { group = item.group; rows.push(h('h3', {}, group)); }
      rows.push(h('button', {
        type: 'button', role: 'option', disabled: item.disabled, 'aria-selected': String(item === this.selected),
        onmousedown: (ev) => ev.preventDefault(), // la saisie garde le focus
        onclick: () => this.insert(item.insert),
      }, h('b', {}, item.title), item.args && h('i', {}, item.args), h('span', {}, item.desc || '')));
    }
    for (const note of found.notes) rows.push(h('p', {}, note));
    this.menu.replaceChildren(...rows);
    this.menu.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' });
  }

  insert(text) {
    const area = this.area;
    area.value = text;
    store.drafts.set('msg:' + this.cible, text);
    area.focus();
    area.setSelectionRange(text.length, text.length);
    this.dismissed = null;
    grow(area, 180);
    this.suggest();
  }

  move(delta) {
    const usable = this.items.filter((i) => !i.disabled);
    if (!usable.length) return;
    const at = usable.indexOf(this.selected);
    this.selected = usable[at < 0 ? (delta > 0 ? 0 : usable.length - 1) : (at + delta + usable.length) % usable.length];
    this.renderMenu(this.found);
    this.renderGhost(this.found);
  }

  buildComposer() {
    const key = 'msg:' + this.cible;
    let busy = false;
    const send = async () => {
      const texte = area.value.trim();
      if (!texte || busy) return;
      busy = true;
      await this.pending;
      await attempt(this.host, async () => {
        await this.post(texte);
        area.value = '';
        store.drafts.delete(key);
        grow(area, 180);
        this.suggest();
      });
      busy = false;
    };
    const onKey = (ev) => {
      const open = !this.menu.hidden;
      const atEnd = area.selectionStart === area.value.length;
      const command = area.value.startsWith('/') && !area.value.includes('\n');
      if (ev.isComposing) return;
      if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); send(); }
      else if (ev.key === 'Enter' && command && !ev.shiftKey) {
        ev.preventDefault();
        const item = open && this.selected;
        if (item && item.insert.trim() !== area.value.trim()) this.insert(item.insert);
        else send();
      } else if ((ev.key === 'Tab' && !ev.shiftKey || ev.key === 'ArrowRight' && atEnd) && this.accept) {
        ev.preventDefault();
        this.insert(this.accept);
      } else if (open && (ev.key === 'ArrowDown' || ev.key === 'ArrowUp')) {
        ev.preventDefault();
        this.move(ev.key === 'ArrowDown' ? 1 : -1);
      } else if (open && ev.key === 'Escape') {
        ev.preventDefault();
        ev.stopPropagation();
        this.dismissed = area.value;
        this.suggest();
      }
    };
    const area = h('textarea', {
      rows: 1, 'aria-label': 'Message', title: 'Ctrl+Entrée envoie, « / » liste les commandes', dataset: { key },
      placeholder: this.cible.startsWith('d:') ? 'Écrire au responsable…  / pour les commandes' : 'Écrire à l’exécutant…  / pour les commandes',
      value: store.drafts.get(key) || '', autocomplete: 'off',
      oninput: () => { store.drafts.set(key, area.value); this.dismissed = null; grow(area, 180); this.suggest(); },
      onkeydown: onKey,
      onkeyup: (ev) => { if (ev.key === 'ArrowLeft' || ev.key === 'Home' || ev.key === 'End') this.suggest(true); },
      onclick: () => this.suggest(true),
      onscroll: () => { this.ghost.scrollTop = area.scrollTop; },
      onfocus: () => this.suggest(),
      onblur: () => { this.menu.hidden = true; this.ghost.replaceChildren(); },
    });
    this.area = area;
    this.ghost = h('div', { class: 'phantom', 'aria-hidden': 'true' });
    this.menu = h('div', { class: 'commands', role: 'listbox', 'aria-label': 'Commandes', hidden: true });
    this.sendButton = h('button', { class: 'btn primary', onclick: send, title: 'Ctrl+Entrée' }, 'Envoyer');
    this.queueNote = h('p', { class: 'queue-note', role: 'status', hidden: true });
    this.stopButton = h('button', {
      class: 'btn ghost danger', hidden: true,
      onclick: () => attempt(this.host, () => api('POST', '/stop', { cible: this.cible })),
    }, 'Arrêter');
    this.pill = h('button', {
      type: 'button', class: 'pill', 'aria-haspopup': 'menu', 'aria-expanded': 'false', onclick: () => this.togglePicker(),
    });
    this.picker = h('div', {
      class: 'picker', role: 'menu', 'aria-label': 'Harnais et modèle', hidden: true, onkeydown: (ev) => this.pickerKey(ev),
    });
    requestAnimationFrame(() => grow(area, 180));
    return h('div', { class: 'composer' }, this.menu,
      h('div', { class: 'input-wrap' }, area, this.ghost),
      this.queueNote,
      h('div', { class: 'composer-actions' }, this.pill,
        h('span', { class: 'push' }, this.stopButton, this.sendButton)),
      this.picker);
  }

  // Onglet masqué : libérer la connexion (six au plus par origine en HTTP/1.1).
  pause() { this.source.close(); }
  resume() { if (!this.dead) { this.source.close(); this.connect(); } }

  destroy() {
    this.dead = true;
    document.removeEventListener('pointerdown', this.outside, true);
    this.source.close();
    this.scroller.removeEventListener('scroll', this.onScroll);
  }
}

// Alerte sur les fichiers protégés, puis fichiers créés en attente de tri.
function renderFiles(zone, ended, files, target, host, done) {
  const guarded = ended.filter((f) => f.protege && f.etat !== 'cree');
  const waiting = files.filter((f) => f.etat === 'cree' && f.tri === 'attente');
  patch(zone, [guarded, waiting], () => [
    guarded.length > 0 && h('div', { class: 'alert protected', role: 'alert' },
      h('strong', {}, guarded.length > 1 ? 'Des fichiers protégés ont été touchés' : 'Un fichier protégé a été touché'),
      guarded.map((f) => h('div', {}, h('code', {}, f.chemin), ` ${f.etat === 'supprime' ? 'supprimé' : 'modifié'}`))),
    waiting.length > 0 && h('div', { class: 'alert tri' },
      h('strong', {}, `Fichiers créés à trier (${waiting.length})`),
      waiting.map((f) => h('div', { class: 'sortfile' },
        h('code', {}, f.chemin),
        f.ephemere ? h('span', { class: 'chip' }, 'éphémère') : h('span'),
        h('span', { class: 'actions' }, sortButtons(host, { ...target, chemin: f.chemin }, done))))),
  ]);
}

class View {
  constructor(el) {
    this.el = el;
    this.bar = h('header', { class: 'bar' });
    this.body = h('div', { class: 'scroll' });
    this.foot = h('div', { class: 'foot' });
    el.replaceChildren(this.bar, this.body, this.foot);
    this.seq = 0;
    this.applied = 0;
  }

  async fetch(path) {
    const seq = ++this.seq;
    try {
      const data = await api('GET', path);
      if (this.dead || seq < this.applied) return null;
      this.applied = seq;
      this.el.querySelector(':scope > .banner')?.remove();
      return data;
    } catch (e) {
      if (!this.dead && seq === this.seq) {
        if (!this.loaded) this.body.replaceChildren();
        banner(this.el, e.message, () => this.refresh());
      }
      return null;
    }
  }

  destroy() {
    this.dead = true;
  }
}

// Une note Markdown : son fichier, rendu puis modifiable tel quel.
export class NoteView extends View {
  constructor(el, chemin, { level }) {
    super(el);
    this.chemin = chemin;
    this.level = level;
    this.name = chemin.split('/').pop();
    this.editor = new Editable('note:' + chemin, {
      host: el,
      frontmatter: !chemin.includes('/taches/') && !chemin.startsWith('taches/'),
      save: async (contenu, mtime) => (await api('PUT', '/note', { chemin, contenu, mtime })).mtime,
      reload: () => this.refresh(),
    });
    this.primary = h('span', { class: 'slot' });
    this.editButton = h('button', {
      class: 'btn small', onclick: () => { this.editor.start(); this.editButton.hidden = true; },
    }, 'Modifier');
    this.bar.classList.add('doc-bar');
    const id_ = docId(this.name, chemin, level, false);
    this.heading = id_.querySelector('h1');
    this.bar.replaceChildren(id_, this.primary, this.editButton,
      ...this.secondary(), download(chemin, 'cerveau', this.name));
    this.props = h('div', { class: 'props-band' });
    this.alerts = h('div', { class: 'alerts' });
    this.after = h('div');
    this.sheet = h('div', { class: 'zone last sheet-body' }, this.editor.el);
    this.body.replaceChildren(skeleton(8));
    this.editor.el.addEventListener('click', () => { this.editButton.hidden = Boolean(this.editor.draft); });
  }

  secondary() {
    return [bookmark(this.chemin, 'cerveau', this.name), h('button', {
      class: 'btn small',
      onclick: async () => {
        try {
          await api('POST', '/ouvrir', { chemin: this.chemin, source: 'cerveau' });
          toast('Ouvert dans l’application par défaut');
        } catch (e) { toast(e.message, true); }
      },
    }, 'Ouvrir'), trash(this.chemin, 'cerveau', this.name, () => { this.dead = true; this.editor.close(); this.onDeleted?.(); })];
  }

  async refresh() {
    const note = await this.fetch('/note' + q({ chemin: this.chemin }));
    if (!note) return;
    this.mount();
    this.title ??= note.titre;
    this.setTitle(this.title);
    this.editor.update(note.contenu || '', note.mtime);
    this.editButton.hidden = Boolean(this.editor.draft);
  }

  mount() {
    if (this.loaded) return;
    this.loaded = true;
    this.body.replaceChildren(this.props, this.alerts, this.sheet, this.after);
  }

  setTitle(title) {
    this.title = title;
    this.heading.textContent = title;
    this.heading.title = title;
    this.editor.title = title;
  }

  save() { if (this.editor.draft) this.editor.commit(); }

  dirty() {
    const draft = this.editor.draft;
    return Boolean(draft && draft.texte !== draft.base);
  }

  discard() { this.editor.close(); }
}

const nextRun = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

// Une tâche : la même page qu'une note, avec ses propriétés et la possibilité de la confier à l'agent.
export class TaskView extends NoteView {
  constructor(el, id, { level, onRun, onArchived, onMoved, levels, onConversation, ended }) {
    super(el, id, { level });
    this.id = id;
    this.onConversation = onConversation;
    this.onRun = onRun;
    this.onArchived = onArchived;
    this.onMoved = onMoved;
    this.levels = levels;
    this.ended = ended || []; // fichiers relevés par la dernière exécution
    this.starSlot = h('span', { class: 'slot' });
    const line = h('div', { class: 'title-line' });
    this.heading.replaceWith(line);
    line.append(this.starSlot, this.heading);
    this.reading = 0;
    this.read = 0; // dernière réponse de /tache affichée
    this.build();
    this.refresh();
  }

  secondary() { return []; } // « Confier à l'agent » prend la place d'« Ouvrir »

  // Le fichier est rendu tel quel, puis ses sections deviennent manipulables.
  decorate(page) {
    const t = this.task;
    if (!t) return;
    const headings = [...page.children].filter((el) => el.tagName === 'H3');
    const find = (name) => headings.find((el) => el.textContent.trim() === name);
    const content = (heading) => {
      const nodes = [];
      for (let el = heading.nextElementSibling; el && !/^H[23]$/.test(el.tagName); el = el.nextElementSibling) nodes.push(el);
      return nodes;
    };
    const registre = find('Registre');
    // Une zone absente prend sa place avant le registre.
    const place = (...nodes) => { if (registre) registre.before(...nodes); else page.append(...nodes); };

    for (const [zone, name] of [['fini', 'Fini quand'], ['deroule', 'Déroulé']]) {
      let heading = find(name);
      const boxes = heading ? content(heading).flatMap((el) => [...el.querySelectorAll('input[type=checkbox]')]) : [];
      boxes.forEach((box, i) => this.wireBox(box, zone, i));
      if (zone === 'deroule') boxes.find((box) => !box.checked)?.closest('li').classList.add('current');
      if (boxes.length || zone !== 'fini') continue;
      if (!heading) {
        heading = h('h3', {}, name);
        const first = find('Déroulé') || find('État') || find('Notes');
        if (first) first.before(heading); else place(heading);
      }
      heading.after(this.criterionForm());
    }

    for (const [zone, name, invite] of [['etat', 'État', 'Décrire où en est la tâche…'],
      ['notes', 'Notes', 'Ajouter des notes…']]) {
      let heading = find(name);
      if (heading) content(heading).forEach((el) => el.remove());
      else {
        heading = h('h3', {}, name);
        place(heading);
      }
      heading.after(this.zoneBlock(zone, name, invite));
    }
  }

  wireBox(box, zone, i) {
    box.disabled = false;
    box.dataset.key = `${zone}:${i}`;
    box.setAttribute('aria-label', box.closest('li').textContent.trim());
    box.onchange = async () => {
      const fait = box.checked;
      box.disabled = true;
      try {
        this.task = await api('POST', '/case', { id: this.id, zone, i, fait });
        await this.refresh();
        this.el.querySelector(`[data-key="${zone}:${i}"]`)?.focus({ preventScroll: true });
      } catch (e) {
        box.checked = !fait;
        box.disabled = false;
        banner(this.el, e.message);
      }
    };
  }

  criterionForm() {
    const input = h('input', {
      type: 'text', maxlength: 200, autocomplete: 'off', placeholder: 'Ajouter un critère de fin', 'aria-label': 'Nouveau critère',
    });
    let busy = false;
    return h('form', {
      class: 'criterion',
      onsubmit: async (ev) => {
        ev.preventDefault();
        const texte = input.value.trim();
        if (!texte || busy) return;
        busy = true;
        await attempt(this.el, async () => {
          await this.addCriterion(texte);
          input.blur();
          await this.refresh();
        });
        busy = false;
      },
    }, h('p', { class: 'todo' }, 'Definition of Done à définir'),
    h('div', { class: 'quick' }, h('span', { 'aria-hidden': 'true' }, '+'), input, h('kbd', {}, 'Entrée')));
  }

  // Seule la section « Fini quand » du fichier reçoit la ligne.
  async addCriterion(texte) {
    const note = await api('GET', '/note' + q({ chemin: this.chemin }));
    const eol = note.contenu.includes('\r\n') ? '\r\n' : '\n';
    const lines = note.contenu.split(/\r?\n/);
    const line = '- [ ] ' + texte;
    const start = lines.findIndex((l) => /^##\s+Fini quand\s*$/.test(l));
    if (start < 0) {
      let at = lines.findIndex((l) => /^##\s/.test(l));
      if (at < 0) at = lines.length;
      lines.splice(at, 0, '## Fini quand', '', line, '');
    } else {
      let end = start + 1;
      while (end < lines.length && !/^##\s/.test(lines[end])) end++;
      let at = end;
      while (at > start + 1 && !lines[at - 1].trim()) at--;
      lines.splice(at, 0, ...(at === start + 1 ? ['', line] : [line]));
    }
    await api('PUT', '/note', { chemin: this.chemin, contenu: lines.join(eol), mtime: note.mtime });
  }

  // « État » et « Notes » s'éditent en place ; Ctrl+S ou la sortie du champ enregistrent.
  zoneBlock(zone, name, invite) {
    const text = this.task[zone] || '';
    const block = h('div', { class: 'zone-edit' });
    const key = `zone:${this.id}:${zone}`;
    const show = () => {
      this.zoneEdit = null;
      block.replaceChildren(text.trim()
        ? h('div', {
          class: 'zone-text', tabindex: 0, role: 'button', 'aria-label': 'Modifier : ' + name, html: md(text),
          onclick: (ev) => { if (!ev.target.closest('a')) open(); },
          onkeydown: (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); open(); } },
        })
        : h('button', { type: 'button', class: 'zone-invite', onclick: () => open() }, invite));
    };
    const open = () => {
      let done = false;
      const area = h('textarea', {
        rows: 3, 'aria-label': name, value: store.drafts.get(key) ?? text,
        oninput: () => { store.drafts.set(key, area.value); unfold(area, 500); },
        onblur: () => commit(),
        onkeydown: (ev) => {
          if (ev.key !== 'Escape') return;
          ev.preventDefault();
          ev.stopPropagation();
          done = true;
          store.drafts.delete(key);
          show();
        },
      });
      const commit = async () => {
        if (done || !area.isConnected) return;
        if (area.value === text) { done = true; store.drafts.delete(key); show(); return; }
        done = true;
        this.zoneEdit = null;
        try {
          const task = await api('PUT', '/zone', { id: this.id, zone, texte: area.value });
          store.drafts.delete(key);
          this.task = task;
          area.blur();
          delete this.editor.el.dataset.sig;
          await this.refresh();
        } catch (e) {
          done = false;
          this.zoneEdit = { commit, changed: () => true };
          banner(this.el, e.message, commit);
        }
      };
      this.zoneEdit = { commit, changed: () => !done && area.value !== text };
      block.replaceChildren(area);
      area.focus();
      unfold(area, 500);
    };
    show();
    return block;
  }

  save() { if (this.zoneEdit) this.zoneEdit.commit(); else super.save(); }
  dirty() { return Boolean(this.zoneEdit?.changed()) || super.dirty(); }
  discard() {
    this.zoneEdit = null;
    super.discard();
  }

  build() {
    this.editor.decorate = (page) => this.decorate(page);
    this.summary = h('div', { class: 'props-line' });
    this.fields = h('div', { class: 'task-head' });
    this.more = h('div', { class: 'props-more', hidden: true },
      this.fields, this.buildHierarchy());
    this.moreButton = h('button', {
      class: 'btn small ghost', 'aria-expanded': 'false',
      onclick: () => this.toggleDetails(), 'aria-label': 'Détails',
    }, h('span', { class: 'wide' }, 'Détails'));
    this.removeButton = h('button', {
      class: 'btn small ghost danger', title: 'Mettre cette tâche à la corbeille',
      onclick: () => { if (this.task) this.remove(this.task); },
    }, 'Supprimer');
    this.origin = h('div', { class: 'origin' });
    this.props.replaceChildren(this.origin, h('div', { class: 'props-bar' }, this.summary, this.moreButton, this.removeButton), this.more);
    this.fields.addEventListener('focusout', (ev) => {
      if (this.fields.contains(ev.relatedTarget)) return;
      setTimeout(() => { if (!this.dead && this.task) this.renderFields(this.task); });
    });

    const key = 'reg:' + this.chemin;
    const line = h('input', {
      type: 'text', maxlength: 200, placeholder: 'Ajouter une ligne au registre', 'aria-label': 'Ligne de registre',
      value: store.drafts.get(key) || '', oninput: () => store.drafts.set(key, line.value),
    });
    let busy = false;
    this.after.replaceChildren(h('form', {
      class: 'quick register',
      onsubmit: async (ev) => {
        ev.preventDefault();
        const texte = line.value.trim();
        if (!texte || busy) return;
        busy = true;
        await attempt(this.el, async () => {
          await api('POST', '/registre', { id: this.chemin, texte });
          store.drafts.delete(key);
          line.value = '';
          await this.refresh();
        });
        busy = false;
      },
    }, h('span', { 'aria-hidden': 'true' }, '+'), line, h('kbd', {}, 'Entrée')));
  }

  // La bande et le bouton suivent la seule réponse de /tache ; le corps vient ensuite.
  async refresh() {
    const seq = ++this.reading;
    let task;
    try { task = await api('GET', '/tache' + q({ id: this.id })); }
    catch (e) {
      if (!this.dead) banner(this.el, e.message, () => this.refresh());
      return;
    }
    if (this.dead || seq < this.read) return;
    this.read = seq;
    this.task = task;
    this.title = task.titre;
    if (this.loaded) this.setTitle(task.titre);
    else this.heading.textContent = task.titre;
    for (const render of [this.renderStar, this.renderRun, this.renderSummary, this.renderFields, this.renderAlerts, this.renderHierarchy]) {
      try { render.call(this, task); }
      catch (e) { console.error(e); banner(this.el, 'Affichage partiel de la tâche : ' + e.message); }
    }
    // La page doit exister pour recevoir la bande, même si le corps tarde.
    this.mount();
    await super.refresh();
  }

  async validate(t) {
    const n = t.registre?.length || 0;
    const lines = n > 1 ? `Les ${n} lignes du registre seront versées` : n === 1
      ? 'La ligne du registre sera versée' : 'Le registre (vide) sera versé';
    if (!confirm(`${lines} dans l’historique du dossier et la tâche sera archivée.`)) { this.redrawSummary(); return; }
    const ok = await attempt(this.el, async () => {
      const res = await api('PATCH', '/tache', { id: this.id, statut: store.etat.roles.valide });
      if (!res.archivee) { await this.refresh(); return; }
      this.dead = true; // la tâche n'existe plus : ne plus la relire
      const moved = res.archivee.lignes;
      toast(`Validée : ${moved} ligne${moved > 1 ? 's versées' : ' versée'} dans ${res.archivee.historique}`);
      this.onArchived?.(t.niveau);
    });
    if (!ok) this.redrawSummary(); // refusée : la liste reprend le statut réel
  }

  redrawSummary() {
    if (this.dead || !this.task) return;
    delete this.summary.dataset.sig;
    if (this.summary.contains(document.activeElement)) document.activeElement.blur();
    this.renderSummary(this.task);
  }

  // Changer de projet : sous-tâches et conversation suivent.
  async move(t, select) {
    const ok = await attempt(this.el, async () => {
      const r = await api('POST', '/deplacement', { id: this.id, niveau: select.value });
      this.dead = true; // son adresse a changé : la fiche se rouvre au nouvel emplacement
      this.editor.close();
      toast(`Tâche rangée dans « ${r.niveau.split('/').pop()} »`);
      this.onMoved?.(r.id);
    });
    if (!ok && !this.dead) select.value = t.niveau;
  }

  async remove(t) {
    const n = t.registre?.length || 0;
    if (!confirm(`Supprimer « ${t.titre} » ?\n\nLe fichier ira à la corbeille${n
      ? `, avec ${n > 1 ? `les ${n} lignes` : 'la ligne'} de son registre : rien ne sera versé dans l’historique` : ''}. `
      + 'Les documents produits restent en place.')) return;
    await attempt(this.el, async () => {
      await api('POST', '/suppression', { id: this.id });
      this.dead = true; // la tâche n'existe plus : ne plus la relire
      this.editor.close();
      toast('Tâche mise à la corbeille');
      this.onArchived?.(t.niveau);
    });
  }

  renderStar(t) { this.starSlot.replaceChildren(star(t)); }

  renderRun(t) {
    const running = t.active || Boolean(store.etat?.actives?.includes('t:' + this.id));
    const finished = t.statut === store.etat?.roles?.termine;
    patch(this.primary, [running, finished, t.pilote, t.registre?.length], () => (finished && !running
      ? h('button', { class: 'btn small primary', onclick: () => this.validate(this.task) }, 'Valider et archiver')
      : running
      ? h('button', {
        class: 'btn small danger',
        onclick: () => attempt(this.el, () => api('POST', '/stop', { cible: 't:' + this.id })),
      }, 'Arrêter')
      : h('button', {
        class: 'btn small primary',
        onclick: async (ev) => {
          ev.target.disabled = true;
          const ok = await attempt(this.el, async () => {
            await api('POST', '/message', { cible: 't:' + this.id, texte: 'Traite la tâche.' });
            this.onRun?.(true);
          });
          if (!ok) ev.target.disabled = false;
        },
      }, t.pilote ? 'Confier au pilote' : 'Confier à l’agent')));
  }

  async change(fields) {
    let ok = true;
    try { await api('PATCH', '/tache', { id: this.id, ...fields }); }
    catch (e) {
      ok = false;
      banner(this.el, e.message); // refus du serveur tel quel (critères manquants)
    }
    delete this.summary.dataset.sig;
    delete this.fields.dataset.sig;
    // La liste déroulante garde le focus : le rendre pour rafraîchir.
    if (document.activeElement?.tagName === 'SELECT') document.activeElement.blur();
    if (ok) await this.refresh();
    else if (this.task) { this.renderSummary(this.task); this.renderFields(this.task); }
  }

  renderSummary(t) {
    patch(this.origin, [t.mere?.id, t.mere?.titre, t.mere?.routine], () => routineLink(t.mere));
    patch(this.summary, [t.statut, t.echeance, t.routine_active, t.routine, t.pilote, t.prochaine, t.routines_en_pause,
      t.fini_definie, t.fini_faits, t.fini_total, t.etapes_faites, t.etapes_total, t.priorite,
      store.etat?.statuts], () => {
      const statuses = store.etat?.statuts || [];
      return [
        h('span', { class: `status-select ${statusKind(t.statut, t.groupe)}` },
          h('span', { class: `dot ${statusKind(t.statut, t.groupe)}` }),
          h('select', { 'aria-label': 'Statut', onchange: (ev) => (ev.target.value === store.etat?.roles?.valide
            ? this.validate(this.task) : this.change({ statut: ev.target.value })) },
            !statuses.some((x) => x.valeur === t.statut) && h('option', { value: t.statut, selected: true }, t.libelle || t.statut),
            // « Validé » passe par la même confirmation que le bouton.
            statuses
              .map((x) => h('option', { value: x.valeur, selected: x.valeur === t.statut }, x.libelle)))),
        this.progressChip(t),
        !t.routine && this.priorityChip(t),
        t.echeance && this.dateInput(t, 'wide'),
        t.echeance && h('button', { class: 'chip narrow', title: 'Échéance', onclick: () => this.toggleDetails(true) },
          fmtDay(t.echeance)),
        t.routine_active && h('span', { class: 'chip routine', title: 'Routine : ' + t.routine },
          '↻ ', h('span', { class: 'wide' },
            t.routines_en_pause ? 'en pause' : t.prochaine ? nextRun.format(new Date(t.prochaine)) : t.routine),
          h('span', { class: 'narrow' },
            t.routines_en_pause ? 'pause' : t.prochaine ? fmtDay(t.prochaine.slice(0, 10)) : '')),
        t.pilote && h('span', { class: 'chip accent pilot', title: 'Pilote : ne réalise rien lui-même, délègue à ses subordonnés' }, 'Pilote'),
      ];
    });
  }

  progressChip(t) {
    if (t.fini_definie === false) {
      return h('button', {
        class: 'chip warn', title: 'Aucun critère de fin',
        onclick: () => this.editor.el.querySelector('.criterion input')?.focus(),
      }, h('span', { class: 'wide' }, 'Definition of Done à définir'), h('span', { class: 'narrow' }, 'DoD à définir'));
    }
    const parts = [t.fini_total > 0 && ['Fini', `${t.fini_faits}/${t.fini_total}`],
      t.etapes_total > 0 && ['Étapes', `${t.etapes_faites}/${t.etapes_total}`]].filter(Boolean);
    return parts.length > 0 && h('span', { class: 'chip progress' }, parts.map(([label, value], i) => [
      i > 0 && ' · ', h('span', { class: 'wide' }, label + ' '), value]));
  }

  priorityChip(t) {
    const next = { '': 'haute', haute: 'basse', basse: '' }[t.priorite || ''];
    const label = { haute: '↑ haute', basse: '↓ basse' }[t.priorite] || '—';
    return h('button', {
      class: `chip priority ${t.priorite || ''}`, dataset: { key: 'priorite' },
      title: 'Priorité (ordre de passage quand la machine sature) : cliquer pour changer',
      'aria-label': 'Priorité : ' + (t.priorite || 'aucune'),
      onclick: () => this.change({ priorite: next }),
    }, label);
  }

  dateInput(t, cls = '') {
    return h('input', {
      type: 'date', class: cls, 'aria-label': 'Échéance', title: 'Échéance', value: t.echeance || '',
      onchange: (ev) => {
        // L'année se saisit chiffre par chiffre : attendre une date complète.
        if (!ev.target.value || ev.target.value >= '1900') this.change({ echeance: ev.target.value });
      },
    });
  }

  toggleDetails(open = this.more.hidden) {
    this.more.hidden = !open;
    this.moreButton.setAttribute('aria-expanded', String(open));
  }

  renderFields(t) {
    patch(this.fields, [t.routine, t.routine_active, t.automatisation, t.active, t.echeance, t.reporte, t.proprietes, t.redondantes,
      t.occurrence, t.niveau], () => {
      const field = (label, control) => h('label', { class: 'field' }, h('span', {}, label), control);
      const textField = (name, placeholder) => {
        const input = h('input', {
          type: 'text', value: t[name] || '', placeholder, class: 'mono', 'aria-label': name,
          onchange: () => this.change({ [name]: input.value.trim() }),
          onkeydown: (ev) => { if (ev.key === 'Enter') input.blur(); },
        });
        return input;
      };
      const automation = textField('automatisation', 'commande exécutée dans le niveau');
      const run = h('button', {
        class: 'btn small', disabled: !t.automatisation || t.active,
        onclick: () => attempt(this.el, async () => {
          await api('POST', '/automatisation', { id: this.id });
          this.onRun?.(false);
        }),
      }, 'Exécuter');
      automation.addEventListener('input', () => { run.disabled = !automation.value.trim(); });
      const hidden = t.redondantes?.length || 0;
      return [t.proprietes?.length > 0 && h('dl', { class: 'facts' },
        t.proprietes.map((p) => h('div', {}, h('dt', {}, p.cle), h('dd', {}, p.valeur)))),
      hidden > 0 && h('p', { class: 'hint' },
        `${hidden} propriété${hidden > 1 ? 's redondantes avec le dossier masquées' : ' redondante avec le dossier masquée'}`),
      this.levels && field('Rangée dans', h('select', {
        disabled: t.active, title: t.active ? 'Un agent y travaille : déplacez-la après' : '',
        onchange: (ev) => this.move(t, ev.target),
      }, this.levels(t.niveau))),
      h('div', { class: 'fields plan-fields' },
        h('div', { class: t.echeance ? 'field-block narrow' : 'field-block' }, field('Échéance', this.dateInput(t))),
        t.groupe !== 'clos' && h('div', { class: 'field-block' }, field('Reporter au', h('input', {
          type: 'date', 'aria-label': 'Reporter au', title: 'La tâche sort des listes jusqu’à cette date', value: t.reporte || '',
          onchange: (ev) => { if (!ev.target.value || ev.target.value >= '1900') this.change({ reporte: ev.target.value }); },
        }))),
        h('div', { class: 'field-block' },
          field('Routine', textField('routine', 'quotidien 08:00')),
          t.routine && !t.routine_active && h('p', { class: 'hint' },
            'Routine inactive : précisez l’heure, par exemple quotidien 08:00, hebdo lun 09:00, mensuel 1 08:30.')),
        field('Automatisation', h('span', { class: 'with-button' }, automation, run))),
      t.routine_active && h('div', { class: 'occurrence' },
        h('button', { class: 'btn small', onclick: () => this.runOccurrence() }, 'Lancer une occurrence maintenant'),
        h('label', { class: 'toggle' },
          h('input', {
            type: 'checkbox', checked: t.occurrence === 'tache',
            onchange: (ev) => this.change({ occurrence: ev.target.checked ? 'tache' : '' }),
          }), 'Une sous-tâche par occurrence'))];
    });
  }

  buildHierarchy() {
    const line = (label, ...content) => h('div', { class: 'h-line' }, h('h3', {}, label), h('div', {}, content));
    this.above = h('div', { class: 'h-chain' });
    this.mother = h('div');
    this.daughters = h('div');
    this.below = h('div');
    const key = 'sub:' + this.id;
    const input = h('input', {
      type: 'text', maxlength: 200, autocomplete: 'off', placeholder: 'Sous-tâche', 'aria-label': 'Nouvelle sous-tâche',
      value: store.drafts.get(key) || '', oninput: () => store.drafts.set(key, input.value),
    });
    let busy = false;
    const form = h('form', {
      class: 'quick subtask',
      onsubmit: async (ev) => {
        ev.preventDefault();
        const titre = input.value.trim();
        if (!titre || busy) return;
        busy = true;
        await attempt(this.el, async () => {
          await api('POST', '/tache', { niveau: this.task.niveau, titre, parent: this.id });
          store.drafts.delete(key);
          input.value = '';
          await this.refresh();
        });
        busy = false;
      },
    }, h('span', { 'aria-hidden': 'true' }, '+'), input, h('kbd', {}, 'Entrée'));
    this.motherLine = line('Tâche mère', this.mother);
    return h('section', { class: 'zone hierarchy', 'aria-label': 'Hiérarchie' },
      h('div', { class: 'zone-head' }, h('h2', {}, 'Hiérarchie')),
      line('Supervisée par', this.above),
      this.motherLine,
      line('Sous-tâches', this.daughters, form),
      this.below);
  }

  renderHierarchy(t) {
    patch(this.above, [t.superieures, t.niveau], () => {
      if (!t.superieures?.length) return h('p', { class: 'hint' }, 'Personne : cette tâche est au sommet.');
      return t.superieures.map((level) => h('div', { class: 'h-level' },
        h('a', { class: 'org-name', href: route('niveau', level.chemin) }, level.nom),
        h('a', { class: 'talk-link', href: route('parler', level.chemin) },
          level.taches?.length ? 'Parler' : 'Parler au responsable'),
        level.taches?.length > 0 && h('ul', {}, level.taches.map((x) => h('li', {},
          statusDot(x.statut, x.groupe), h('a', { href: route('tache', x.id), title: x.titre }, shortTitle(x)))))));
    });
    this.motherLine.hidden = !t.mere;
    patch(this.mother, t.mere, () => t.mere && taskRow(t.mere));
    patch(this.daughters, t.filles, () => (t.filles || []).map((x) => taskRow(x)));
    this.renderBelow(t);
  }

  renderBelow(t) {
    patch(this.below, [t.subordonnees, t.supervisees, this.belowOpen, [...store.folds]], () => {
      if (!t.subordonnees?.length) return null;
      const n = t.supervisees;
      return h('details', {
        class: 'supervises', open: this.belowOpen,
        ontoggle: (ev) => { this.belowOpen = ev.target.open; },
      },
      h('summary', {}, n > 0 ? `Supervise ${n} tâche${n > 1 ? 's' : ''}` : 'Supervise'),
      orgTree(t.subordonnees, { prefix: 'tache:' + this.id, rerender: () => this.renderBelow(this.task), limit: 2 }));
    });
  }

  async runOccurrence() {
    await attempt(this.el, async () => {
      const res = await api('POST', '/occurrence', { id: this.id });
      if (res.mode === 'sautee') toast('Une occurrence est déjà en cours ou déjà faite pour cette période');
      else if (res.cible) this.onConversation?.(res.cible);
    });
  }

  renderAlerts(t) {
    renderFiles(this.alerts, this.ended, t.fichiers || [], { id: this.id }, this.el, () => this.refresh());
  }

  setEnded(files) {
    this.ended = files;
    if (this.task) this.renderAlerts(this.task);
  }
}

// Volet de discussion : la conversation de la cible courante, conservée tant que la cible ne change pas.
export class ChatPane {
  constructor(el, { onFiles }) {
    this.el = el;
    this.onFiles = onFiles;
    this.head = h('header', { class: 'bar chat-head' });
    this.body = h('div', { class: 'scroll' });
    this.foot = h('div', { class: 'foot' });
    el.replaceChildren(this.head, this.body, this.foot);
    this.cible = null;
  }

  show(cible) {
    if (cible === this.cible) return;
    this.conversation?.destroy();
    this.el.querySelector(':scope > .banner')?.remove();
    this.cible = cible;
    this.pilot = false;
    this.name = '';
    this.mere = null;
    this.waiting = [];
    this.alerts = h('div', { class: 'alerts' });
    this.conversation = new Conversation(cible, {
      scroller: this.body, host: this.el,
      onFiles: () => this.showFiles(),
      onEnd: () => this.refreshFiles(),
      onState: (data) => { this.pilot = Boolean(data.pilote); this.renderHead(); },
    });
    this.conversation.stick = true;
    this.body.replaceChildren(h('div', { class: 'zone last' }, this.conversation.el), this.alerts);
    this.foot.replaceChildren(this.conversation.composer);
    this.renderHead();
    this.loadName();
    this.refreshFiles();
  }

  get level() { return this.cible?.startsWith('d:') ? this.cible.slice(2) : null; }

  renderHead() {
    const level = this.level;
    const short = level ? level.split('/').pop() : store.etat?.cerveau?.nom || 'Cerveau';
    let title = this.name;
    if (!title) title = level === null ? 'Exécutant' : level ? short : `Direction générale — ${short}`;
    this.head.replaceChildren(...[h('h1', { title }, title), routineLink(this.mere, true),
      this.pilot && h('span', { class: 'chip accent pilot', title: 'Pilote : ne réalise rien lui-même, délègue à ses subordonnés', tabindex: 0 }, 'Pilote'),
    ].filter(Boolean));
  }

  async loadName() {
    const cible = this.cible;
    try {
      let name;
      let mere = null;
      if (this.level === null) {
        const task = await api('GET', '/tache' + q({ id: cible.slice(2) }));
        name = `Exécutant — ${task.titre}`;
        mere = task.mere;
      } else {
        const level = await api('GET', '/niveau' + q({ chemin: this.level }));
        name = `${roleLabel(level.role)} — ${this.level ? level.nom : store.etat?.cerveau?.nom || level.nom}`;
      }
      if (this.cible !== cible) return;
      this.name = name;
      this.mere = mere;
      this.renderHead();
    } catch { /* la conversation signale déjà l'erreur */ }
  }

  // Niveau : les fichiers à trier s'affichent ici. Tâche : ils sont sur sa fiche.
  showFiles() {
    if (this.level === null) { this.onFiles?.(this.cible, this.conversation.ended); return; }
    renderFiles(this.alerts, this.conversation.ended, this.waiting,
      { cible: this.cible }, this.el, () => this.refreshFiles());
    if (this.conversation.stick) this.conversation.bottom();
  }

  async refreshFiles() {
    const cible = this.cible;
    if (this.level === null) return;
    try {
      const today = await api('GET', '/aujourdhui');
      if (this.cible !== cible) return;
      this.waiting = (today.a_trier || []).filter((f) => f.cible === cible)
        .map((f) => ({ ...f, etat: 'cree', tri: 'attente' }));
      this.showFiles();
    } catch (e) { banner(this.el, e.message, () => this.refreshFiles()); }
  }

  refresh() {
    if (!this.conversation) return;
    const actives = store.etat?.actives;
    if (actives) this.conversation.setActive(actives.includes(this.cible));
    this.conversation.refreshState();
    this.refreshFiles();
  }

  // Le volet vient d'apparaître : ajuster la saisie et revenir au dernier message.
  shown() {
    if (!this.conversation) return;
    grow(this.conversation.area, 180);
    if (this.conversation.stick) this.conversation.bottom();
  }

  focus() { this.conversation?.area.focus(); }
  pause() { this.conversation?.pause(); }
  resume() { this.conversation?.resume(); }
}

export class LevelView extends View {
  constructor(el, chemin, { node }) {
    super(el);
    this.chemin = chemin;
    this.node = node;
    this.bar.replaceChildren(crumbs(chemin));
    this.body.replaceChildren(skeleton(8));
    this.refresh();
  }

  async refresh() {
    const level = await this.fetch('/niveau' + q({ chemin: this.chemin }));
    if (!level) return;
    let sheet = null;
    if (level.fiche) {
      try { sheet = await api('GET', '/note' + q({ chemin: level.fiche.chemin })); }
      catch (e) { sheet = { erreur: e.message }; }
    }
    if (this.dead) return;
    this.loaded = true;
    const node = this.node();
    const name = this.chemin ? level.nom : store.etat?.cerveau?.nom || level.nom;
    const counters = [['ouvertes_total', 'tâche ouverte', 'tâches ouvertes'], ['notes_total', 'note', 'notes'],
      ['documents_total', 'document', 'documents']]
      .map(([key, one, many]) => h('span', { class: 'chip' }, `${node?.[key] ?? level[key] ?? 0} ${(node?.[key] ?? level[key]) > 1 ? many : one}`));
    const subs = node?.enfants || [];
    patch(this.body, [level.role, name, counters.map((c) => c.textContent), subs.map((c) => [c.chemin, c.ouvertes_total]), sheet], () => {
      let content = h('p', { class: 'empty' }, level.en_ligne
        ? 'Ce dossier n’existe encore qu’en ligne. Parlez à son responsable, ou créez-y une tâche ou une note : il rejoindra vos projets.'
        : 'Aucune fiche de contexte pour ce niveau.');
      if (sheet?.erreur) content = h('p', { class: 'empty' }, sheet.erreur);
      else if (sheet) content = h('div', { class: 'md', html: md(sheet.contenu.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '')) });
      return [
        h('div', { class: 'task-head' }, h('h1', {}, name),
          h('p', { class: 'role' }, rankGlyph(level.role), roleLabel(level.role)),
          h('p', { class: 'chips' }, counters)),
        subs.length > 0 && h('section', { class: 'zone' },
          h('div', { class: 'zone-head' }, h('h2', {}, 'Sous-niveaux')),
          subs.map((c) => h('a', { class: 'row', href: route('niveau', c.chemin) },
            icon('level'), h('span', { class: 'row-main' }, h('span', { class: 'row-title' }, c.nom)),
            h('span', { class: 'row-meta' }, c.ouvertes_total > 0 && `${c.ouvertes_total} ouverte${c.ouvertes_total > 1 ? 's' : ''}`)))),
        h('section', { class: 'zone last' },
          h('div', { class: 'zone-head' }, h('h2', {}, 'Fiche de contexte'),
            sheet && !sheet.erreur && h('a', { class: 'btn small', href: route('note', level.fiche.chemin) }, 'Ouvrir la note')),
          content),
      ];
    });
  }
}

function docId(name, chemin, level, pill = true) {
  const path = crumbs(level);
  if (!pill) path.append(h('span', {}, '/'), h('span', { class: 'file' }, name));
  return h('div', { class: 'doc-id' },
    h('h1', { title: name }, pill ? [name, extPill(name)] : name.replace(/\.md$/i, '')),
    h('div', { class: 'doc-path', title: chemin }, path));
}
/** Met une note ou un document à la corbeille après confirmation. */
function trash(chemin, source, name, done) {
  const send = async (body) => {
    try { return await api('POST', '/suppression', body); } catch (e) {
      if (e.status !== 428 || body.confirmer) throw e;
      return confirm(`Supprimer quand même ? ${e.message}`) ? send({ ...body, confirmer: true }) : null;
    }
  };
  return h('button', {
    class: 'btn small danger', 'data-supprimer': '',
    onclick: async () => {
      if (!confirm(`Supprimer « ${name} » ?\n\nLe fichier ira à la corbeille : celle de l’ordinateur, et celle de Google Drive s’il est en ligne.`)) return;
      try {
        if (!await send({ chemin, source })) return;
        toast('Fichier mis à la corbeille');
        done();
      } catch (e) { toast(e.message, true); }
    },
  }, 'Supprimer');
}
const download = (chemin, source, name) =>
  h('a', { class: 'btn small', href: '/api/fichier' + q({ chemin, source }), download: name }, 'Télécharger');

// Sources d'interface à compiler : leur code, faute de rendu.
const SOURCES = ['jsx', 'tsx', 'mjs', 'cjs', 'vue', 'svelte', 'astro', 'scss', 'sass', 'less', 'php', 'webmanifest'];
const PAGES = new Set(['html', 'htm', 'xhtml']);
const TEXT = new Set(['md', 'txt', 'log', 'csv', 'tsv', 'json', 'toml', 'yaml', 'yml', 'xml', 'py', 'js', 'ts', 'sh', 'css',
  'ini', 'cfg', 'conf', 'sql', 'beancount', 'tg', 'url', ...SOURCES]);
const IMAGES = new Set(['jpg', 'jpeg', 'png', 'gif', 'webp', 'svg', 'heic']);
const AUDIO = new Set(['mp3', 'wav', 'ogg', 'mid', 'm4a', 'flac']);
const VIDEO = new Set(['mp4', 'webm']);
const OFFICE = new Set(['docx', 'doc', 'odt', 'rtf', 'pptx', 'ppt', 'odp', 'xlsx', 'xls', 'ods']);
const PARAGRAPHS = new Set(['docx', 'pptx']);                 // texte modifiable dans l'application
const NO_WRAP = new Set(['csv', 'tsv', 'json', 'toml', 'yaml', 'yml', 'xml', 'py', 'js', 'ts', 'sh', 'css', 'sql', 'html', 'htm', 'xhtml', ...SOURCES]);
const PROTECTED = 'Ce fichier est une donnée protégée. Enregistrer quand même ?';

// Écriture avec confirmation des données protégées (428).
async function putDocument(path, body) {
  try {
    return await api('PUT', path, body);
  } catch (e) {
    if (e.status !== 428) throw e;
    if (!confirm(PROTECTED)) return null;
    return api('PUT', path, { ...body, confirmer: true });
  }
}

export class DocView extends View {
  constructor(el, source, chemin, { level, onDeleted }) {
    super(el);
    this.source = source;
    this.chemin = chemin;
    this.level = level;
    this.name = chemin.split('/').pop();
    const params = q({ chemin, source });
    this.url = '/api/fichier' + params;
    this.open = h('button', { class: 'btn small', onclick: () => this.openDocument() }, 'Ouvrir');
    this.actions = h('div', { class: 'doc-actions' });
    this.params = params;
    this.ext = extension(this.name).toLowerCase();
    this.editing = null; // { valeur(), modifié(), enregistrer() }
    this.stage = h('div', { class: 'stage' });
    this.bar.classList.add('doc-bar');
    this.bar.replaceChildren(docId(this.name, chemin, level), bookmark(chemin, source, this.name), this.actions, this.open, download(chemin, source, this.name),
      source !== 'poste' && trash(chemin, source, this.name, () => { this.editing = null; onDeleted?.(); }));
    this.body.classList.add('doc-body');
    this.body.replaceChildren(this.stage);
    this.info = store.documents.get(`#/doc/${encodeURIComponent(source)}/${chemin.split('/').map(encodeURIComponent).join('/')}`);
    if (!this.info) this.findInfo();
    this.render(this.ext, params);
    this.idleActions();
  }

  get unreadable() { return 'Ce fichier ne peut pas être affiché ici : utilisez « Ouvrir ».'; }
  get unsupported() { return 'Pas d’aperçu pour ce type de fichier : utilisez « Ouvrir » ou « Télécharger ».'; }

  // Ce que l'on peut modifier dépend du type de fichier.
  idleActions() {
    const ext = this.ext;
    const desk = (label, title) => h('button', { class: 'btn small', title, onclick: () => this.openEditor() }, label);
    let actions = [];
    if (PAGES.has(ext)) {
      actions = [h('button', { class: 'btn small primary', onclick: () => this.editText() }, 'Modifier le code'), this.scriptButton()];
    } else if (TEXT.has(ext)) {
      actions = [this.truncated
        ? h('span', { class: 'hint' }, 'Trop long pour être modifié ici')
        : h('button', { class: 'btn small primary', onclick: () => this.editText() }, 'Modifier')];
    } else if (PARAGRAPHS.has(ext)) {
      actions = [h('button', { class: 'btn small primary', onclick: () => this.editParagraphs() }, 'Modifier le texte'),
        desk('Ouvrir dans LibreOffice')];
    } else if (ext === 'pdf') {
      actions = [desk('Modifier dans LibreOffice Draw', 'Un PDF ne se modifie pas de façon fiable dans un navigateur')];
    } else if (OFFICE.has(ext)) actions = [desk('Ouvrir dans LibreOffice')];
    this.actions.replaceChildren(...actions);
  }

  // L'adresse suit l'arborescence : la page trouve ses images et ses styles. À distance, la page seule.
  pageUrl() {
    if (store.etat?.distant?.a_distance) return this.url;
    return `/api/page-web/${this.scripts ? 'active' : 'fixe'}/${encodeURIComponent(this.source)}/${enc(this.chemin)}`;
  }

  // Scripts inactifs par défaut ; l'activation vaut pour cette page, tant qu'elle est affichée.
  scriptButton() {
    const button = h('button', {
      class: 'btn small', hidden: true, 'aria-pressed': String(Boolean(this.scripts)),
      title: this.scripts ? 'Recharger la page sans ses scripts'
        : 'Cadre isolé : la page n’accède ni à GoldenBrain ni à vos notes, mais peut contacter Internet',
      onclick: () => { this.scripts = !this.scripts; this.render(this.ext, this.params); this.idleActions(); },
    }, this.scripts ? 'Désactiver les scripts' : 'Activer les scripts');
    if (!store.etat?.distant?.a_distance) {
      this.hasScripts ??= fetch(this.url).then((r) => r.text()).then((t) => /<script\b|\son[a-z]+\s*=/i.test(t), () => false);
      this.hasScripts.then((yes) => { button.hidden = !yes; });
    }
    return button;
  }

  async openEditor() {
    try {
      await api('POST', '/ouvrir', { chemin: this.chemin, source: this.source, editeur: true });
      toast('Ouvert dans l’éditeur du poste');
    } catch (e) { toast(e.message, true); }
  }

  dirty() { return Boolean(this.editing?.changed()); }
  discard() { this.editing = null; }
  save() { if (this.editing) this.commit(); }

  // Barre et cadre communs aux deux éditeurs.
  startEditing(editing, content, extra = []) {
    this.editing = editing;
    this.state = h('span', { class: 'unsaved', role: 'status' });
    this.saveButton = h('button', { class: 'btn small primary', title: 'Ctrl+S', onclick: () => this.commit() }, 'Enregistrer');
    this.actions.replaceChildren(this.state, this.saveButton, h('button', {
      class: 'btn small ghost',
      onclick: () => {
        if (!this.dirty() || confirm('Abandonner vos modifications ?')) this.closeEditor();
      },
    }, 'Annuler'), ...extra);
    this.open.hidden = true;
    this.conflict = h('div');
    this.stage.replaceChildren(this.conflict, content);
    this.changed();
  }

  changed() {
    if (!this.editing) return;
    this.state.textContent = this.editing.summary();
    this.saveButton.disabled = !this.editing.changed();
  }

  closeEditor() {
    this.editing = null;
    this.hasScripts = undefined; // le code a pu changer
    this.open.hidden = false;
    if (this.blob) URL.revokeObjectURL(this.blob);
    this.render(this.ext, this.params);
    this.idleActions();
  }

  async commit() {
    const editing = this.editing;
    if (!editing || !editing.changed() || this.saving) return;
    this.saving = true;
    try {
      if (await editing.save()) {
        toast('Enregistré');
        this.closeEditor();
      }
    } catch (e) {
      if (e.status === 409) this.showConflict();
      else banner(this.el, e.message, () => this.commit());
    } finally {
      this.saving = false;
    }
  }

  showConflict() {
    const box = (title, ...content) => this.conflict.replaceChildren(h('div', { class: 'conflict', role: 'alert' },
      h('strong', {}, title), content));
    box('Le fichier a été modifié entre-temps.',
      h('p', {}, 'Votre saisie est conservée. Chargez la version actuelle pour la comparer avant d’enregistrer.'),
      h('button', {
        class: 'btn small',
        onclick: async () => {
          try {
            const current = await this.editing.reload();
            box('Version actuelle chargée.',
              h('p', {}, 'Reportez ce qui vous manque : « Enregistrer » remplacera cette version par votre saisie.'),
              h('pre', {}, current));
            this.changed();
          } catch (e) { banner(this.el, e.message); }
        },
      }, 'Charger la version actuelle'));
  }

  async editText() {
    let file;
    try { file = await api('GET', '/texte' + this.params); }
    catch (e) { banner(this.el, e.message, () => this.editText()); return; }
    if (this.dead) return;
    if (file.tronque) { toast('Fichier trop long : modifiez-le dans un éditeur.', true); return; }
    // La zone de saisie ne connaît que « \n » : les fins de ligne d'origine sont rétablies.
    const crlf = file.texte.includes('\r\n');
    let { mtime } = file;
    let base = file.texte.replace(/\r\n/g, '\n');
    const area = h('textarea', {
      class: 'source editor', 'aria-label': 'Contenu de ' + this.name, spellcheck: 'false',
      wrap: NO_WRAP.has(this.ext) ? 'off' : 'soft', value: base,
      oninput: () => this.changed(),
      onkeydown: (ev) => {
        if (ev.key !== 'Tab' || ev.shiftKey || ev.ctrlKey || ev.altKey) return;
        ev.preventDefault();
        area.setRangeText('\t', area.selectionStart, area.selectionEnd, 'end');
        this.changed();
      },
    });
    this.startEditing({
      changed: () => area.value !== base,
      summary: () => (area.value !== base ? 'Modifications non enregistrées' : ''),
      save: async () => {
        const texte = crlf ? area.value.replace(/\n/g, '\r\n') : area.value;
        return putDocument('/texte', { chemin: this.chemin, source: this.source, texte, mtime });
      },
      reload: async () => {
        const now = await api('GET', '/texte' + this.params);
        mtime = now.mtime;
        base = now.texte.replace(/\r\n/g, '\n');
        return base;
      },
    }, area);
    area.focus();
    area.setSelectionRange(0, 0);
  }

  async editParagraphs() {
    this.wait('Lecture du texte…');
    let doc;
    try { doc = await api('GET', '/bureautique' + this.params); }
    catch (e) { this.fail(e.message, () => this.editParagraphs()); return; }
    if (this.dead) return;
    let { mtime } = doc;
    const fields = []; // { id, base, area }
    const modified = () => fields.filter((f) => f.area.value !== f.base);
    const mark = (field) => field.area.classList.toggle('modified', field.area.value !== field.base);
    const parts = doc.parties.map((part) => h('section', { class: 'part' },
      h('h2', {}, part.nom),
      part.paragraphes.map((par) => {
        const field = { id: par.id, base: par.texte };
        const area = h('textarea', {
          rows: 1, 'aria-label': `${part.nom}, paragraphe`, value: par.texte, spellcheck: 'true',
          oninput: () => {
            // Une zone, un paragraphe : pas de saut de ligne.
            if (/[\r\n]/.test(area.value)) area.value = area.value.replace(/[\r\n]+/g, ' ');
            mark(field);
            grow(area, 4000);
            this.changed();
          },
          onkeydown: (ev) => { if (ev.key === 'Enter') ev.preventDefault(); },
        });
        field.area = area;
        fields.push(field);
        return area;
      })));
    this.startEditing({
      changed: () => modified().length > 0,
      summary: () => {
        const n = modified().length;
        return n ? `${n} paragraphe${n > 1 ? 's modifiés' : ' modifié'}` : '';
      },
      save: async () => putDocument('/bureautique', {
        chemin: this.chemin, source: this.source, mtime,
        modifications: Object.fromEntries(modified().map((f) => [f.id, f.area.value])),
      }),
      reload: async () => {
        const now = await api('GET', '/bureautique' + this.params);
        mtime = now.mtime;
        const current = new Map(now.parties.flatMap((p) => p.paragraphes.map((x) => [x.id, x.texte])));
        for (const f of fields) {
          const untouched = f.area.value === f.base;
          f.base = current.get(f.id) ?? f.base;
          if (untouched) f.area.value = f.base;
          mark(f);
        }
        return now.parties.map((p) => `${p.nom}\n${p.paragraphes.map((x) => x.texte).join('\n')}`).join('\n\n');
      },
    }, h('div', { class: 'paragraphs' },
      h('p', { class: 'hint' }, 'Seul le texte change ; un paragraphe modifié prend la mise en forme de son début.'),
      parts),
    [h('button', { class: 'btn small ghost', onclick: () => this.openEditor() }, 'Ouvrir dans LibreOffice')]);
    requestAnimationFrame(() => fields.forEach((f) => grow(f.area, 4000)));
  }

  // Lien direct : retrouver l'adresse en ligne du document dans la liste de son dossier.
  async findInfo() {
    const level = this.level;
    const rest = level ? this.chemin.slice(level.length + 1) : this.chemin;
    try {
      const data = await api('GET', '/documents' + q({ chemin: level, sous: parentOf(rest) }));
      this.info = data.documents?.find((d) => d.chemin === this.chemin && d.source === this.source);
    } catch { /* « Ouvrir » passera par le poste */ }
  }

  async openDocument() {
    const url = this.info?.url;
    if (/^https?:\/\//i.test(url || '')) { window.open(url, '_blank', 'noopener,noreferrer'); return; }
    try {
      await api('POST', '/ouvrir', { chemin: this.chemin, source: this.source });
      toast('Ouvert dans l’application par défaut');
    } catch (e) { toast(e.message, true); }
  }

  wait(message) {
    this.stage.replaceChildren(h('div', { class: 'stage-note', role: 'status' }, skeleton(4), h('p', {}, message)));
  }

  fail(message, retry) {
    this.stage.replaceChildren(h('div', { class: 'stage-note', role: 'alert' },
      h('p', {}, message), retry && h('button', { class: 'btn small', onclick: retry }, 'Réessayer')));
  }

  render(ext, params) {
    const media = (tag, props) => {
      const el = h(tag, props);
      el.addEventListener('error', () => this.fail(this.unreadable));
      this.stage.replaceChildren(el);
    };
    if (IMAGES.has(ext)) media('img', { src: this.url, alt: this.name });
    else if (AUDIO.has(ext)) media('audio', { src: this.url, controls: true });
    else if (VIDEO.has(ext)) media('video', { src: this.url, controls: true });
    else if (PAGES.has(ext)) {
      this.stage.replaceChildren(h('iframe', { sandbox: this.scripts ? 'allow-scripts' : '', src: this.pageUrl(), title: this.name }));
    } else if (ext === 'pdf') this.pdf(this.url, 'Chargement…');
    else if (OFFICE.has(ext)) this.pdf('/api/apercu' + params, 'Conversion en cours, quelques secondes la première fois…');
    else if (TEXT.has(ext)) this.text(ext, params);
    else {
      this.stage.replaceChildren(h('div', { class: 'stage-note' },
        h('p', {}, this.name, ' ', extPill(this.name)),
        h('p', {}, this.unsupported)));
    }
  }

  async text(ext, params) {
    this.wait('Lecture…');
    try {
      const { texte, tronque, lien } = await api('GET', '/texte' + params);
      if (this.dead || this.editing) return;
      if (tronque !== this.truncated) { this.truncated = tronque; this.idleActions(); }
      this.stage.replaceChildren(...[
        tronque && h('p', { class: 'truncated', role: 'note' }, 'Fichier tronqué : seul le début est affiché.'),
        lien ? h('p', { class: 'stage-note' }, h('a', { href: lien, target: '_blank', rel: 'noopener noreferrer' }, lien))
          : ext === 'md' ? h('div', { class: 'md sheet', html: md(texte) }) : h('pre', { class: 'sheet' }, texte),
      ].filter(Boolean));
    } catch (e) {
      if (!this.dead) this.fail(e.message, () => this.text(ext, params));
    }
  }

  // Le PDF passe par une adresse locale : l'en-tête « sandbox » du fichier bloquerait le lecteur,
  // et l'échec d'une conversion reste lisible.
  async pdf(address, message) {
    this.wait(message);
    try {
      const res = await fetch(address);
      if (res.status === 423) { if (!this.dead && !this.editing) this.unlock(); return; }
      if (!res.ok) {
        const data = await res.json().catch(() => null);
        throw new Error(data?.erreur || `Aperçu impossible (erreur ${res.status}).`);
      }
      const blob = new Blob([await res.arrayBuffer()], { type: 'application/pdf' });
      if (this.dead || this.editing) return;
      this.blob = URL.createObjectURL(blob);
      this.stage.replaceChildren(h('iframe', { src: this.blob, title: this.name }));
    } catch (e) {
      if (!this.dead && !this.editing) this.fail(e.message, () => this.pdf(address, message));
    }
  }

  // Document protégé : le mot de passe part au serveur local, qui rend le texte sans rien écrire.
  async unlock(motDePasse = '') {
    const q = new URLSearchParams(this.params.slice(1));
    try {
      const doc = await api('POST', '/deverrouiller', { chemin: q.get('chemin'), source: q.get('source') || 'cerveau', mot_de_passe: motDePasse });
      if (this.dead) return;
      this.stage.replaceChildren(h('div', { class: 'sheet' }, h('p', { class: 'truncated', role: 'note' }, 'Document protégé : texte en lecture seule.'),
        doc.parties.map((part) => h('section', {}, h('h2', {}, part.nom), part.paragraphes.map((p) => h('p', {}, p.texte))))));
    } catch (e) {
      if (this.dead) return;
      const field = h('input', { type: 'password', 'aria-label': 'Mot de passe du document', autocomplete: 'off' });
      this.stage.replaceChildren(h('form', { class: 'stage-note', onsubmit: (ev) => { ev.preventDefault(); if (field.value) this.unlock(field.value); } },
        h('p', { role: 'alert' }, e.message), field, h('button', { class: 'btn small', type: 'submit' }, 'Ouvrir')));
      field.focus();
    }
  }

  refresh() {} // ne pas recharger : la position de lecture serait perdue

  destroy() {
    super.destroy();
    if (this.blob) URL.revokeObjectURL(this.blob);
  }
}
