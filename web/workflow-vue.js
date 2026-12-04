// Rôle : écran « Workflow » (#workflow[=<racine>]) — les relais, contrôles et prérequis entre tâches en couches de gauche à droite.
// Frontières : API GET /workflow?racine= seule ; ouvre une tâche par store.js ; n'écrit rien. Chargé à la demande par app.js
// (INV-REACTIVITE-1) : aucun import statique depuis le graphe initial.
// Invariants : INV-WORKFLOW-7 (disposition en couches sans bibliothèque, cycles tolérés, actualisation sur les événements du serveur).
import { h, remplacer, pastille } from './dom.js';
import { S, on, ouvrir, ouvrirVue } from './store.js';
import { api } from './api.js';
import { t } from './langues.js';

const NS = 'http://www.w3.org/2000/svg';
const L = 190, H = 58, GX = 80, GY = 22, PAD = 24; // boîte d'un nœud et écarts, en px de la scène
const TYPES = ['relais', 'controle', 'prerequis'];
const sv = (tag, attrs = {}, ...enfants) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  e.append(...enfants);
  return e;
};
let G = null; // vue courante

// Couches par plus long chemin ; une arête qui fermerait un cycle est ignorée pour le rang (le tracé la dessine quand même).
// Ordre dans chaque couche : balayages au barycentre des voisins de la couche voisine, pour réduire les croisements.
export function disposer(noeuds, aretes) {
  const ids = new Set(noeuds.map((n) => n.id)), amont = new Map(noeuds.map((n) => [n.id, []])), voisins = new Map(noeuds.map((n) => [n.id, []]));
  for (const a of aretes) {
    if (a.de === a.vers || !ids.has(a.de) || !ids.has(a.vers)) continue;
    amont.get(a.vers).push(a.de); voisins.get(a.vers).push(a.de); voisins.get(a.de).push(a.vers);
  }
  const rang = new Map(), encours = new Set();
  const visiter = (i) => {
    encours.add(i);
    let r = 0;
    for (const p of amont.get(i)) {
      if (encours.has(p)) continue;
      if (!rang.has(p)) visiter(p);
      r = Math.max(r, rang.get(p) + 1);
    }
    encours.delete(i); rang.set(i, r);
  };
  for (const n of noeuds) if (!rang.has(n.id)) visiter(n.id);
  const couches = [];
  for (const n of noeuds) (couches[rang.get(n.id)] ??= []).push(n.id);
  const place = new Map();
  const numeroter = () => couches.forEach((c) => c.forEach((id, i) => place.set(id, i)));
  numeroter();
  const balayer = (c, vers) => {
    const clef = new Map(c.map((id) => {
      const v = voisins.get(id).filter((x) => rang.get(x) === vers);
      return [id, v.length ? v.reduce((s, x) => s + place.get(x), 0) / v.length : place.get(id)];
    }));
    c.sort((a, b) => clef.get(a) - clef.get(b));
    numeroter();
  };
  for (let tour = 0; tour < 4; tour++) {
    for (let i = 1; i < couches.length; i++) balayer(couches[i], i - 1);
    for (let i = couches.length - 2; i >= 0; i--) balayer(couches[i], i + 1);
  }
  const haut = Math.max(1, ...couches.map((c) => c.length)) * (H + GY) - GY, pos = new Map();
  couches.forEach((c, i) => c.forEach((id, j) => pos.set(id, { x: PAD + i * (L + GX), y: PAD + (haut - (c.length * (H + GY) - GY)) / 2 + j * (H + GY) })));
  return { pos, largeur: 2 * PAD + couches.length * (L + GX) - GX, hauteur: 2 * PAD + haut };
}

const IND = { en_cours: ['tourne', 'arbre.seance_titre', null], en_file: ['file', 'arbre.file_titre', null],
  interrompu: ['interrompu', 'arbre.interrompu_titre', '!'], en_pause: ['echec', 'arbre.pause_titre', '⏸'] };
function indicateur(n) { // mêmes pastilles et libellés que l'arbre
  const i = IND[n.etat_execution];
  return i ? h('span', { class: i[0], title: t(i[1]) }, i[2]) : pastille(n.statut);
}

