// Rôle : formulaire « Nouvelle tâche », chargé au premier geste (INV-REACTIVITE-1) — modèles, tâches et notes proches, projet à créer, doublon et rangement.
// Frontières : appelé par bandeau.js (bouton, évènement `nouvelle`) ; la création passe par l'API puis ouvre la tâche. INV-WEB-1 : tout passe par h().
import { t } from './langues.js';
import { h, remplacer, filLisible, libelleBrut } from './dom.js';
import { S, emit, ouvrir, erreur, parcourir } from './store.js';
import { simple } from './interface.js';
import { post, api } from './api.js';
import { formulaire, champ } from './dialogue.js';
import { PRIORITES } from './temps.js';
import { galerieModeles } from './modeles.js';
import { dialogueRangement } from './lignes.js';
import { libelleNature } from './nature-tags.js';
let sug = null; // suggestions.js, chargé à l'ouverture du formulaire (INV-LIEN-3)

// INV-RAPPROCHEMENT-1 : tâches proches de la demande, avec « Compléter celle-ci » (message sur l'existante).
const DELAI_PROCHES = 350;
function carteProche(c, completer, choix) {
  return h('li', { class: 'proche', 'data-id': c.id },
    choix && c.ouverte ? sug.caseLien(choix, `t:${c.id}`, c.titre, c.id, false) : null, // INV-LIEN-3 : lier, à la création
    h('span', { class: 'proche-titre' }, c.titre), ' ',
    h('span', { class: 'proche-meta' }, `${c.ouverte ? libelleBrut(c.statut) : t('bandeau.close_recemment')} · ${filLisible(c.fil_ariane).join(' › ')}${c.forte ? t('bandeau.tres_proche') : ''}`),
    h('button', { type: 'button', class: 'btn', 'data-completer': c.id, onclick: (e) => completer(c, e.currentTarget) }, t('bandeau.completer')));
}
// Pertinence : titre, description et emplacement lus dans le formulaire à chaque frappe (INV-LIEN-3).
function listeProches(completer, choix) {
  const zone = h('div', { class: 'proches', 'data-id': 'proches', hidden: true, 'aria-live': 'polite' });
  let minuteur = 0; let seq = 0;
  const maj = () => {
    clearTimeout(minuteur);
    minuteur = setTimeout(async () => {
      const mon = ++seq;
      const f = zone.closest('form')?.elements;
      const titre = f?.titre?.value || '';
      if (titre.trim().length < 3) { zone.hidden = true; sug.garder(choix, new Set()); return; }
      const q = new URLSearchParams({ titre, description: f.description?.value || '', notes: '1' });
      if (f.conteneur?.value && f.conteneur.value !== NOUVEAU) q.set('conteneur', f.conteneur.value);
      try {
        const { candidates, notes = [] } = await api(`/rapprochement/proches?${q}`);
        if (mon !== seq) return; // une frappe plus récente a repris la main
        sug.garder(choix, new Set([...candidates.filter((c) => c.ouverte).map((c) => `t:${c.id}`), ...notes.map((n) => `n:${n.chemin}`)]));
        remplacer(zone, [candidates.length ? [h('p', { class: 'proche-entete' }, t('bandeau.proches')), h('ul', { class: 'props' }, candidates.map((c) => carteProche(c, completer, choix)))] : null,
          notes.length ? [h('p', { class: 'proche-entete f-notes' }, t('bandeau.notes_proches')), h('ul', { class: 'props f-notes', 'data-id': 'notes-proches' }, notes.map((n) => sug.ligneNote(n, choix)))] : null,
          candidates.some((c) => c.ouverte) || notes.length ? h('p', { class: 'proche-entete' }, t('bandeau.a_lier')) : null]);
        zone.hidden = !candidates.length && !notes.length;
      } catch { zone.hidden = true; }
    }, DELAI_PROCHES);
  };
  return { zone, maj };
}

// « ＋ Nouveau projet… » : le projet qui manque naît sous un conteneur choisi, la tâche s'y range.
const NOUVEAU = '\u0001nouveau-groupe'; // jamais un id de conteneur
function champsGroupe(options) {
  const nom = champ({ nom: 'groupe_nom', label: t('bandeau.groupe_nom'), requis: true }, 'g');
  const dans = champ({ nom: 'groupe_dans', label: t('bandeau.groupe_dans'), type: 'select', requis: true,
    options: [{ valeur: '', libelle: t('bandeau.groupe_choisir') }, ...options] }, 'g');
  const ctrls = [nom, dans].map((c) => c.querySelector('input, select'));
  const zone = h('div', { class: 'nouveau-groupe', 'data-id': 'nouveau-groupe', hidden: true }, nom, dans);
  const montrer = (oui) => { zone.hidden = !oui; for (const c of ctrls) c.required = oui; }; // requis seulement visibles
  montrer(false);
  return { zone, montrer, valeurs: () => ({ nom: ctrls[0].value.trim(), dans: ctrls[1].value }) };
}

