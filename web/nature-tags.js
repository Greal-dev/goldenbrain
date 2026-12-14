// Rôle : nature d'une tâche et compteur de lignes, tels que l'arbre et les filtres les montrent — la part de lignes.js du premier affichage.
// Frontières : lit `genre` et `lignes` des nœuds ; ne calcule jamais la nature (le serveur la porte : rangement.py, INV-NATURE-1).
// Carte des lignes, sélecteur et dialogue de rangement restent dans lignes.js, chargé au premier geste (INV-REACTIVITE-1).
import { t } from './langues.js';
import { h } from './dom.js';

export const NATURES = ['developpement', 'operation', 'pilotage'];
export const libelleNature = (g) => (g ? t(`lignes.nature_${g}`) : t('lignes.nature_aucune'));

// Repère de l'arbre : pastille courte par nature, et compteur de lignes cochées.
export const pastilleNature = (n) => (n.genre
  ? h('span', { class: `nature nat-${n.genre}`, title: libelleNature(n.genre), 'data-nature': n.genre }, t(`lignes.court_${n.genre}`)) : null);
export const compteLignes = (n) => (n.lignes?.[1]
  ? h('span', { class: 'compte-lignes', title: t('lignes.compte_titre', { faites: n.lignes[0], total: n.lignes[1] }) }, `☑ ${n.lignes[0]}/${n.lignes[1]}`) : null);

// INV-CASES-1 : « 2/4 » sans repère, pour ne pas se confondre avec les lignes (« ☑ ») ; rien sans case.
export const boxCount = (n) => (n.boxes?.[1]
  ? h('span', { class: `compte-lignes box-tally${n.boxes[0] < n.boxes[1] ? ' open-left' : ''}`, title: t('cases.compte', { faites: n.boxes[0], total: n.boxes[1] }) }, `${n.boxes[0]}/${n.boxes[1]}`) : null);

// INV-INTEG-1 : branche d'une tâche terminée toujours pas intégrée ; le serveur décide (n.integration_retard).
export const pastilleRetard = (n) => n.integration_retard ? h('span', { class: 'pastille-retard', 'data-id': 'integration-retard',
  title: t('integration.pastille_titre', { branche: n.integration_retard.branche, heures: n.integration_retard.heures }) },
  t('integration.pastille', { heures: n.integration_retard.heures })) : null;
