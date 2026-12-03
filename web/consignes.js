// Rôle : écran « Consignes et skills » (#consignes) — consignes de chaque assistant IA du poste (globales et règles), puis celles
//        du dossier de travail de chaque projet, puis les skills perso par famille (recherche instantanée) et leurs fichiers ; lecture, modification manuelle après
//        confirmation (copie de secours côté serveur), « Optimiser par IA » (tâche créée et lancée, suivie comme les autres).
//        En tête, la synchronisation de cette configuration entre vos postes (synchro.js, INV-SYNCCFG-1) ; « Versions » par fichier.
// Frontières : GET /api/consignes, GET|PUT /api/consignes/fichier, POST /api/consignes/optimiser (poste seulement, INV-CONSIGNES-1) ;
//        l'accès à un projet passe par sa vue existante (en-tête : Note, Dossier de travail), jamais dupliquée ici.
// INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur, ouvrir, ouvrirVue } from './store.js';
import { t } from './langues.js';

const enc = encodeURIComponent;
let editeur = null;
let branche = false; // poste branché sur le dépôt de configuration : chaque fichier montre ses versions

async function optimiser(chemin) {
  if (!confirm(t('consignes.optimiser_confirmer', { cible: chemin }))) return;
  try {
    const r = await post('/consignes/optimiser', { chemin });
    erreur(t('consignes.optimise', { titre: r.titre }), 'info', { libelle: t('consignes.voir_tache'), fn: () => ouvrir(r.id) });
  } catch (e) { erreur(e.message); }
}

const btnOptimiser = (chemin) => h('button', { class: 'btn petit', type: 'button', 'data-id': 'cs-optimiser', title: t('consignes.optimiser_titre'),
  onclick: (e) => { e.preventDefault(); optimiser(chemin); } }, t('consignes.optimiser'));

async function ouvrirFichier(chemin) {
  let d;
  try { d = await api(`/consignes/fichier?chemin=${enc(chemin)}`); } catch (e) { erreur(e.message); return; }
  const zone = h('textarea', { class: 'cs-texte', 'data-id': 'cs-texte', rows: 18, spellcheck: 'false', readonly: d.lecture_seule, 'aria-label': d.rel });
  zone.value = d.texte;
  const enregistrer = async () => {
    if (!confirm(t('consignes.confirmer', { fichier: d.chemin }))) return;
    try {
      const r = await api('/consignes/fichier', { methode: 'PUT', corps: { chemin: d.chemin, texte: zone.value } });
      erreur(t('consignes.enregistre', { copie: r.sauvegarde }), 'info');
    } catch (e) { erreur(e.message); }
  };
  remplacer(editeur, h('h3', null, d.rel), h('div', { class: 'note' }, d.chemin),
    d.motif ? h('p', { class: 'avertissement', 'data-id': 'cs-motif' }, d.motif) : null, zone,
    h('div', { class: 'ac-actions' },
      d.lecture_seule ? null : h('button', { class: 'btn primaire', type: 'button', 'data-id': 'cs-enregistrer', onclick: enregistrer }, t('consignes.enregistrer')),
      h('button', { class: 'btn', type: 'button', 'data-id': 'cs-fermer', onclick: () => { editeur.hidden = true; } }, t('consignes.fermer'))));
  editeur.hidden = false;
  editeur.scrollIntoView({ block: 'nearest' });
}

function ligne(f, optimisable) {
  const garde = f.secret ? t('consignes.secret') : f.sortant ? t('consignes.sortant') : '';
  return h('li', { class: 'cs-fichier', 'data-id': 'cs-fichier', 'data-rel': f.rel },
    h('code', { title: f.chemin }, f.rel), ' ',
    garde ? h('span', { class: 'note' }, garde) : h('button', { class: 'btn petit', type: 'button', 'data-id': 'cs-ouvrir', onclick: () => ouvrirFichier(f.chemin) }, t('consignes.ouvrir')),
    !garde && optimisable ? [' ', btnOptimiser(f.chemin)] : null,
    !garde && branche ? [' ', h('button', { class: 'btn petit', type: 'button', 'data-id': 'cs-versions', onclick: () => import('./synchro.js').then((m) => m.montrerVersions(f.chemin, editeur)) }, t('synchro.versions'))] : null);
}

const liste = (fichiers, optimisable) => (fichiers.length ? h('ul', { class: 'cs-liste' }, fichiers.map((f) => ligne(f, optimisable)))
  : h('p', { class: 'note' }, t('consignes.aucun_fichier')));

function skill(s) {
  const noms = s.libelles.join(', ');
  return h('details', { class: 'cs-skill', 'data-id': 'cs-skill', 'data-nom': s.nom },
    h('summary', null, h('b', null, s.nom), ` — ${noms}`, ' ', btnOptimiser(s.dossier)),
    s.role ? h('p', { class: 'note', 'data-id': 'cs-role' }, s.role) : null,
    s.declencheur ? h('p', { class: 'note', 'data-id': 'cs-declencheur' }, `${t('consignes.declencheur')} : ${s.declencheur}`) : null,
    h('div', { class: 'note' }, s.dossier),
    liste(s.fichiers, false));
}

