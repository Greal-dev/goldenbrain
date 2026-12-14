// Rôle : présentation « Liste » du volet gauche (INV-ARBRE-6) — les tâches de l'arbre, à plat, sans casquettes ni dossiers :
// épinglées d'abord, puis la plus récente ; le projet de chaque tâche s'affiche en gris, son titre entier.
// Frontières : calcul pur sur l'arbre déjà filtré par arbre.js (S.arbre, aucune requête) ; les statuts se filtrent par le déroulant
// existant (filtres.js), jamais ici ; le choix Arbre / Liste reste dans le navigateur (lu et écrit par arbre.js). Module chargé à la demande : hors présentation Liste, il ne pèse pas sur le premier affichage (INV-REACTIVITE-1).
import { t } from './langues.js';
import { h, remplacer } from './dom.js';
import { S, ouvrir } from './store.js';
import { estEpingle } from './epingles.js';
import { badgeStatut } from './filtres.js';


// Le projet d'une tâche : le conteneur ou l'opération ou la casquette le plus proche ; une sous-tâche garde celui de sa tâche.
const PORTE_PROJET = new Set(['casquette', 'operation', 'conteneur']);
function aPlat(ns, projet, out) {
  for (const n of ns) {
    if (n.type === 'tache') out.push({ n, projet });
    aPlat(n.enfants || [], PORTE_PROJET.has(n.type) ? n.titre : projet, out);
  }
  return out;
}

// Épinglées d'abord, puis la date de la fiche la plus récente (`maj`, ISO : la comparaison de texte suffit) ; à égalité, l'ordre de l'arbre.
const ordre = (a, b) => Number(estEpingle(b.n.id)) - Number(estEpingle(a.n.id)) || (b.n.maj || '').localeCompare(a.n.maj || '');

function ligne({ n, projet }) {
  const courante = S.selection === n.id;
  return h('li', { class: courante ? 'liste-tache actif' : 'liste-tache' },
    h('button', { type: 'button', class: 'liste-lien', 'data-id': n.id, title: n.titre, 'aria-current': courante ? 'true' : null, onclick: () => ouvrir(n.id) },
      badgeStatut(n),
      estEpingle(n.id) ? h('span', { class: 'liste-epingle', title: t('liste.epinglee'), 'aria-label': t('liste.epinglee') }, '★') : null,
      h('span', { class: 'liste-titre' }, n.titre),
      projet ? h('span', { class: 'liste-projet' }, projet) : null));
}

// Remplace le contenu du volet par la liste ; `vide` est le message quand le filtre ne retient rien.
export function dessinerListe(cont, arbre, vide) {
  const taches = aPlat(arbre, '', []).sort(ordre);
  remplacer(cont, taches.length ? h('ul', { class: 'liste-taches' }, taches.map(ligne)) : h('p', { class: 'vide' }, vide));
}