// `pre` : valeurs de départ { titre, description, conteneur } (barre de chat d'une note, emplacement pré-choisi de l'arbre)
// et `parent` {id, titre} pour une sous-tâche (« ＋ Nouvelle tâche » de l'arbre) ; rien n'est créé avant « Créer ».
// Rend {id, lancer} de la tâche créée (ou complétée), sinon rien ; `differer` : « Lancer » est rendu à l'appelant au lieu de partir
// avec la création (page Email : le mail se range avant le premier tour, INV-MAIL-2) ; `encart` : texte rappelant le mail joint, en tête du dialogue.
// INV-EXECUTANT-1 : par défaut la tâche est confiée à l'IA et lancée ; « Garder pour moi » la pose `humain`, sans tour.
// Création refusée ou échouée : le dialogue se rouvre avec la saisie (le texte n'est jamais perdu).
export async function nouvelleTache(pre = {}) {
  for (;;) {
    const r = await saisieTache(pre);
    if (!r?.reprise) return r;
    pre = { ...pre, ...r.reprise };
  }
}

async function saisieTache(pre) {
  const parent = pre.parent || null;
  let conteneurs = [];
  const galerie = galerieModeles((m, carte) => {  // un modèle pré-remplit, rien n'est créé (INV-MODELES-1)
    const f = carte.closest('form');
    f.elements.titre.value = m.titre;
    f.elements.description.value = m.mission;
    f.elements.description.focus();
  });
  try { conteneurs = await api('/conteneurs'); } catch (e) { erreur(e.message); }
  const lieux = conteneurs.map((c) => ({ valeur: c.id, libelle: c.titre, groupe: [c.casquette, simple() ? '' : c.operation].filter(Boolean).join(' › ') }));
  const options = [{ valeur: '', libelle: t('bandeau.arrivee') }, ...lieux, { valeur: NOUVEAU, libelle: t('bandeau.nouveau_groupe'), fin: true }];
  const groupe = champsGroupe(lieux);
  let complete = null; // tâche complétée à la place d'une création
  const completer = async (c, bouton) => {
    const form = bouton.closest('form');
    const titre = form.elements.titre.value.trim();
    const texte = [titre, form.elements.description?.value.trim()].filter(Boolean).join('\n\n');
    try {
      await post(`/rapprochement/taches/${encodeURIComponent(c.id)}/completer`, { texte, titre });
      complete = c.id;
      bouton.closest('dialog').close();
    } catch (e) { erreur(e.message); }
  };
  sug = await import('./suggestions.js');
  const choix = new Map(); // INV-LIEN-3 : suggestions cochées, liées après la création
  const proches = listeProches(completer, choix);
  const v = await formulaire({
    titre: t('bandeau.nouvelle_titre'), valider: t('bandeau.creer'), corps: await galerie,
    texte: [pre.encart, [...parcourir(S.arbre)].some((x) => x.type === 'tache') ? '' : t('premiers-pas.avertissement')].filter(Boolean).join('\n\n') || undefined, // encart du mail joint ; première tâche : on dit ce que l'assistant pourra faire (D4)
    champs: [
      { nom: 'titre', label: t('bandeau.titre'), requis: true, valeur: pre.titre, sous: proches.zone, surSaisie: proches.maj },
      { nom: 'description', label: t('bandeau.description'), type: 'textarea', valeur: pre.description, aide: t('bandeau.description_aide'), surSaisie: proches.maj },
      parent ? { nom: 'sous', label: t('bandeau.sous_tache'), lecture: true, valeur: parent.titre }
        : pre.verrou ? { nom: 'lieu', label: simple() ? t('bandeau.projet') : t('bandeau.emplacement'), lecture: true, valeur: lieux.find((l) => l.valeur === pre.conteneur)?.libelle || pre.conteneur }
        : { nom: 'conteneur', label: simple() ? t('bandeau.projet') : t('bandeau.emplacement'), type: 'select', options, valeur: pre.conteneur, sous: groupe.zone, surSaisie: (x) => { groupe.montrer(x === NOUVEAU); proches.maj(); } },
      { nom: 'echeance', label: t('bandeau.echeance'), type: 'date', valeur: pre.echeance },
      { nom: 'priorite', label: t('bandeau.priorite'), type: 'select', accole: true, valeur: pre.priorite, options: [{ valeur: '', libelle: t('bandeau.aucune') }, ...PRIORITES.map(([valeur, libelle]) => ({ valeur, libelle }))] },
      { nom: 'garder', label: t('bandeau.garder'), type: 'checkbox', valeur: pre.garder },
      { nom: 'urgente', label: t('bandeau.urgente'), type: 'checkbox', valeur: pre.urgente },
    ],
  });
  if (complete) { emit('recharger'); ouvrir(complete); return { id: complete, lancer: false }; }
  if (!v) return;
  const reprise = { titre: v.titre, description: v.description, echeance: v.echeance, priorite: v.priorite, garder: v.garder, urgente: v.urgente, ...(v.conteneur && v.conteneur !== NOUVEAU && !pre.verrou && { conteneur: v.conteneur }) };
  let nt;
  try {
    const corps = { titre: v.titre.trim(), lancer: !v.garder && !pre.differer };
    if (v.garder) corps.executant = 'humain';
    else corps.mission = [v.titre.trim(), v.description.trim()].filter(Boolean).join('\n\n');
    if (v.description.trim()) corps.description = v.description.trim();
    if (parent) corps.parent = parent.id;
    else if (v.conteneur === NOUVEAU) corps.nouveau_groupe = groupe.valeurs();
    else if (pre.verrou) corps.conteneur = pre.conteneur; // verrou : le champ est en lecture seule, le lieu vient de l'appelant
    else if (v.conteneur) corps.conteneur = v.conteneur;
    if (v.echeance) corps.echeance = v.echeance;
    if (v.priorite) corps.priorite = v.priorite;
    try { nt = await post('/taches', corps); } catch (e) {
      if (e.statut !== 409 || !(e.corps?.candidates || e.corps?.rangement)) throw e;
      nt = e.corps.candidates ? await confirmerDoublon(corps, e.corps.candidates) : await dialogueRangement(corps, e.corps.rangement);
      if (!nt) return { reprise };
    }
    if (nt.liens) await sug.poserLiens(nt.id, choix); // tâche créée (vue complète) ; une ligne ou un complément ne rend que son id
    if (nt.tache_unique) erreur(t(nt.doublon ? 'developpement.ligne_deja' : 'developpement.ligne_ajoutee', { titre: nt.titre }), 'info'); // INV-UNIQUE-1 : la demande est une ligne
    if (nt.suggestion) { // INV-PLAFOND-3 : écart de nature, jamais bloquant pour l'utilisateur
      erreur(t('lignes.suggestion_nature', { nature: libelleNature(nt.suggestion.genre) }), 'info', { libelle: t('lignes.ranger'), fn: async () => {
        try { await post(`/taches/${encodeURIComponent(nt.id)}/ranger`, { groupe: nt.suggestion.groupe }); emit('recharger'); } catch (e) { erreur(e.message); }
      } });
    }
    // INV-URGENT-1 : même geste que « Marquer urgente » ; son échec est dit par lui, la tâche reste créée.
    if (v.urgente && !nt.tache_unique) await (await import('./urgences.js')).marquerUrgente(nt.id);
    emit('recharger');
    ouvrir(nt.id);
    return { id: nt.id, lancer: !v.garder && !corps.lancer, description: corps.description || '' };
  } catch (e) { erreur(e.message); return nt ? undefined : { reprise }; } // créée : rien à rejouer
}

// Correspondance forte au moment de créer : refus doux, « Créer quand même » ou « Compléter celle-ci ».
async function confirmerDoublon(corps, candidates) {
  let complete = null;
  const completer = async (c, bouton) => {
    try {
      await post(`/rapprochement/taches/${encodeURIComponent(c.id)}/completer`, { texte: [corps.titre, corps.description].filter(Boolean).join('\n\n'), titre: corps.titre });
      complete = c.id;
      bouton.closest('dialog').close();
    } catch (e) { erreur(e.message); }
  };
  const ok = await formulaire({
    titre: t('bandeau.doublon_titre'), texte: t('bandeau.doublon_texte'), valider: t('bandeau.creer_quand_meme'),
    corps: h('ul', { class: 'props proches', 'data-id': 'doublon' }, candidates.map((c) => carteProche(c, completer))),
  });
  if (complete) return { id: complete };
  if (!ok) return null;
  try { return await post('/taches', { ...corps, forcer: true }); } catch (e) {
    if (e.statut !== 409 || !e.corps?.rangement) throw e;
    return dialogueRangement(corps, e.corps.rangement);
  }
}