function boite(n, p) {
  const b = h('button', { class: 'wf-noeud', type: 'button', 'data-id': 'workflow-noeud', 'data-tache': n.id, title: n.titre,
    style: `left:${p.x}px;top:${p.y}px;width:${L}px;height:${H}px`, onclick: () => { if (!G?.bouge) ouvrir(n.id); } },
  h('span', { class: 'wf-ligne' }, indicateur(n), n.executant === 'humain' ? h('span', { class: 'wf-humain', title: t('workflow_vue.humain') }, '👤') : null,
    h('span', { class: 'wf-titre' }, n.titre)),
  h('span', { class: 'wf-phrase' }, n.main?.phrase || ''));
  return b;
}

function arete(a, pos) {
  const A = pos.get(a.de), B = pos.get(a.vers);
  if (!A || !B) return null;
  const x1 = A.x + L, y1 = A.y + H / 2, x2 = B.x, y2 = B.y + H / 2, dx = Math.max(50, Math.abs(x2 - x1) / 2);
  const d = `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
  const g = sv('g', { class: `wf-arete ${a.type} ${a.etat}`, 'data-id': 'workflow-arete', 'data-type': a.type, 'data-etat': a.etat, 'data-de': a.de, 'data-vers': a.vers },
    sv('path', { d, 'marker-end': `url(#wf-pointe-${a.type}-${a.etat})` }));
  if (a.type === 'controle') g.append(sv('text', { x: (x1 + x2) / 2, y: (y1 + y2) / 2 - 4, 'text-anchor': 'middle', class: 'wf-coche' }, '✓'));
  return g;
}

function pointes() {
  const defs = sv('defs');
  for (const type of TYPES) for (const etat of ['attente', 'declenche', 'valide', 'refuse']) {
    defs.append(sv('marker', { id: `wf-pointe-${type}-${etat}`, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto' },
      sv('path', { d: 'M0,0 L10,5 L0,10 z', class: `wf-arete ${type} ${etat} wf-pointe` })));
  }
  return defs;
}

function appliquer(etat) {
  const { vue, scene } = etat;
  scene.style.transform = `translate(${vue.x}px,${vue.y}px) scale(${vue.k})`;
}
function cadrer(etat) {
  const r = etat.vp.getBoundingClientRect(), { largeur, hauteur } = etat.plan;
  if (!r.width || !r.height) return;
  const k = Math.max(0.1, Math.min(1, r.width / largeur, r.height / hauteur));
  etat.vue = { k, x: (r.width - largeur * k) / 2, y: (r.height - hauteur * k) / 2 };
  appliquer(etat);
}

function gestes(etat) {
  const vp = etat.vp;
  vp.addEventListener('wheel', (e) => {
    e.preventDefault();
    const r = vp.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top, v = etat.vue;
    const k = Math.min(3, Math.max(0.1, v.k * (e.deltaY < 0 ? 1.15 : 1 / 1.15)));
    v.x = px - (px - v.x) * (k / v.k); v.y = py - (py - v.y) * (k / v.k); v.k = k;
    etat.manuel = true; appliquer(etat);
  }, { passive: false });
  vp.addEventListener('pointerdown', (e) => {
    if (e.button) return;
    const dep = { x: e.clientX, y: e.clientY, vx: etat.vue.x, vy: etat.vue.y };
    etat.bouge = false;
    const bouger = (m) => {
      const dx = m.clientX - dep.x, dy = m.clientY - dep.y;
      if (!etat.bouge && Math.abs(dx) + Math.abs(dy) < 4) return;
      etat.bouge = true; etat.manuel = true;
      etat.vue.x = dep.vx + dx; etat.vue.y = dep.vy + dy; appliquer(etat);
    };
    const fin = () => { window.removeEventListener('pointermove', bouger); window.removeEventListener('pointerup', fin); window.removeEventListener('pointercancel', fin); };
    window.addEventListener('pointermove', bouger); window.addEventListener('pointerup', fin); window.addEventListener('pointercancel', fin);
  });
  new ResizeObserver(() => { if (!etat.manuel) cadrer(etat); }).observe(vp);
}

const legende = () => h('div', { class: 'wf-legende', 'aria-hidden': 'true' },
  h('span', null, h('i', { class: 'wf-lg relais' }), t('workflow_vue.legende_relais')),
  h('span', null, h('i', { class: 'wf-lg controle' }), '✓ ', t('workflow_vue.legende_controle')),
  h('span', null, h('i', { class: 'wf-lg prerequis' }), t('workflow_vue.legende_prerequis')),
  h('span', null, h('i', { class: 'wf-pt attente' }), t('workflow_vue.etat_attente')),
  h('span', null, h('i', { class: 'wf-pt valide' }), t('workflow_vue.etat_valide')),
  h('span', null, h('i', { class: 'wf-pt refuse' }), t('workflow_vue.etat_refuse')));

function peupler(etat, d) {
  const plan = etat.plan = disposer(d.noeuds, d.aretes);
  const svg = sv('svg', { class: 'wf-aretes', width: plan.largeur, height: plan.hauteur, 'aria-hidden': 'true' }, pointes(), ...d.aretes.map((a) => arete(a, plan.pos)).filter(Boolean));
  etat.scene.style.width = `${plan.largeur}px`; etat.scene.style.height = `${plan.hauteur}px`;
  remplacer(etat.scene, svg, d.noeuds.map((n) => boite(n, plan.pos.get(n.id))));
}

function afficher(etat, d) {
  if (etat.vp && d.noeuds.length && etat.vp.isConnected) { peupler(etat, d); if (!etat.manuel) cadrer(etat); return; } // actualisation : la vue (zoom, position) reste
  etat.vp = null;
  const barre = h('div', { class: 'wf-barre' },
    etat.racine ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'workflow-tout', onclick: () => ouvrirVue('workflow') }, t('workflow_vue.tout')) : null,
    h('button', { class: 'btn petit', type: 'button', 'data-id': 'workflow-recentrer', onclick: () => { etat.manuel = false; cadrer(etat); } }, t('workflow_vue.recentrer')));
  const tete = h('div', { class: 'd-tete' }, h('h2', { class: 'd-titre' }, t('workflow_vue.titre')), d.noeuds.length ? [barre, legende()] : null);
  if (!d.noeuds.length) { remplacer(etat.el, h('div', { class: 'vue-workflow' }, tete, h('p', { class: 'vide', 'data-id': 'workflow-vide' }, t('workflow_vue.vide')))); return; }
  etat.scene = h('div', { class: 'wf-scene' });
  etat.vp = h('div', { class: 'wf-vp', role: 'group', 'aria-label': t('workflow_vue.aria') }, etat.scene);
  remplacer(etat.el, h('div', { class: 'vue-workflow' }, tete, etat.vp));
  peupler(etat, d); gestes(etat); cadrer(etat);
}

