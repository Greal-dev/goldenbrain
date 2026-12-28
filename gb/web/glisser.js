// Glisser-déposer du volet d'exploration : une tâche, une note ou un document vers un projet ou un dossier.
import { store, api, route, enc, toast } from './core.js';

const KIND = { tache: 'Tâche rangée', note: 'Note rangée', document: 'Document rangé' };

const hashOf = (kind, r) => (kind === 'tache' ? route('tache', r.id) : kind === 'note' ? route('note', r.chemin)
  : `#/doc/${encodeURIComponent(r.source)}/${enc(r.chemin)}`);

export class Drag {
  // context : { onMoved(ancienne adresse, nouvelle), unsaved(adresse) }
  constructor(explorer, context) {
    this.explorer = explorer;
    this.context = context;
    this.item = null;
    const zone = explorer.body;
    zone.addEventListener('dragover', (ev) => {
      if (!this.item) return;
      const target = this.target(ev.target);
      this.hover(target);
      if (!target) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = 'move';
    });
    zone.addEventListener('dragleave', (ev) => { if (this.item && !zone.contains(ev.relatedTarget)) this.hover(null); });
    zone.addEventListener('drop', (ev) => {
      if (!this.item) return;
      ev.preventDefault();
      const [item, target] = [this.item, this.target(ev.target)];
      this.end();
      if (target) this.move(item, target);
    });
  }

  source(link, item) {
    link.addEventListener('dragstart', (ev) => {
      this.item = item;
      ev.dataTransfer.effectAllowed = 'move';
      ev.dataTransfer.setData('text/plain', item.label);
      const row = link.closest('.xrow');
      // Modifier la page pendant « dragstart » annulerait le geste.
      setTimeout(() => {
        if (this.item !== item) return;
        // Les projets que cette vue tait deviennent des destinations ; la ligne tenue ne bouge pas à l'écran.
        const { body } = this.explorer;
        const before = row.getBoundingClientRect().top;
        body.classList.add('dragging');
        row.classList.add('held');
        body.scrollTop += row.getBoundingClientRect().top - before;
      });
    });
    link.addEventListener('dragend', () => this.end());
  }

  // Projet ou dossier sous le pointeur ; survoler ce qu'il contient suffit. null : rien à y déposer.
  target(node) {
    const el = node.closest?.(this.item.kind === 'document' ? '.xnode[data-level], .xnode[data-folder]' : '.xnode[data-level], .xnode[data-accueille]');
    if (!el) return null;
    const { level, folder } = el.dataset;
    if (folder !== undefined) return { el, [this.item.kind === 'document' ? 'dossier' : 'niveau']: folder, nom: folder.split('/').pop() };
    if (level === this.item.from) return null;
    // La racine se vise sur sa ligne seulement, et ne porte pas de tâche quand un niveau de capture existe.
    if (!level && (this.item.kind === 'tache' && store.etat?.capture || node.closest('.xrow') !== el.firstElementChild)) return null;
    return { el, niveau: level, nom: level.split('/').pop() || 'la direction générale' };
  }

  hover(target) {
    const el = target?.el || null;
    if (el === this.over) return;
    this.over?.firstElementChild.classList.remove('drop');
    clearTimeout(this.timer);
    this.over = el;
    if (!el) return;
    el.firstElementChild.classList.add('drop');
    // S'attarder sur un projet replié le déplie.
    if (el.unfold) {
      this.timer = setTimeout(() => {
        if (this.over !== el || !this.item) return;
        const opened = el.unfold();
        el.replaceWith(opened);
        this.over = opened;
        opened.firstElementChild.classList.add('drop');
      }, 600);
    }
  }

  end() {
    if (!this.item) return;
    this.hover(null);
    this.item = null;
    this.explorer.body.classList.remove('dragging');
    this.explorer.body.querySelector('.held')?.classList.remove('held');
    this.explorer.stale = false;
    this.explorer.render();
  }

  async move(item, { nom, niveau, dossier }) {
    if (this.context.unsaved(item.href)) { toast('Enregistrez d’abord vos modifications.', true); return; }
    const what = item.kind === 'tache' ? { id: item.id } : { chemin: item.chemin, source: item.source };
    const where = dossier !== undefined ? { dossier } : { niveau };
    const r = await this.send({ ...what, ...where });
    if (!r) return;
    const after = hashOf(item.kind, r);
    this.context.onMoved(item.href, after);
    const liens = r.liens ? ` · ${r.liens} lien${r.liens > 1 ? 's' : ''} mis à jour` : '';
    toast(`${KIND[item.kind]} dans ${nom}${liens}`, false, {
      label: 'Annuler',
      run: async () => {
        const back = item.kind === 'tache' ? { id: r.id, niveau: r.origine }
          : { chemin: r.chemin, source: r.source, dossier: r.origine, vers: item.source };
        const undone = await this.send(back);
        if (!undone) return;
        this.context.onMoved(after, hashOf(item.kind, undone));
        toast('Remis à sa place');
      },
    });
  }

  async send(body) {
    toast('Déplacement…', false, null, 90000); // le Drive répond en une dizaine de secondes
    try {
      return await api('POST', '/deplacement', body);
    } catch (e) {
      if (e.status === 428 && !body.confirmer) {
        return confirm(`Déplacer quand même ? ${e.message}.`) ? this.send({ ...body, confirmer: true }) : (toast('Déplacement abandonné'), null);
      }
      toast(e.message, true);
      return null;
    }
  }
}
