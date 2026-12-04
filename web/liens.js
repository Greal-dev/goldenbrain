// Rôle : liens fonctionnels d'une tâche — carte « Liens » du volet droit, dialogue « Lier… » (recherche de la cible)
// et rubrique « Proches non liées » (INV-LIEN-3 : repliée, calculée à l'ouverture seulement, rien de lié sans « Lier »).
// Frontières : API seule (/liens, /liens/note, /recherche, /rapprochement/taches/{id}/proches) ; l'appelant redessine
// à partir de la Tache renvoyée. Relais et contrôle (INV-WORKFLOW-1) : mêmes routes ; leur état (livraisons, contrôle,
// consigne) vient de `workflow.js`, chargé à la demande seulement si la tâche en porte.
import { t, tn } from './langues.js';
import { h, pastille, remplacer } from './dom.js';
import { ouvrir, ouvrirNote, erreur } from './store.js';
import { api, post } from './api.js';

const enc = encodeURIComponent;
export const TYPES_LIEN = [
  { valeur: 'alimente', libelle: t('liens.alimente'), aide: t('liens.alimente_aide') },
  { valeur: 'prerequis', libelle: t('liens.prerequis'), aide: t('liens.prerequis_aide') },
  { valeur: 'voir_aussi', libelle: t('liens.voir_aussi'), aide: t('liens.voir_aussi_aide') },
  { valeur: 'relais', libelle: t('liens.relais'), aide: t('liens.relais_aide') },
  { valeur: 'controle_par', libelle: t('liens.controle_par'), aide: t('liens.controle_par_aide') },
];

export async function lier(source, type, cible) {
  try { return await post(`/taches/${enc(source)}/liens`, { type, cible }); } catch (e) { erreur(e.message); return null; }
}
export async function lierNote(source, cible) {
  try { return await post(`/taches/${enc(source)}/liens/note`, { cible }); } catch (e) { erreur(e.message); return null; }
}
export function selectType(titre, valeur = 'voir_aussi') {
  return h('select', { class: 'type-lien', 'aria-label': t('liens.type_vers', { titre }) },
    TYPES_LIEN.map((x) => h('option', { value: x.valeur, selected: x.valeur === valeur ? true : null }, x.libelle)));
}
async function retirer(source, type, cible) {
  try { return await post(`/taches/${enc(source)}/liens/retirer`, { type, cible }); } catch (e) { erreur(e.message); return null; }
}

function ligneLien(ref, type, source, surChangement) {
  return h('li', { class: 'lien' }, pastille(ref.statut),
    h('button', { class: 'lien-titre', type: 'button', title: t('liens.ouvrir', { titre: ref.titre }), onclick: () => ouvrir(ref.id) }, ref.titre || ref.id),
    type ? h('button', { class: 'btn-discret', type: 'button', 'aria-label': t('liens.retirer_label', { titre: ref.titre }),
      onclick: async () => { const r = await retirer(source, type, ref.id); if (r) surChangement(r); } }, t('liens.retirer'))
      : h('span', { class: 'lien-note', title: t('liens.calcule_titre') }, t('liens.calcule')));
}
function groupe(titre, refs, type, source, surChangement) {
  if (!refs.length) return null;
  return h('div', { class: 'lien-groupe' }, h('h4', null, titre),
    h('ul', null, refs.map((r) => ligneLien(r, type, source, surChangement))));
}

// INV-ATTENTE-1 : « Attend : » + un lien par prérequis non terminé (avec son statut) ; introuvable = lien cassé.
function ligneAttend(l) {
  if (!(l.attend?.length || l.casses?.length)) return null;
  return h('p', { class: 'liens-attend', 'data-id': 'liens-attend' }, h('b', null, t('liens.attend')), ' ',
    (l.attend || []).map((r) => h('span', { class: 'lien-attend' }, pastille(r.statut), ' ',
      h('button', { class: 'lien-titre', type: 'button', title: t('liens.ouvrir', { titre: r.titre }), onclick: () => ouvrir(r.id) }, r.titre || r.id), ' ')),
    (l.casses || []).map((id) => h('span', { class: 'lien-casse' }, t('liens.casse', { id }), ' ')));
}

