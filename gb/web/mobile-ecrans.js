// Écrans de l'application mobile : accueil, conversation, projet, fiche, à traiter.
import { store, api, q, isoDay } from './core.js';
import { Discussion } from './mobile-saisie.js';
import {
  h, ic, rond, btn, vide, redige, ligne, ligneTache, bulle, tenter, etatTache, point, aSuivre, nomNiveau, jour, depuis, quand,
  aller, route, versCible, feuille, fermer, confirmer, choisir, ecrire, coque, charger, memoire, niveauDe, tousNiveaux, icFichier,
} from './mobile-base.js';

const lire = (chemin, params) => api('GET', chemin + (params ? q(params) : ''));
const bloc = (titre, contenu, plus) => [h('h2', { class: 'titre2' }, titre, plus), contenu];
const listeRecents = async (n) => (await lire('/recents', { closes: 0 })).taches.slice(0, n);

// Saisie sans fil affiché : une fois le message parti, on rejoint la conversation.
function saisieSeule(e, cible, invite) {
  e.discussion = new Discussion(cible, {
    scroller: h('div'), host: h('div'), invite, onSent: () => { if (!e.mort) aller(...versCible(cible)); },
  });
  e.zone = e.discussion.composer;
}
const actualiser = (e, cible) => {
  if (store.etat?.actives) e.discussion.setActive(store.etat.actives.includes(cible));
  e.discussion.refreshState();
};

// ---------- Accueil ----------
export const attendues = (j) => (j ? [...(j.attente || []), ...(j.a_valider || []), ...(j.interrompues || [])] : []);

export function accueil() {
  const e = { onglet: 'accueil', nom: 'Accueil', corps: h('div', { class: 'accueil' }) };
  saisieSeule(e, 'd:', 'Écrire à la direction');
  e.refresh = () => {
    const liste = attendues(memoire.jour);
    e.corps.replaceChildren(...[h('h1', {}, 'Bonjour, que faut-il avancer ?'),
      liste.length > 0 && h('button', { type: 'button', class: 'pile', onclick: () => aller('a-traiter') },
        h('b', {}, liste.length > 1 ? liste.length + ' tâches vous attendent' : 'Une tâche vous attend'),
        // au-delà de quelques tâches, le partage renseigne mieux que le premier titre
        h('span', {}, liste.length > 5 ? [[memoire.jour.attente, 'à répondre'], [memoire.jour.a_valider, 'à valider'],
          [memoire.jour.interrompues, 'à relancer']].filter(([l]) => l?.length).map(([l, mot]) => `${l.length} ${mot}`).join(', ')
          : liste[0].titre), ic('chev'))].filter(Boolean));
    actualiser(e, 'd:');
  };
  e.destroy = () => e.discussion.destroy();
  return e;
}

// ---------- Conversation ----------
function conversation(cible, e) {
  const bandeau = h('div', { class: 'bandeau' });
  e.onglet = 'accueil';
  e.bas = true;
  e.monter = (scroller) => {
    e.discussion = new Discussion(cible, { scroller, host: bandeau, invite: e.invite });
    e.discussion.stick = true;
    e.corps = h('div', { class: 'fil' }, bandeau, e.discussion.log, e.discussion.running);
    e.zone = e.discussion.composer;
  };
  e.destroy = () => e.discussion.destroy();
  return e;
}

export function parler(chemin) {
  const e = conversation('d:' + chemin, {
    titre: nomNiveau(chemin), sous: 'Responsable du projet', invite: 'Écrire au responsable', surTitre: () => aller('niveau', chemin),
  });
  e.droite = rond('fiche', 'Page du projet', e.surTitre);
  e.refresh = () => actualiser(e, 'd:' + chemin);
  return e;
}

export function discuter(id) {
  const e = conversation('t:' + id, { titre: 'Tâche', invite: 'Écrire à l’agent', surTitre: () => aller('tache', id) });
  e.droite = rond('fiche', 'Fiche de la tâche', e.surTitre);
  e.refresh = async () => {
    actualiser(e, 't:' + id);
    try {
      const t = await lire('/tache', { id });
      if (e.mort || memoire.coupe) return;
      Object.assign(e, { titre: t.titre, sous: [point(t, true), nomNiveau(t.niveau)] });
      coque.tete(e);
    } catch { /* la conversation signale déjà l'erreur */ }
  };
  return e;
}
export function repondre(id, debut) {
  if (debut && !store.drafts.get('msg:t:' + id)) store.drafts.set('msg:t:' + id, debut);
  memoire.saisir = true; // la saisie prend le focus à l'arrivée
  aller('discuter', id);
}

