// Rôle : gestes de l'arbre libre chargés au premier usage (INV-REACTIVITE-1) — déplacer et monter (plan d'alignement pour un projet,
// INV-ARBRE-2), ligne d'information avec annulation, menu d'un dépôt tâche sur tâche, « Déplacer vers… » au clavier, menu « ＋ » / clic droit.
// Frontières : appelé par glisser.js, qui garde les gestionnaires de glisser-déposer synchrones et l'admissibilité (`admis`, `indexer`) ;
// une tâche par POST /arbre/deplacer ou /arbre/monter (la réponse {noeuds} remplace S.arbre). INV-WEB-1 : aucun HTML injecté, tout passe par h().
import { t, tn } from './langues.js';
import { h, remplacer, nomLisible } from './dom.js';
import { S, emit, erreur, ouvrirVue, cleNoeud as cle, chemin } from './store.js';
import { ouvert } from './interface.js';
import { api, post } from './api.js';
import { rafraichirEcarts } from './alignement.js';
import { info } from './info.js';
import { charger, onDemand } from './paresseux.js';
import { admis, indexer } from './glisser.js';
import { ajouterEnfant } from './arbre.js';
const formulaire = onDemand('dialogue', 'formulaire');
const chargerPuis = (nom, f) => charger(nom).then(f).catch((e) => erreur(e.message));
// conversion.js chargé au premier geste seulement : budget de requêtes du premier affichage
const convertir = (n, g) => import('./conversion.js').then((m) => m.convertir(n, g));

const enc = encodeURIComponent;
const norm = (s) => (s || '').normalize('NFD').replace(/\p{M}/g, '').toLowerCase();
const TYPE = { casquette: t('glisser.type_casquette'), operation: t('glisser.type_operation'), conteneur: t('glisser.type_projet'), tache: t('glisser.type_tache') };
const filDe = (en, idx) => {
  const fil = [];
  for (let p = en.parent; p; p = idx.get(cle(p))?.parent) fil.unshift(p.titre);
  return fil;
};

// --- gestes ---
const retrouver = (n, idParent) => {
  const direct = chemin(S.arbre, (x) => x.id === n.id && x.type === n.type)?.at(-1);
  if (direct) return direct;
  // Une opération change d'identifiant avec son chemin : on la retrouve sous son nouveau parent.
  const p = idParent ? chemin(S.arbre, (x) => x.id === idParent)?.at(-1) : null;
  return p?.enfants?.find((x) => x.type === n.type && x.titre === n.titre) ?? null;
};

// INV-ARBRE-2 : un projet ou une opération se déplace avec son dossier — plan à blanc affiché, puis application
// (point de restauration git, tout ou rien). Une tâche garde le geste direct.
async function geste(o) {
  if (o.n.type !== 'tache') {
    chargerPuis('alignement-plan', (m) => m.voirPlan(null, { corps: o.corps, titre: o.annulation ? t('glisser.remettre', { titre: o.n.titre }) : t('glisser.deplacer_titre', { titre: o.n.titre }),
      fini: () => { rafraichirEcarts(); apres(o); } }));
    return;
  }
  try { S.arbre = (await post(`/arbre/${o.route}?toutes=${S.toutes ? 1 : 0}`, o.corps)).noeuds; } catch (e) { erreur(e.message); return; } // 409 : l'arbre reste intact
  apres(o);
}

function apres({ corps, n, origine, nouveauParent, phrase, depuis, annulation }) {
  const nv = retrouver(n, nouveauParent?.id ?? corps.sous);
  if (nv) {
    if (S.portee === cle(n)) S.portee = cle(nv);
    S.marque = cle(nv);
    clearTimeout(geste.t); geste.t = setTimeout(() => { S.marque = null; document.querySelectorAll('.ligne.marque, .cl.marque').forEach((x) => x.classList.remove('marque')); }, 4000);
  }
  emit('arbre');
  if (nv) emit('deplace', { cle: cle(nv), depuis });
  if (annulation || !origine || !nv) { if (annulation) info(t('glisser.revenu', { titre: n.titre })); return; }
  info(phrase, [{ libelle: t('glisser.annuler'), action: () => deplacer(nv, origine, indexer(), depuis, true) }]);
}