export function carteLiens(tache, surChangement) {
  const l = tache.liens || {};
  const [al, ap, va] = [l.alimente || [], l.alimente_par || [], l.voir_aussi || []];
  const [pr, rp] = [l.prerequis || [], l.requis_par || []];
  const [re, rd, cp, cd] = [l.relais || [], l.relais_de || [], l.controle_par || [], l.controle_de || []];
  const lierType = (type) => async () => { const r = await dialogueLier(tache, type); if (r) surChangement(r); };
  // INV-REACTIVITE-1 : l'état du workflow (livraisons, contrôle, consigne) ne se charge que si la tâche en porte.
  const flux = re.length + rd.length + cp.length + cd.length ? h('div', { class: 'liens-workflow', 'data-id': 'liens-workflow' }) : null;
  if (flux) import('./workflow.js').then((m) => m.carteWorkflow(flux, tache, surChangement)).catch((e) => erreur(e.message));
  return h('section', { class: 'liens-carte', 'aria-label': t('liens.titre') },
    h('div', { class: 'liens-tete' }, h('h3', null, t('liens.titre')),
      h('button', { class: 'btn petit', type: 'button', onclick: lierType() }, t('liens.lier'))),
    h('div', { class: 'liens-gestes' },
      h('button', { class: 'btn-discret', type: 'button', 'data-id': 'passer-relais', onclick: lierType('relais') }, t('liens.passer_relais')),
      h('button', { class: 'btn-discret', type: 'button', 'data-id': 'faire-controler', onclick: lierType('controle_par') }, t('liens.faire_controler'))),
    ligneAttend(l),
    al.length + ap.length + va.length + pr.length + rp.length + re.length + rd.length + cp.length + cd.length ? null : h('p', { class: 'vide' }, t('liens.aucun')),
    groupe(t('liens.g_relais'), re, 'relais', tache.id, surChangement),
    groupe(t('liens.g_relais_de'), rd, null, tache.id, surChangement),
    groupe(t('liens.g_controle_par'), cp, 'controle_par', tache.id, surChangement),
    groupe(t('liens.g_controle_de'), cd, null, tache.id, surChangement),
    flux,
    groupe(t('liens.g_alimente'), al, 'alimente', tache.id, surChangement),
    groupe(t('liens.g_alimente_par'), ap, null, tache.id, surChangement),
    groupe(t('liens.g_prerequis'), pr, 'prerequis', tache.id, surChangement),
    groupe(t('liens.g_requis_par'), rp, null, tache.id, surChangement),
    groupe(t('liens.g_voir_aussi'), va, 'voir_aussi', tache.id, surChangement),
    prochesNonLiees(tache, surChangement));
}

function ligneProche(source, s, note, surChangement) {
  const titre = s.titre || s.chemin || s.id;
  const type = note ? null : selectType(titre);
  const li = h('li', { class: `proche${note ? ' f-notes' : ''}`, 'data-proche': note ? s.chemin : s.id },
    note ? h('span', { class: 'lien-note' }, t('liens.note')) : pastille(s.statut),
    h('button', { class: 'lien-titre', type: 'button', title: s.chemin || null, onclick: () => (note ? ouvrirNote(s.chemin) : ouvrir(s.id)) }, titre),
    type,
    h('button', { class: 'btn petit', type: 'button', 'aria-label': t('liens.lier_titre', { titre }), onclick: async () => {
      const r = note ? await lierNote(source, s.chemin) : await lier(source, type.value, s.id);
      if (r) { li.remove(); surChangement(r); }
    } }, t('liens.valider')));
  return li;
}
// La carte se redessine à chaque changement : le même bloc est rendu tant que la tâche ne change pas (il reste ouvert).
let proches = null;
function prochesNonLiees(tache, surChangement) {
  if (proches?.id === tache.id) return proches.el;
  const corps = h('div', null);
  const el = h('details', { class: 'proches-non-liees', 'data-id': 'proches-non-liees', ontoggle: async (e) => {
    if (!e.target.open || corps.dataset.charge) return;
    corps.dataset.charge = '1';
    remplacer(corps, h('p', { class: 'vide' }, t('liens.proches_chargement')));
    try {
      const p = await api(`/rapprochement/taches/${enc(tache.id)}/proches`);
      const lignes = [...p.taches.map((c) => ligneProche(tache.id, c, false, surChangement)),
        ...p.notes.map((n) => ligneProche(tache.id, n, true, surChangement))];
      remplacer(corps, lignes.length ? h('ul', { class: 'props' }, lignes) : h('p', { class: 'vide' }, t('liens.proches_aucune')));
    } catch (x) { delete corps.dataset.charge; remplacer(corps, h('p', { class: 'vide' }, x.message)); }
  } }, h('summary', null, t('liens.proches_titre')), corps);
  proches = { id: tache.id, el };
  return el;
}