// ---------- Projet ----------
export function niveau(chemin) {
  const parent = chemin.includes('/') ? chemin.slice(0, chemin.lastIndexOf('/')) : '';
  const e = {
    onglet: 'accueil', retour: true, titre: nomNiveau(chemin), sous: chemin ? nomNiveau(parent) : null, corps: h('div'),
    droite: rond('plus', 'Nouvelle tâche ici', () => nouvelleTache('', chemin)),
  };
  let closes = false;
  saisieSeule(e, 'd:' + chemin, 'Écrire au responsable');
  e.refresh = () => {
    actualiser(e, 'd:' + chemin);
    return charger(e, async () => ({ n: await lire('/niveau', { chemin }), closes }), ({ n }) => {
      const suivies = n.taches.filter(aSuivre);
      const finies = n.taches.length - suivies.length;
      return h('div', {},
        ligne('parler', 'Discussion avec le responsable', n.active ? 'Au travail' : null, () => aller('parler', chemin)),
        n.sous_dossiers.length > 0 && bloc('Projets', n.sous_dossiers.map((s) => ligne('dossier', s.nom,
          s.ouvertes_total ? `${s.ouvertes_total} tâche${s.ouvertes_total > 1 ? 's' : ''}` : null, () => aller('niveau', s.chemin)))),
        bloc('Tâches', (closes ? n.taches : suivies).length ? (closes ? n.taches : suivies).map((t) => ligneTache(t))
          : vide(n.sous_dossiers.length ? 'Aucune tâche à ce niveau. Les projets ci-dessus portent les leurs.' : 'Aucune tâche ouverte ici.')),
        finies > 0 && !closes && btn(`Voir aussi ${finies} tâche${finies > 1 ? 's closes' : ' close'}`, () => { closes = true; e.refresh(); }, 'discret'),
        n.notes.length > 0 && bloc('Notes', n.notes.map((x) => ligne('fiche', titreDe(x.titre), null, () => aller('note', x.chemin)))),
        bloc('Documents', ligne('dossier', 'Ouvrir le dossier', nomNiveau(chemin), () => aller('fichiers', 'cerveau/' + chemin))));
    });
  };
  e.destroy = () => e.discussion.destroy();
  return e;
}
export const titreDe = (nom) => {
  const t = nom.replace(/\.md$/i, '');
  return /^[a-z0-9-]+$/.test(t) ? t.replace(/-/g, ' ').replace(/^./, (c) => c.toUpperCase()) : t;
};