export function deplacer(n, cible, idx, depuis, annulation = false) {
  return geste({ route: 'deplacer', corps: { noeud: n.id, sous: cible.id }, n, origine: idx.get(cle(n))?.parent, nouveauParent: cible,
    phrase: t('glisser.maintenant_sous', { titre: n.titre, cible: cible.titre }), depuis, annulation });
}
export function monter(n, idx, depuis) {
  const origine = idx.get(cle(n))?.parent;
  return geste({ route: 'monter', corps: { noeud: n.id }, n, origine, nouveauParent: origine ? idx.get(cle(origine))?.parent : null,
    phrase: t('glisser.remonte', { titre: n.titre }), depuis });
}

// Dépôt d'une tâche sur une tâche : existant, le geste n'agit pas seul (déplacer ≠ lier).
async function faireEnfant(idTache, cible) {
  try { await post(`/taches/${enc(idTache)}/deplacer`, { parent: cible.id }); emit('recharger'); } catch (e) { erreur(e.message); }
}
export function menuDepot(x, y, source, cible) {
  const retour = document.activeElement;
  const fermer = () => { menu.remove(); document.removeEventListener('pointerdown', dehors, true); retour?.focus?.(); };
  const dehors = (e) => { if (!menu.contains(e.target)) fermer(); };
  const agir = (f) => async () => { fermer(); await f(); };
  const lierVers = (type) => async () => { if (await charger('liens').then((m) => m.lier(source.id, type, cible.id))) emit('recharger'); };
  const item = (txt, f) => h('button', { class: 'menu-item', role: 'menuitem', type: 'button', onclick: agir(f) }, txt);
  const menu = h('div', { class: 'menu-depot', role: 'menu', 'aria-label': t('glisser.deposer', { source: source.titre, cible: cible.titre }),
    onkeydown: (e) => {
      const l = [...menu.querySelectorAll('.menu-item')], i = l.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fermer(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); l[(i + 1) % l.length].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); l[(i - 1 + l.length) % l.length].focus(); }
      else if (e.key === 'Tab') { e.preventDefault(); l[(i + (e.shiftKey ? -1 : 1) + l.length) % l.length].focus(); }
    } },
  h('div', { class: 'menu-tete' }, h('b', null, source.titre), t('glisser.menu_sur'), h('b', null, cible.titre)),
  item(t('glisser.enfant'), () => faireEnfant(source.id, cible)),
  ...(ouvert('liens') ? [item(t('glisser.lier_alimente'), lierVers('alimente')), item(t('glisser.lier_prerequis'), lierVers('prerequis')), item(t('glisser.lier_voir_aussi'), lierVers('voir_aussi'))] : []),
  item(t('glisser.annuler'), async () => {}));
  document.body.append(menu);
  menu.style.left = `${Math.max(4, Math.min(x, innerWidth - menu.offsetWidth - 4))}px`;
  menu.style.top = `${Math.max(4, Math.min(y, innerHeight - menu.offsetHeight - 4))}px`;
  menu.querySelector('.menu-item').focus();
  document.addEventListener('pointerdown', dehors, true);
}