// Dialogue : type + recherche (combobox). Résout avec la Tache mise à jour, ou null.
export function dialogueLier(source, type = TYPES_LIEN[0].valeur) {
  return new Promise((resolve) => {
    let cible = null, resultats = [], actif = -1, minuteur = 0, seq = 0, fait = false;
    const fin = (v) => { if (!fait) { fait = true; resolve(v); } };
    const radios = h('fieldset', { class: 'radios' }, h('legend', null, t('liens.type_lien')),
      TYPES_LIEN.map((x) => h('label', { class: 'radio-aide' },
        h('input', { type: 'radio', name: 'type', value: x.valeur, checked: x.valeur === type ? true : null }), ' ', h('b', null, x.libelle),
        h('span', { class: 'aide' }, x.aide))));
    const champ = h('input', { id: 'lier-q', type: 'text', role: 'combobox', 'aria-expanded': 'false', 'aria-controls': 'lier-liste',
      'aria-autocomplete': 'list', autocomplete: 'off', placeholder: t('liens.chercher') });
    const liste = h('ul', { id: 'lier-liste', class: 'resultats', role: 'listbox', 'aria-label': t('liens.resultats'), hidden: true });
    const statut = h('p', { class: 'note', 'aria-live': 'polite' });
    const choix = h('p', { class: 'choix', hidden: true });
    const ok = h('button', { type: 'submit', class: 'btn primaire', disabled: true }, t('liens.valider'));
    const dlg = h('dialog', { class: 'dlg', 'aria-label': t('liens.dlg_label') });
    const form = h('form', { method: 'dialog', class: 'dlg-form' }, h('h3', null, t('liens.dlg_label')), radios,
      h('div', { class: 'champ' }, h('label', { for: 'lier-q' }, t('liens.tache_cible')), champ, liste, statut, choix),
      h('div', { class: 'dlg-actions' }, h('button', { type: 'button', class: 'btn', onclick: () => dlg.close() }, t('liens.annuler')), ok));
    dlg.append(form);

    const marquer = () => {
      [...liste.children].forEach((li, i) => { li.setAttribute('aria-selected', String(i === actif)); li.classList.toggle('actif', i === actif); });
      if (actif >= 0) { champ.setAttribute('aria-activedescendant', `lier-r${actif}`); liste.children[actif]?.scrollIntoView({ block: 'nearest' }); }
      else champ.removeAttribute('aria-activedescendant');
    };
    const choisir = (r) => {
      cible = r; ok.disabled = false; liste.hidden = true; champ.setAttribute('aria-expanded', 'false');
      choix.hidden = false;
      remplacer(choix, t('liens.cible'), h('b', null, r.titre), ' ', h('span', { class: 'fil-mini' }, (r.fil_ariane || []).join(' › ')));
      statut.textContent = '';
    };
    const afficher = () => {
      liste.hidden = !resultats.length; champ.setAttribute('aria-expanded', String(resultats.length > 0));
      remplacer(liste, resultats.map((r, i) => h('li', { id: `lier-r${i}`, role: 'option', 'aria-selected': 'false',
        onmousedown: (e) => { e.preventDefault(); choisir(r); } },
      pastille(r.statut), h('span', { class: 'res-titre' }, r.titre), h('span', { class: 'fil-mini' }, (r.fil_ariane || []).join(' › ')))));
      actif = -1; marquer();
    };
    async function chercher() {
      const q = champ.value.trim(), mon = ++seq;
      if (!q) { resultats = []; afficher(); statut.textContent = ''; return; }
      try {
        const rs = await api(`/recherche?q=${enc(q)}&limite=12`);
        if (mon !== seq) return;
        resultats = (rs || []).filter((r) => r.id !== source.id);
        afficher();
        statut.textContent = resultats.length ? tn('liens.resultats_n', resultats.length) : t('liens.aucune_trouvee');
      } catch (e) { if (mon === seq) statut.textContent = e.message; }
    }
    champ.addEventListener('input', () => {
      cible = null; ok.disabled = true; choix.hidden = true;
      clearTimeout(minuteur); minuteur = setTimeout(chercher, 250);
    });
    champ.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' && resultats.length) { e.preventDefault(); actif = (actif + 1) % resultats.length; marquer(); }
      else if (e.key === 'ArrowUp' && resultats.length) { e.preventDefault(); actif = (actif - 1 + resultats.length) % resultats.length; marquer(); }
      else if (e.key === 'Enter' && actif >= 0) { e.preventDefault(); choisir(resultats[actif]); }
      else if (e.key === 'Escape' && !liste.hidden) { e.stopPropagation(); e.preventDefault(); liste.hidden = true; champ.setAttribute('aria-expanded', 'false'); }
    });
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!cible) return;
      ok.disabled = true;
      const r = await lier(source.id, new FormData(form).get('type'), cible.id);
      if (r) { fin(r); dlg.close(); } else ok.disabled = false;
    });
    dlg.addEventListener('close', () => { clearTimeout(minuteur); fin(null); dlg.remove(); });
    document.body.append(dlg);
    dlg.showModal();
    champ.focus();
  });
}