// ---------- Fiche de tâche ----------
export function tache(id) {
  const e = { onglet: 'accueil', retour: true, titre: 'Fiche de la tâche', corps: h('div', { class: 'fiche' }), zone: h('div', { class: 'gestes bord' }) };
  const changer = (champs) => tenter(async () => { await api('PATCH', '/tache', { id, ...champs }); await e.refresh(); });

  const cases = (t, zone) => t[zone].map((c) => h('button', {
    type: 'button', class: 'case', role: 'checkbox', 'aria-checked': String(c.fait),
    onclick: async (ev) => {
      const b = ev.currentTarget;
      const fait = b.getAttribute('aria-checked') !== 'true';
      b.setAttribute('aria-checked', String(fait));
      if (!await tenter(() => api('POST', '/case', { id, zone, i: c.i, fait }))) b.setAttribute('aria-checked', String(!fait));
      else e.refresh();
    },
  }, h('i', {}, ic('coche')), redige(c.texte, 'span')));
  const compte = (liste) => h('em', {}, `${liste.filter((c) => c.fait).length} sur ${liste.length}`);
  const modifier = (nom, faire) => h('button', { type: 'button', class: 'lien', 'aria-label': nom, onclick: faire }, 'Modifier');

  const statut = (t) => choisir('Statut', store.etat.statuts
    .map((s) => { const x = { ...t, active: false, statut: s.valeur, libelle: s.libelle, groupe: s.groupe }; return [s.valeur, etatTache(x)[1], null, point(x)]; }),
  t.statut, (v) => (v === store.etat.roles.valide ? valider(t) : changer({ statut: v })));
  const priorite = (t) => choisir('Priorité', [['haute', 'Haute', 'Passe avant les autres', 'fanion'], ['', 'Normale', null, 'fanion'],
    ['basse', 'Basse', 'Passe après les autres', 'fanion']], t.priorite || '', (v) => changer({ priorite: v }));
  const echeance = (t) => {
    const dans = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return isoDay(d); };
    const options = [['Demain', dans(1)], ['Dans une semaine', dans(7)], ['Dans un mois', dans(30)]];
    const date = h('input', { type: 'date', 'aria-label': 'Autre date', value: t.echeance || '' });
    const poser = (v) => fermer(() => changer({ echeance: v }));
    feuille([h('h2', {}, 'Échéance'), options.map(([nom, d]) => ligne('jour', nom, jour(d), () => poser(d), t.echeance === d ? 'coche' : null)),
      h('div', { class: 'autre-date' }, h('label', { class: 'champ' }, h('span', {}, 'Autre date'), date),
        btn('Choisir', () => { if (date.value) poser(date.value); else date.focus(); })),
      t.echeance && ligne('croix', 'Aucune', null, () => poser(''), null)]);
  };

  e.refresh = () => charger(e, () => lire('/tache', { id }), (t) => {
    const [, etat] = etatTache(t);
    const fini = t.statut === store.etat.roles.termine && !t.active;
    const attend = t.statut === store.etat.roles.attente_utilisateur && !t.active;
    e.zone.replaceChildren(btn(attend ? 'Répondre' : t.active ? 'Suivre' : 'Discuter', () => (attend ? repondre(id) : aller('discuter', id)), fini ? '' : 'plein'),
      ...(fini ? [btn('Valider', () => valider(t), 'plein')] : []));
    return [
      t.mere && h('button', { type: 'button', class: 'mere', onclick: () => aller('tache', t.mere.id) }, ic(t.mere.routine ? 'boucle' : 'fiche'), h('span', {}, t.mere.titre)),
      h('h1', {}, t.titre),
      h('div', { class: 'puces' },
        h('button', { type: 'button', class: 'puce', 'aria-label': 'Statut : ' + etat, onclick: () => statut(t) }, point(t), etat),
        h('button', { type: 'button', class: 'puce', 'aria-label': 'Projet : ' + nomNiveau(t.niveau), onclick: () => aller('niveau', t.niveau) }, ic('dossier'), h('span', {}, nomNiveau(t.niveau))),
        h('button', { type: 'button', class: 'puce', onclick: () => echeance(t) }, ic('jour'), t.echeance ? jour(t.echeance) : 'Sans échéance'),
        h('button', { type: 'button', class: 'puce', onclick: () => priorite(t) }, ic('fanion'), t.priorite ? 'Priorité ' + t.priorite : 'Priorité normale')),
      bloc('État', t.etat?.trim() ? redige(t.etat) : vide('Rien d’écrit pour l’instant.'),
        modifier('Modifier l’état', () => ecrire('État', { cle: 'zone:' + id + ':etat', valeur: t.etat || '', invite: 'Où en est la tâche ?',
          enregistrer: async (texte) => { await api('PUT', '/zone', { id, zone: 'etat', texte }); await e.refresh(); } }))),
      bloc('Fini quand', t.fini.length ? cases(t, 'fini')
        : vide(t.fini_definie ? 'Écrit en texte libre : voir la fiche entière.' : 'À définir avec l’agent.'), t.fini.length > 0 && compte(t.fini)),
      t.deroule.length > 0 && bloc('Déroulé', cases(t, 'deroule'), compte(t.deroule)),
      t.notes?.trim() && bloc('Notes', redige(t.notes)),
      t.filles?.length > 0 && bloc('Sous-tâches', t.filles.map((x) => ligneTache(x))),
      t.routine_active && bloc('Routine', [h('p', {}, t.routines_en_pause ? 'En pause' : 'Prochaine occurrence : ' + quand(t.prochaine)),
        btn('Lancer une occurrence', () => tenter(async () => {
          const r = await api('POST', '/occurrence', { id });
          if (r.mode === 'sautee') bulle('Une occurrence est déjà en cours ou déjà faite');
          else if (r.cible) aller(...versCible(r.cible));
        }), 'discret')]),
      t.automatisation && bloc('Automatisation', btn('Lancer maintenant', () => tenter(async () => {
        await api('POST', '/automatisation', { id });
        aller('discuter', id);
      }), 'discret')),
      t.fichiers?.length > 0 && bloc('Fichiers', t.fichiers.map((f) => ligne(icFichier(f.chemin), f.chemin.split('/').pop(), nomNiveau(f.chemin.split('/').slice(0, -1).join('/')),
        () => aller(/\.md$/i.test(f.chemin) ? 'note' : 'doc', (/\.md$/i.test(f.chemin) ? '' : 'cerveau/') + f.chemin)))),
      bloc('Registre', [t.registre.length > 0 ? h('ul', { class: 'registre' }, [...t.registre].reverse().map((l) => h('li', {},
        h('time', {}, [l.date && quand(l.date), l.auteur].filter(Boolean).join(' · ')), redige(l.texte)))) : vide('Aucune ligne.'),
      btn('Ajouter une ligne', () => ecrire('Ajouter au registre', { cle: 'reg:' + id, invite: 'Ce qui s’est passé', geste: 'Ajouter', lignes: 2,
        enregistrer: async (texte) => { if (!texte) throw new Error('Écrivez d’abord la ligne.'); await api('POST', '/registre', { id, texte }); await e.refresh(); } }), 'discret')]),
      h('div', { class: 'suite' }, ligne('fiche', 'Lire la fiche entière', null, () => aller('note', id)),
        !t.active && ligne('dossier', 'Changer de projet', nomNiveau(t.niveau), () => choisirNiveau(t.niveau, (c) => fermer(() => deplacer(t, c)))),
        ligne('croix', 'Supprimer la tâche', null, () => supprimer(t), null)),
    ].flat(9).filter(Boolean);
  });
  return e;
}