// INV-CONSIGNES-2 : familles découvertes dans les données (aucune liste en dur) ; un skill lié depuis plusieurs assistants n'y figure qu'une fois.
function familles(skills) {
  const par = new Map();
  for (const s of skills) {
    const g = par.get(s.famille) || new Map();
    par.set(s.famille, g);
    const deja = g.get(s.nom);
    if (deja) deja.libelles.push(s.libelle); else g.set(s.nom, { ...s, libelles: [s.libelle] });
  }
  return [...par].map(([famille, g]) => ({ famille, skills: [...g.values()].sort((a, b) => a.nom.localeCompare(b.nom)) }))
    .sort((a, b) => (a.famille === '') - (b.famille === '') || a.famille.localeCompare(b.famille));
}

const cible = (s) => `${s.nom} ${s.role} ${s.declencheur}`.toLowerCase();

function skillsParFamille(d) {
  const groupes = familles(d.skills).map((g) => {
    const els = g.skills.map((s) => ({ el: skill(s), texte: cible(s) }));
    const nb = h('span', { 'data-id': 'cs-famille-nb' });
    const det = h('details', { class: 'cs-famille', 'data-id': 'cs-famille', 'data-famille': g.famille },
      h('summary', null, h('b', null, g.famille || t('consignes.autres')), ' ', nb),
      g.famille ? null : h('p', { class: 'avertissement', 'data-id': 'cs-non-synchro' }, t('consignes.non_synchronise')),
      els.map((x) => x.el));
    return { det, nb, els, total: g.skills.length };
  });
  const filtrer = (q) => {
    const mots = q.toLowerCase().split(/\s+/).filter(Boolean);
    for (const g of groupes) {
      let n = 0;
      for (const { el, texte } of g.els) { const ok = mots.every((m) => texte.includes(m)); el.hidden = !ok; if (ok) n++; }
      g.nb.textContent = mots.length ? `(${n}/${g.total})` : `(${g.total})`;
      g.det.hidden = n === 0;
      if (mots.length && n) g.det.open = true;
    }
  };
  const champ = h('input', { type: 'search', class: 'cs-recherche', 'data-id': 'cs-recherche', placeholder: t('consignes.rechercher'),
    'aria-label': t('consignes.rechercher'), oninput: () => filtrer(champ.value) });
  filtrer('');
  return h('div', { 'data-id': 'cs-skills' }, d.skills.length ? [champ, groupes.map((g) => g.det)] : h('p', { class: 'note' }, t('consignes.aucun_skill')));
}

function projet(p) {
  return h('li', { class: 'cs-projet', 'data-id': 'cs-projet' },
    h('button', { class: 'b-lien', type: 'button', 'data-id': 'cs-voir-projet', title: t('consignes.voir_projet'),
      onclick: () => ouvrirVue('cascade', `conteneur:${p.conteneur}`) }, p.titre),
    h('div', { class: 'note' }, p.racine), liste(p.fichiers, true));
}

function dessiner(corps, d) {
  remplacer(corps,
    h('h3', null, t('consignes.globales')),
    d.assistants.length ? d.assistants.map((a) => h('section', { class: 'cs-assistant', 'data-id': `cs-assistant-${a.id}` },
      h('h4', null, a.libelle), h('div', { class: 'note' }, a.racine), liste(a.fichiers, true)))
      : h('p', { class: 'note' }, t('consignes.aucun_assistant')),
    h('h3', null, t('consignes.projets')), h('p', { class: 'note' }, t('consignes.projets_aide')),
    d.projets.length ? h('ul', { class: 'cs-liste' }, d.projets.map(projet)) : h('p', { class: 'note' }, t('consignes.aucun_projet')),
    h('h3', null, t('consignes.skills')),
    skillsParFamille(d));
}

export async function dessinerConsignes(zone) {
  editeur = h('section', { class: 'cs-editeur', 'data-id': 'cs-editeur', hidden: true });
  const corps = h('div', null, h('p', { class: 'note' }, t('consignes.lecture')));
  const synchro = h('div');
  remplacer(zone, h('div', { class: 'consignes', 'data-id': 'consignes' },
    h('h2', null, t('consignes.titre')), h('p', { class: 'note' }, t('consignes.aide')),
    h('details', { class: 'cs-synchro', 'data-id': 'cs-synchro', ontoggle: (e) => { if (e.target.open && !synchro.childNodes.length) import('./synchro.js').then((m) => m.dessinerSynchro(synchro)); } },
      h('summary', null, h('b', null, t('synchro.titre'))), synchro), editeur, corps));
  try { branche = !!(await api('/consignes/synchro')).branche; } catch { branche = false; }
  try { dessiner(corps, await api('/consignes')); } catch { remplacer(corps, h('p', { class: 'note' }, t('consignes.poste_seulement'))); }
}
