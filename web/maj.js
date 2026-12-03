// Rôle : bandeau « Une mise à jour est disponible » (branche de diffusion en avance sur le dépôt local), son « Quoi de neuf » et geste « Mettre à jour ».
// Copie modifiée (INV-MAJ-6) : le bandeau le dit et « Mettre à jour à vos risques » demande confirmation (sauvegarde, puis fusion).
// Frontières : GET/POST /mise-a-jour ; le redémarrage et l'attente du retour sont ceux de version.js. INV-MAJ-1, INV-MAJ-6, INV-MAJ-7, INV-NOUV-1 (docs/ARCHITECTURE.md).
import { h, $, remplacer } from './dom.js';
import { erreur } from './store.js';
import { api, post } from './api.js';
import { attendreRetour } from './version.js';
import { t, tn } from './langues.js';

const RECONTROLE_MS = 30 * 60 * 1000; // le serveur ne contacte le dépôt distant qu'une fois par heure
let zone, bouton, dernier;

function dessiner(e) {
  const dispo = e?.depot && e.retard > 0;
  zone.hidden = !dispo;
  if (!dispo) return;
  dernier = e;
  const modifiee = e.modifiee && !e.bascule;
  bouton.textContent = modifiee ? t('maj.mettre_risques') : t('maj.mettre');
  const n = e.retard;
  // INV-MAJ-4 : le canal a changé dans les Réglages ; « Mettre à jour » rejoint sa branche.
  const lieu = { distant: e.distant, branche: e.branche };
  const texte = e.bascule ? (e.canal === 'beta' ? t('maj.bascule_beta', lieu) : t('maj.bascule_stable', lieu)) : tn('maj.retard', n, lieu);
  // INV-MAJ-7 : copie qui suit un autre dépôt que la source : le remède (`distant`) est dit, pas seulement « modifiée ».
  const avis = modifiee ? h('span', { class: 'maj-modifiee' }, t('maj.modifiee', modifications(e)), e.autre_depot ? t('maj.autre_depot', { distant: e.autre_depot }) : null) : null;
  remplacer(zone, h('span', { class: 'maj-t' }, h('b', null, t('maj.disponible')), texte, avis, quoiDeNeuf(e.nouveautes)), bouton);
}

// INV-MAJ-6 : ce que la copie porte en propre, en nombre de modifications enregistrées et de fichiers modifiés.
function modifications(e) {
  return { commits: tn('maj.commits', e.avance || 0), fichiers: tn('maj.fichiers', e.modifies?.length || 0) };
}

// « Quoi de neuf » : les nouveautés de la version en attente, tirées du journal CHANGELOG.md (INV-NOUV-1).
function quoiDeNeuf(sections) {
  if (!sections?.length) return null;
  return h('details', { class: 'maj-neuf' }, h('summary', null, t('maj.quoi_de_neuf')),
    ...sections.map(s => h('div', null, s.version ? h('b', null, t('maj.version', { version: s.version })) : null,
      h('ul', null, ...s.entrees.map(entree => h('li', null, entree))))));
}

async function controler() {
  try { dessiner(await api('/mise-a-jour')); } catch { /* hors ligne ou serveur ancien : pas de bandeau */ }
}

async function mettre() {
  const risque = Boolean(dernier?.modifiee && !dernier.bascule);
  if (risque && !confirm(t('maj.risques_confirmer', modifications(dernier)))) return;
  bouton.disabled = true;
  const avant = (await api('/etat').catch(() => null))?.version?.demarree;
  try {
    const r = await post('/mise-a-jour', risque ? { risque: true } : {});
    if (!r.redemarre) { zone.hidden = true; return; }
  } catch (e) {
    bouton.disabled = false;
    erreur(e.statut === 404 ? t('maj.trop_ancien') : e.message);
    return;
  }
  await attendreRetour(avant);
}

export function initMaj() {
  zone = $('#maj-dispo');
  bouton = h('button', { type: 'button', class: 'btn petit primaire', onclick: mettre }, t('maj.mettre'));
  controler();
  setInterval(controler, RECONTROLE_MS);
}