// --- « Déplacer vers… » (clavier) : recherche dans l'arbre en mémoire, cibles admises seulement ---
export function dialogueVers(n, idx, depuis) {
  const cands = [...idx.values()].filter((e) => admis(n, e.n, idx)).map((e) => {
    const fil = filDe(e, idx);
    return { n: e.n, fil: fil.join(' › '), q: norm(`${e.n.titre} ${fil.join(' ')} ${TYPE[e.n.type]}`) };
  });
  let vue = [], actif = 0;
  const champ = h('input', { type: 'text', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'vers-liste', 'aria-autocomplete': 'list',
    autocomplete: 'off', placeholder: t('glisser.chercher'), 'aria-label': t('glisser.cible_label') });
  const liste = h('ul', { id: 'vers-liste', class: 'resultats', role: 'listbox', 'aria-label': t('glisser.cibles_label') });
  const statut = h('p', { class: 'note', 'aria-live': 'polite' });
  const dlg = h('dialog', { class: 'dlg', 'aria-label': t('glisser.deplacer_label', { titre: n.titre }) });
  const marquer = () => {
    [...liste.children].forEach((li, i) => { li.setAttribute('aria-selected', String(i === actif)); li.classList.toggle('actif', i === actif); });
    if (vue.length) { champ.setAttribute('aria-activedescendant', `vers-${actif}`); liste.children[actif]?.scrollIntoView({ block: 'nearest' }); }
  };
  const choisir = (c) => { dlg.close(); deplacer(n, c.n, idx, depuis); };
  const filtrer = () => {
    const mots = norm(champ.value).split(/\s+/).filter(Boolean);
    const tous = cands.filter((c) => mots.every((m) => c.q.includes(m)));
    vue = tous.slice(0, 40); actif = 0;
    statut.textContent = tous.length ? tn(tous.length > 40 ? 'glisser.cibles_limite' : 'glisser.cibles', tous.length) : t('glisser.aucune_cible');
    remplacer(liste, vue.map((c, i) => h('li', { id: `vers-${i}`, role: 'option', 'aria-selected': 'false', onmousedown: (e) => { e.preventDefault(); choisir(c); } },
      h('span', { class: 'res-titre' }, c.n.titre), h('span', { class: 'badge-type' }, TYPE[c.n.type]), h('span', { class: 'fil-mini' }, c.fil))));
    marquer();
  };
  champ.addEventListener('input', filtrer);
  champ.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' && vue.length) { e.preventDefault(); actif = (actif + 1) % vue.length; marquer(); }
    else if (e.key === 'ArrowUp' && vue.length) { e.preventDefault(); actif = (actif - 1 + vue.length) % vue.length; marquer(); }
    else if (e.key === 'Enter') { e.preventDefault(); if (vue[actif]) choisir(vue[actif]); }
  });
  dlg.append(h('form', { method: 'dialog', class: 'dlg-form' }, h('h3', null, t('glisser.deplacer_vers_titre', { titre: n.titre })),
    h('div', { class: 'champ' }, champ, liste, statut),
    h('div', { class: 'dlg-actions' }, h('button', { type: 'button', class: 'btn', onclick: () => dlg.close() }, t('glisser.annuler')))));
  dlg.addEventListener('close', () => dlg.remove());
  document.body.append(dlg);
  filtrer();
  dlg.showModal();
  champ.focus();
}

// Ouvre « Déplacer vers… » pour un élément : nœud de l'arbre, ou nœud minimal d'une tâche absente de l'arbre filtré.
export const deplacerVers = (n, depuis = null) => dialogueVers(n, indexer(), depuis);