async function deplacer(t, niveau) {
  if (niveau === t.niveau) return;
  await tenter(async () => {
    const r = await api('POST', '/deplacement', { id: t.id, niveau });
    bulle('Rangée dans « ' + nomNiveau(r.niveau) + ' »');
    aller('tache', r.id);
    coque.relire();
  });
}

async function supprimer(t) {
  if (!await confirmer('Supprimer cette tâche ?', 'Sa fiche ira à la corbeille de l’ordinateur, sans rien verser dans l’historique. Les documents produits restent en place.', 'Supprimer', true)) return;
  await tenter(async () => {
    await api('POST', '/suppression', { id: t.id, confirmer: true });
    bulle('Tâche mise à la corbeille');
    aller('niveau', t.niveau);
    coque.relire();
  });
}

export async function valider(t) {
  if (!await confirmer('Valider cette tâche ?', 'Son registre rejoint l’historique du projet et sa fiche est archivée.', 'Valider')) return;
  await tenter(async () => {
    const r = await api('PATCH', '/tache', { id: t.id, statut: store.etat.roles.valide, confirmer: true });
    bulle(r.archivee === undefined || r.archivee ? 'Tâche validée' : 'Statut modifié');
    if (location.hash !== '#/a-traiter') aller('a-traiter');
    coque.relire();
  });
}