async function lire(etat) {
  return api(etat.racine ? `/workflow?racine=${encodeURIComponent(etat.racine)}` : '/workflow');
}

export async function dessinerWorkflow(el, racine) {
  const etat = G = { el, racine: racine || null, vue: { x: 0, y: 0, k: 1 }, manuel: false, bouge: false, signe: '', vp: null };
  remplacer(el, h('p', { class: 'vide' }, t('workflow_vue.chargement')));
  try {
    const d = await lire(etat);
    if (G !== etat) return;
    etat.signe = JSON.stringify(d);
    afficher(etat, d);
  } catch (e) { if (G === etat) remplacer(el, h('p', { class: 'vide' }, e.message)); }
}

// Actualisation en direct : l'arbre ou un tour qui change peut avoir déplacé un relais, un contrôle ou une pastille ; on relit,
// et l'on ne redessine que si la réponse diffère.
let minuteur = 0;
async function actualiser() {
  const etat = G;
  if (!etat || S.selection || S.vue !== 'workflow' || !etat.el.isConnected) return;
  try {
    const d = await lire(etat), signe = JSON.stringify(d);
    if (G !== etat || signe === etat.signe) return;
    etat.signe = signe; afficher(etat, d);
  } catch { /* erreur passagère : l'écran reste tel quel */ }
}
const bientot = () => { clearTimeout(minuteur); minuteur = setTimeout(actualiser, 300); };
on('arbre', bientot);
on('tour_fin', bientot);