// INV-ARBRE-3 : « ＋ » d'une ligne — crée en enfant de CETTE ligne par le chemin unique `ajouterEnfant` ; un seul geste
// possible = direct, sinon petit menu sous le bouton (Échap le ferme, le focus revient au bouton).
// INV-CONVERSION-1 : le même menu porte « Transformer en projet / en tâche » (gestes `en_*`), aussi au clic droit.
export function menuAjout(bouton, n, gestes) {
  const fermer = () => { menu.remove(); document.removeEventListener('pointerdown', dehors, true); bouton.focus?.(); if (document.activeElement !== bouton) bouton.closest('[data-cle]')?.focus(); }; // bouton masqué hors survol : la ligne reprend le focus
  const dehors = (e) => { if (!menu.contains(e.target)) fermer(); };
  const conv = (g) => g.startsWith('en_');
  const item = (g) => h('button', { class: 'menu-item', role: 'menuitem', type: 'button', 'data-ajout': g,
    onclick: () => { fermer(); if (g === 'urgente') import('./urgences.js').then((m) => m.marquerUrgente(n.id)); else if (conv(g)) convertir(n, g); else ajouterEnfant(n, g); } }, t(g === 'urgente' ? 'urgence.marquer' : conv(g) ? `conversion.${g}` : `glisser.ajout_${g}`));
  const menu = h('div', { class: 'menu-depot', role: 'menu', 'aria-label': t('glisser.ajouter', { titre: n.titre }),
    onkeydown: (e) => {
      const l = [...menu.querySelectorAll('.menu-item')], i = l.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fermer(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); l[(i + 1) % l.length].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); l[(i - 1 + l.length) % l.length].focus(); }
      else if (e.key === 'Tab') { e.preventDefault(); l[(i + (e.shiftKey ? -1 : 1) + l.length) % l.length].focus(); }
    } }, gestes.map(item));
  document.body.append(menu);
  const r = bouton.getBoundingClientRect();
  menu.style.left = `${Math.max(4, Math.min(r.left, innerWidth - menu.offsetWidth - 4))}px`;
  menu.style.top = `${Math.max(4, Math.min(r.bottom, innerHeight - menu.offsetHeight - 4))}px`;
  menu.querySelector('.menu-item').focus();
  document.addEventListener('pointerdown', dehors, true);
}

// --- création d'un projet (« ＋ Nouveau projet », INV-ARBRE-3) ---
// Où naît un projet de casquette : là où vivent déjà ses voisins. Rend le corps `{dans, prefixe?}` de POST /conteneurs.
// ponytail: dossier le plus fréquent ; sans aucun projet nulle part, le dossier propre de la casquette s'il est un conteneur.
async function lieuCasquette(n) {
  const code = n.id.replace(/^casquette:/, '');
  const conts = await api('/conteneurs');
  const ids = new Set(conts.map((c) => c.id));
  const siens = conts.filter((c) => c.casquette === code);
  const plus = (m) => [...m].sort((x, y) => y[1] - x[1])[0]?.[0];
  const sous = new Map(), racine = new Map();
  for (const c of siens) {
    const s = c.id.split('/');
    const d = s.slice(0, 2).join('/');
    if (s.length > 2 && !ids.has(d)) sous.set(d, (sous.get(d) || 0) + 1); // « Casquettes/<dossier non-conteneur>/<projet> »
    else if (s.length === 2 && !c.id.startsWith('Casquettes/') && s[1].startsWith(`${code}-`) && !ids.has(s[0])) racine.set(s[0], (racine.get(s[0]) || 0) + 1); // « Projets/C5-<projet> »
  }
  if (plus(sous)) return { dans: plus(sous) };
  if (plus(racine)) return { dans: plus(racine), prefixe: code };
  const propre = siens.find((c) => c.id.split('/').length === 2 && c.id.startsWith('Casquettes/'))?.id;
  if (!propre) throw new Error(t('arbre.casquette_sans_dossier'));
  return { dans: propre };
}

export async function nouveauProjet(n) {
  const v = await formulaire({ titre: t('arbre.projet_titre', { lieu: nomLisible(n.titre) }), valider: t('bandeau.creer'),
    champs: [{ nom: 'nom', label: t('bandeau.groupe_nom'), requis: true }] });
  const nom = v?.nom.trim();
  if (!nom) return;
  try {
    const { id } = await post('/conteneurs', { nom, ...(n.type === 'casquette' ? await lieuCasquette(n) : { dans: n.id }) });
    await montrer(`conteneur:${id}`);
  } catch (e) {
    if (e.statut !== 409 || !e.corps?.existant) erreur(e.message);
    else if (await formulaire({ titre: nom, texte: e.message, valider: t('arbre.ouvrir_existant') })) await montrer(`conteneur:${e.corps.existant}`);
  }
}

// INV-ARBRE-4 : le projet neuf (ou l'existant d'un refus) se déplie, se sélectionne et se fait défiler dans l'arbre relu.
async function montrer(k) {
  S.arbre = (await api(`/arbre?toutes=${S.toutes ? 1 : 0}`)).noeuds;
  ouvrirVue('cascade', k);
}