// ---------- À traiter ----------
const PAGE = 30;
export function aTraiter() {
  const e = { onglet: 'attente', titre: 'À traiter', corps: h('div') };
  const vus = {}; // cartes montrées, par groupe
  const b = (nom, faire, plein) => btn(nom, faire, plein ? 'plein' : '');
  const etatDe = (t) => (t.etat?.trim() ? redige(t.etat) : vide('L’agent n’a pas écrit d’état : voir la discussion.'));
  const carte = (t, contenu, ...gestes) => h('li', { class: 'demande' },
    h('button', { type: 'button', class: 'entete', onclick: () => aller('tache', t.id) }, h('h3', {}, t.titre),
      h('span', { class: 'ou' }, point(t, true), [nomNiveau(t.niveau), depuis(t.activite || t.modifie)].filter(Boolean).join(', '))),
    contenu, h('div', { class: 'gestes' }, gestes));

  e.refresh = () => charger(e, async () => {
    const j = memoire.jour || await lire('/aujourdhui');
    return { ...j, filtre: memoire.filtre, vus: { ...vus } };
  }, (j) => {
    const g = { repondre: j.attente || [], valider: j.a_valider || [], coupe: j.interrompues || [], cours: j.actives || [], trier: j.a_trier || [] };
    if (memoire.filtre === 'trier' && !g.trier.length) memoire.filtre = 'tout';
    const f = memoire.filtre;
    const vu = (c) => f === 'tout' || f === c;
    const filtre = (cle, nom, n) => h('button', {
      type: 'button', 'aria-pressed': String(f === cle), onclick: () => { memoire.filtre = cle; e.refresh(); },
    }, nom + (n === undefined ? '' : ' ' + n));
    const groupe = (cle, dessin) => {
      if (!(cle === 'coupe' ? f === 'tout' : vu(cle))) return null;
      const n = vus[cle] || PAGE;
      return [g[cle].slice(0, n).map(dessin), g[cle].length > n && h('li', { class: 'suite' },
        btn(`Voir la suite (${g[cle].length - n})`, () => { vus[cle] = n + PAGE; e.refresh(); }, 'discret'))];
    };
    const reprendre = (x, action, mot) => tenter(async () => { await api('POST', '/reprise', { i: x.i, action }); bulle(mot); await coque.relire(); });
    const trier = async (x, action) => {
      if (action === 'supprimer' && !await confirmer('Supprimer ce fichier ?', x.chemin.split('/').pop() + ' ira à la corbeille de l’ordinateur.', 'Supprimer', true)) return;
      await tenter(async () => {
        await api('POST', '/tri', { ...(x.cible ? { cible: x.cible } : { id: x.id }), chemin: x.chemin, action, confirmer: true });
        bulle(action === 'garder' ? 'Fichier gardé' : 'Fichier supprimé');
        await coque.relire();
      });
    };
    const total = f === 'tout' ? Object.values(g).reduce((s, x) => s + x.length, 0) : g[f].length;
    return [
      h('div', { class: 'filtres', role: 'group', 'aria-label': 'Montrer' }, filtre('tout', 'Tout'), filtre('repondre', 'À répondre', g.repondre.length),
        filtre('valider', 'À valider', g.valider.length), filtre('cours', 'En cours', g.cours.length),
        g.trier.length > 0 && filtre('trier', 'Fichiers', g.trier.length)),
      h('ul', {},
        groupe('repondre', (t) => carte(t, etatDe(t), b('Répondre', () => repondre(t.id), true))),
        groupe('valider', (t) => carte(t, etatDe(t), b('Valider', () => valider(t), true), b('Renvoyer', () => repondre(t.id, 'À reprendre : ')))),
        groupe('coupe', (x) => h('li', { class: 'demande' },
          h('button', { type: 'button', class: 'entete', onclick: () => aller(...versCible(x.cible)) }, h('h3', {}, x.titre || nomNiveau(x.cible.slice(2))),
            h('span', { class: 'ou' }, h('i', { class: 'point' }), 'Interrompue, ' + depuis(x.quand))),
          h('p', { class: 'consigne' }, x.texte), h('div', { class: 'gestes' }, b('Relancer', () => reprendre(x, 'relancer', 'Travail relancé'), true),
            b('Écarter', () => reprendre(x, 'ecarter', 'Consigne écartée'))))),
        groupe('cours', (t) => carte(t, h('p', {}, 'Travaille sur l’ordinateur'), b('Suivre', () => aller('discuter', t.id)))),
        vu('trier') && g.trier.length > 0 && h('li', { class: 'intertitre' }, h('h2', { class: 'titre2' }, 'Fichiers à trier')),
        groupe('trier', (x) => h('li', { class: 'demande' },
          h('button', { type: 'button', class: 'entete', onclick: () => aller(...(/\.md$/i.test(x.chemin) ? ['note', x.chemin] : ['doc', 'cerveau/' + x.chemin])) },
            h('h3', {}, x.chemin.split('/').pop()), h('span', { class: 'ou' }, ic(icFichier(x.chemin)), h('span', {}, 'Créé par « ' + (x.titre || nomNiveau(x.cible?.slice(2) || '')) + ' »' + (x.ephemere ? ', éphémère' : '')))),
          h('div', { class: 'gestes' }, b('Garder', () => trier(x, 'garder'), true), b('Supprimer', () => trier(x, 'supprimer')))))),
      !total && h('p', { class: 'vide rien' }, 'Rien ici. Une notification arrive dès qu’un agent a besoin de vous.'),
    ];
  });
  return e;
}

