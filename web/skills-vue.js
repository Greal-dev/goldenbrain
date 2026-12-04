// Rôle : arborescence des skills (famille → skill → fichiers, sous-dossiers dépliables) au motif ARIA `tree` : filtre, surlignage, clavier,
//        « Tout déplier / Tout replier », état de dépliage mémorisé — un seul code pour l'écran « Consignes et skills » (consignes.js, contenu à
//        droite) et l'onglet « Skills » du volet gauche (skills-onglet.js).
// Frontières : ne lit aucune route ni aucun fichier ; l'ouverture d'un fichier est rendue à l'appelant (`ouvrir`), qui reçoit aussi le fil d'Ariane.
// INV-CONSIGNES-2 : familles découvertes dans les données (aucune liste en dur) ; un skill lié depuis plusieurs assistants n'y figure qu'une fois.
import { h, remplacer } from './dom.js';
import { t } from './langues.js';

export function familles(skills) {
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

const CLE = 'orch.skills.ouverts';
const lireOuverts = () => { try { return new Set(JSON.parse(localStorage.getItem(CLE) || '[]')); } catch { return new Set(); } };
const garder = (s) => { try { localStorage.setItem(CLE, JSON.stringify([...s])); } catch { /* stockage refusé : l'état vaut pour cet affichage */ } };

function surligne(texte, mots) {
  const bas = texte.toLowerCase(), marque = new Array(texte.length).fill(false);
  for (const m of mots) for (let i = bas.indexOf(m); i >= 0; i = bas.indexOf(m, i + m.length)) marque.fill(true, i, i + m.length);
  const out = [];
  for (let i = 0; i < texte.length;) {
    let j = i;
    while (j < texte.length && marque[j] === marque[i]) j++;
    out.push(marque[i] ? h('mark', null, texte.slice(i, j)) : texte.slice(i, j));
    i = j;
  }
  return out;
}

function dossiers(fichiers) {
  const racine = { dirs: new Map(), fichiers: [] };
  for (const f of fichiers) {
    const parts = f.rel.split('/'), nom = parts.pop();
    let n = racine;
    for (const p of parts) { if (!n.dirs.has(p)) n.dirs.set(p, { dirs: new Map(), fichiers: [] }); n = n.dirs.get(p); }
    n.fichiers.push({ ...f, nom });
  }
  return racine;
}
const rangs = (a) => (a.nom === 'SKILL.md' ? -1 : 0);

/** `ouvrir({ skill, fichier, segments })` : un fichier est choisi ; `segments` = fil d'Ariane [{ libelle, noeud }] (à rendre cliquable par
 *  `atteindre(noeud)`). Renvoie `{ el, aller(nom, rel), atteindre(noeud) }`. */
export function arbreSkills(d, { pref = 'sk', ouvrir }) {
  const ouverts = lireOuverts(), forces = new Set(), noeuds = new Map(), cartes = [];
  let mots = [], courant = null;
  const estOuvert = (id) => ouverts.has(id) || forces.has(id);
  const racine = h('ul', { role: 'tree', class: 'sk-ul', 'data-id': `${pref}-arbre-ul`, 'aria-label': t('consignes.skills') });

  function noeud(id, type, contenu, enfants, attrs = {}) {
    const rang = h('div', { class: 'sk-rang' }, h('span', { class: 'sk-chev', 'aria-hidden': 'true' }), contenu);
    const groupe = enfants ? h('ul', { role: 'group', class: 'sk-groupe' }, enfants.map((e) => e.li)) : null;
    const li = h('li', { role: 'treeitem', class: `sk-n sk-${type}`, tabindex: '-1', 'aria-selected': 'false', 'aria-expanded': enfants ? 'false' : null,
      'data-noeud': id, ...attrs }, rang, groupe);
    const n = { id, type, li, groupe, parent: null };
    for (const e of enfants || []) e.parent = n;
    noeuds.set(id, n);
    return n;
  }

  function ariane(s, rel, fam) {
    const segs = [{ libelle: fam.famille || t('consignes.autres'), noeud: `f:${fam.famille}` }, { libelle: s.nom, noeud: `s:${s.nom}` }];
    const parts = rel.split('/');
    parts.forEach((p, i) => segs.push({ libelle: p, noeud: i < parts.length - 1 ? `d:${s.nom}/${parts.slice(0, i + 1).join('/')}` : `x:${s.nom}/${rel}` }));
    return segs;
  }

  function fichiersDe(s, fam, niveau, prefixe) {
    const sorties = [...niveau.dirs].sort((a, b) => a[0].localeCompare(b[0])).map(([nom, sous]) => {
      const rel = prefixe + nom;
      return noeud(`d:${s.nom}/${rel}`, 'dossier', h('span', { class: 'sk-nom' }, `${nom}/`), fichiersDe(s, fam, sous, `${rel}/`));
    });
    const feuilles = [...niveau.fichiers].sort((a, b) => rangs(a) - rangs(b) || a.nom.localeCompare(b.nom)).map((f) => {
      const garde = f.secret ? t('consignes.secret') : f.sortant ? t('consignes.sortant') : '';
      const n = noeud(`x:${s.nom}/${f.rel}`, 'fichier', [h('span', { class: 'sk-nom' }, f.nom), garde ? h('span', { class: 'note' }, ` ${garde}`) : null],
        null, { 'data-id': `${pref}-fichier`, 'data-rel': f.rel, 'aria-disabled': garde ? 'true' : null, title: f.chemin });
      n.ouvrir = garde ? null : () => ouvrir({ skill: s, fichier: f, segments: ariane(s, f.rel, fam) });
      return n;
    });
    return [...feuilles.filter((n) => n.id.endsWith('/SKILL.md')), ...sorties, ...feuilles.filter((n) => !n.id.endsWith('/SKILL.md'))];
  }

  for (const fam of familles(d.skills)) {
    const nb = h('span', { class: 'note', 'data-id': `${pref}-famille-nb` });
    const skills = fam.skills.map((s) => {
      const nom = h('b', { class: 'sk-nom' }), role = h('span', { class: 'note sk-role' });
      const kids = fichiersDe(s, fam, dossiers(s.fichiers), '');
      const n = noeud(`s:${s.nom}`, 'skill', h('span', { class: 'sk-txt' }, nom, role), kids,
        { 'data-id': `${pref}-skill`, 'data-nom': s.nom, title: s.description || s.role });
      n.ouvrir = () => kids.find((k) => k.id.endsWith('/SKILL.md'))?.ouvrir?.();
      cartes.push({ n, s, nom, role, texte: `${s.nom} ${s.role} ${s.declencheur} ${s.description}`.toLowerCase() });
      return n;
    });
    const avert = fam.famille ? null : h('li', { role: 'none', class: 'avertissement sk-avert', 'data-id': `${pref}-non-synchro` }, t('consignes.non_synchronise'));
    const f = noeud(`f:${fam.famille}`, 'famille', h('span', null, h('b', { class: 'sk-nom' }, fam.famille || t('consignes.autres')), ' ', nb), skills,
      { 'data-id': `${pref}-famille`, 'data-famille': fam.famille });
    if (avert) f.groupe.prepend(avert);
    f.nb = nb; f.total = skills.length; f.skills = skills;
    racine.append(f.li);
  }

  const appliquer = () => {
    for (const n of noeuds.values()) if (n.groupe) { const o = estOuvert(n.id); n.li.setAttribute('aria-expanded', String(o)); n.groupe.hidden = !o; }
  };
  const visibles = () => [...racine.querySelectorAll('[role=treeitem]')].filter((li) => !li.closest('[hidden]'));
  function focaliser(n) {
    for (const li of racine.querySelectorAll('[tabindex="0"]')) li.tabIndex = -1;
    n.li.tabIndex = 0;
    n.li.focus();
    n.li.scrollIntoView?.({ block: 'nearest' });
  }
  function revele(n) {
    for (let p = n.parent; p; p = p.parent) ouverts.add(p.id);
    garder(ouverts);
    appliquer();
  }
  function basculer(n) {
    if (estOuvert(n.id)) { ouverts.delete(n.id); forces.delete(n.id); } else ouverts.add(n.id);
    garder(ouverts);
    appliquer();
  }
  function selectionner(n) {
    if (courant) courant.li.setAttribute('aria-selected', 'false');
    courant = n;
    n.li.setAttribute('aria-selected', 'true');
  }
  function activer(n) {
    if (n.groupe && !n.ouvrir) { basculer(n); return; }
    if (n.type === 'skill' && !estOuvert(n.id)) { ouverts.add(n.id); garder(ouverts); appliquer(); }
    if (n.ouvrir) { selectionner(n); n.ouvrir(); }
  }
  const aller = (nom, rel = 'SKILL.md') => {
    const n = noeuds.get(`x:${nom}/${rel}`) || noeuds.get(`s:${nom}`);
    if (!n) return false;
    revele(n);
    selectionner(n);
    n.ouvrir?.();
    return true;
  };
  const atteindre = (id) => {
    const n = noeuds.get(id);
    if (!n) return;
    if (n.type === 'skill') { aller(n.id.slice(2)); focaliser(n); return; }
    revele(n);
    if (n.groupe) { ouverts.add(n.id); garder(ouverts); appliquer(); }
    if (n.ouvrir) { selectionner(n); n.ouvrir(); }
    focaliser(n);
  };

  racine.addEventListener('click', (e) => {
    const li = e.target.closest('[role=treeitem]');
    if (!li) return;
    const n = noeuds.get(li.dataset.noeud);
    if (e.target.classList.contains('sk-chev') && n.groupe) basculer(n); else activer(n);
    focaliser(n);
  });
  racine.addEventListener('keydown', (e) => {
    const li = e.target.closest?.('[role=treeitem]');
    if (!li || e.target !== li || e.altKey || e.ctrlKey || e.metaKey) return;
    const n = noeuds.get(li.dataset.noeud), vis = visibles(), i = vis.indexOf(li);
    const vers = (x) => { if (x) focaliser(noeuds.get(x.dataset.noeud)); };
    const touche = {
      ArrowDown: () => vers(vis[i + 1]), ArrowUp: () => vers(vis[i - 1]), Home: () => vers(vis[0]), End: () => vers(vis[vis.length - 1]),
      ArrowRight: () => { if (!n.groupe) return; if (!estOuvert(n.id)) basculer(n); else vers(vis[i + 1]); },
      ArrowLeft: () => { if (n.groupe && estOuvert(n.id)) basculer(n); else if (n.parent) focaliser(n.parent); },
      Enter: () => activer(n), ' ': () => activer(n),
    }[e.key];
    if (touche) { e.preventDefault(); touche(); }
  });

  function filtrer(q) {
    mots = q.toLowerCase().split(/\s+/).filter(Boolean);
    forces.clear();
    for (const c of cartes) {
      const ok = mots.every((m) => c.texte.includes(m));
      c.n.li.hidden = !ok;
      remplacer(c.nom, surligne(c.s.nom, mots));
      remplacer(c.role, surligne(c.s.role, mots));
    }
    let tout = 0;
    for (const f of [...noeuds.values()].filter((n) => n.type === 'famille')) {
      const n = f.skills.filter((s) => !s.li.hidden).length;
      tout += n;
      f.nb.textContent = mots.length ? `(${n}/${f.total})` : `(${f.total})`;
      f.li.hidden = n === 0;
      if (mots.length && n) forces.add(f.id);
    }
    vide.hidden = tout > 0;
    appliquer();
    const pris = visibles();
    for (const li of racine.querySelectorAll('[tabindex="0"]')) li.tabIndex = -1;
    (courant && pris.includes(courant.li) ? courant.li : pris[0])?.setAttribute('tabindex', '0');
  }
  const deplier = (ouvert) => {
    ouverts.clear();
    forces.clear();
    if (ouvert) for (const n of noeuds.values()) if (n.groupe) ouverts.add(n.id);
    garder(ouverts);
    appliquer();
  };

  const vide = h('p', { class: 'note', 'data-id': `${pref}-aucun`, hidden: true }, t('consignes.aucun_resultat'));
  const champ = h('input', { type: 'search', class: 'cs-recherche', 'data-id': `${pref}-recherche`, placeholder: t('consignes.rechercher'),
    'aria-label': t('consignes.rechercher'), oninput: () => filtrer(champ.value) });
  const bouton = (cle, fn) => h('button', { class: 'btn petit', type: 'button', 'data-id': `${pref}-${cle}`, onclick: fn }, t(`consignes.${cle}`));
  const el = h('div', { class: 'sk-arbre-bloc', 'data-id': `${pref}-skills`,
    onkeydown: (e) => { if (e.key === 'Escape' && champ.value) { e.preventDefault(); champ.value = ''; filtrer(''); } else if (e.key === 'ArrowDown' && e.target === champ) { e.preventDefault(); visibles()[0]?.focus(); } } },
  d.skills.length ? [champ, h('div', { class: 'sk-outils' }, bouton('tout_deplier', () => deplier(true)), bouton('tout_replier', () => deplier(false))), racine, vide]
    : h('p', { class: 'note' }, t('consignes.aucun_skill')));
  appliquer();
  filtrer('');
  return { el, aller, atteindre };
}
