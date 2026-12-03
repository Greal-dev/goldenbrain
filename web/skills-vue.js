// Rôle : rendu partagé des skills par famille (sections repliables avec compte, « Autres (ce poste seulement) », recherche instantanée) —
//        un seul code pour l'écran « Consignes et skills » (consignes.js) et l'onglet « Skills » du volet gauche (skills-onglet.js).
// Frontières : ne lit aucune route ; l'élément de chaque skill est fourni par l'appelant (`rendre`), `pref` préfixe les data-id.
// INV-CONSIGNES-2 : familles découvertes dans les données (aucune liste en dur) ; un skill lié depuis plusieurs assistants n'y figure qu'une fois.
import { h } from './dom.js';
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

const cible = (s) => `${s.nom} ${s.role} ${s.declencheur}`.toLowerCase();

export function skillsParFamille(d, rendre, pref = 'cs') {
  const groupes = familles(d.skills).map((g) => {
    const els = g.skills.map((s) => ({ el: rendre(s), texte: cible(s) }));
    const nb = h('span', { 'data-id': `${pref}-famille-nb` });
    const det = h('details', { class: 'cs-famille', 'data-id': `${pref}-famille`, 'data-famille': g.famille },
      h('summary', null, h('b', null, g.famille || t('consignes.autres')), ' ', nb),
      g.famille ? null : h('p', { class: 'avertissement', 'data-id': `${pref}-non-synchro` }, t('consignes.non_synchronise')),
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
  const champ = h('input', { type: 'search', class: 'cs-recherche', 'data-id': `${pref}-recherche`, placeholder: t('consignes.rechercher'),
    'aria-label': t('consignes.rechercher'), oninput: () => filtrer(champ.value) });
  filtrer('');
  return h('div', { 'data-id': `${pref}-skills` }, d.skills.length ? [champ, groupes.map((g) => g.det)] : h('p', { class: 'note' }, t('consignes.aucun_skill')));
}