// ---------- Nouvelle tâche ----------
export function nouvelleTache(titre = '', chemin) {
  const { nom, arg } = route();
  const capture = store.etat?.capture;
  chemin ??= nom === 'niveau' || nom === 'parler' ? arg : nom === 'discuter' || nom === 'tache' ? niveauDe(arg) : '';
  chemin ||= capture || '';
  const champ = h('input', { type: 'text', maxlength: 200, autocomplete: 'off', placeholder: 'Ce qu’il faut obtenir', 'aria-label': 'Titre de la tâche',
    onkeydown: (ev) => { if (ev.key === 'Enter') creer(); } });
  champ.value = titre || store.drafts.get('new-task') || '';
  champ.addEventListener('input', () => store.drafts.set('new-task', champ.value));
  let encours = false;
  const creer = async () => {
    const t = champ.value.trim();
    if (!t) { champ.focus(); return; }
    if (encours) return;
    encours = true;
    await tenter(async () => {
      const x = await api('POST', '/tache', { niveau: chemin, titre: t });
      store.drafts.delete('new-task');
      aller('discuter', x.id);
      bulle('Tâche créée');
    });
    encours = false;
  };
  feuille([h('h2', {}, 'Nouvelle tâche'), h('label', { class: 'champ' }, champ),
    ligne('dossier', nomNiveau(chemin), dans(chemin), () => choisirNiveau(chemin, (c) => nouvelleTache(champ.value, c))),
    h('div', { class: 'gestes' }, btn('Annuler', () => fermer()), btn('Créer la tâche', creer, 'plein'))]);
  if (!titre) champ.focus();
}

const dans = (c) => (c && c === store.etat?.capture ? 'Projet à choisir plus tard' : c.includes('/') ? c.split('/').slice(0, -1).join(' / ')
  : c ? 'Direction générale' : 'La direction choisira le projet');

function choisirNiveau(actuel, faire) {
  const tous = tousNiveaux().filter((n) => n.chemin || !store.etat?.capture);
  const liste = h('div');
  const montrer = (mot) => liste.replaceChildren(...tous.filter((n) => nomNiveau(n.chemin).toLowerCase().includes(mot)).slice(0, 60)
    .map((n) => ligne('dossier', nomNiveau(n.chemin), dans(n.chemin), () => faire(n.chemin), n.chemin === actuel ? 'coche' : null)));
  montrer('');
  feuille([h('h2', {}, 'Dans quel projet ?'), tous.length > 12 && h('label', { class: 'champ' }, ic('cherche'),
    h('input', { type: 'search', placeholder: 'Chercher un projet', 'aria-label': 'Chercher un projet', oninput: (ev) => montrer(ev.target.value.trim().toLowerCase()) })), liste]);
}

// Choisir la discussion qui recevra un fichier ou un texte.
export async function choisirDiscussion(titre, faire, fin, precision) {
  let recents = [];
  await tenter(async () => { recents = await listeRecents(6); });
  feuille([h('h2', {}, titre), precision && h('p', { class: 'recu' }, precision), recents.map((t) => ligne(point(t), t.titre, nomNiveau(t.niveau), () => fermer(() => faire('t:' + t.id)))),
    ligne('plus', 'Nouvelle discussion', 'Avec la direction', () => fermer(() => faire('d:')))], { fin });
}
export async function recentes() {
  let recents = [];
  if (await tenter(async () => { recents = await listeRecents(8); })) {
    feuille([h('h2', {}, 'Discussions récentes'), recents.length ? recents.map((t) => ligneTache(t, nomNiveau(t.niveau))) : vide('Aucune discussion.')]);
  }
}
