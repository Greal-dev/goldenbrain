// Rôle : aperçus déroulants de la barre haute (INV-DEROULANT-1) — « Aujourd'hui », « Décisions », les trois pastilles de « À moi » (à valider,
// questions, à faire par vous ; INV-MAIN-4), « En cours » : cinq lignes au plus (dix pour « À valider », qui se valide en lot) et « Tout voir » vers la page pleine ; pastille « Infos » qui déroule les bandeaux d'information (poste réservé, mise à jour,
// réseau), une alerte qui exige un geste restant, elle, dans la pile des bandeaux (bandeaux.js).
// Frontières : le contenu des panneaux et la validation en lot sont dans preview-panels.js ; les bandeaux d'information
// sont dessinés par leurs modules (bandeau.js, version.js, maj-auto.js), ce module ne fait que les compter.
import { t } from './langues.js';
import { $ } from './dom.js';
import { S, on, emit, ouvrirVue, erreur } from './store.js';
import { charger } from './paresseux.js';
import { deroulant } from './deroulant.js';

// INV-REACTIVITE-1 : le contenu d'un panneau (preview-panels.js) arrive juste après l'arbre.
const fill = (fn, ...args) => charger('preview-panels').then((m) => m[fn](...args)).catch((e) => erreur(e.message));

// Infos : compteur des bandeaux d'information visibles ; « alerte » si l'un demande un geste (réseau perdu, serveur à redémarrer).
function compterInfos(d) {
  const vus = [...$('#panneau-etat').querySelectorAll(':scope > [role="status"]')].filter((el) => !el.hidden);
  const b = $('#btn-etat');
  b.hidden = !vus.length;
  $('#n-etat').textContent = String(vus.length);
  b.classList.toggle('alerte', vus.some((el) => ['reseau-perdu', 'maj-serveur'].includes(el.id)));
  if (!vus.length) d.fermer(); // plus rien à dire : un panneau vide, même épinglé, ne reste pas ouvert
}

export function initApercus() {
  const tv = t('apercus.tout_voir');
  const auj = deroulant({ bouton: $('#btn-aujourdhui'), panneau: $('#panneau-aujourdhui'), titre: t('apercus.aujourdhui'),
    toutVoir: { libelle: tv, agir: () => ouvrirVue('aujourdhui') },
    remplir: (c) => fill('fillToday', c, auj) });
  const dec = deroulant({ bouton: $('#btn-decisions'), panneau: $('#panneau-decisions'), titre: t('apercus.decisions'),
    toutVoir: { libelle: tv, agir: () => ouvrirVue('decisions') },
    remplir: (c) => fill('fillDecisions', c, dec) });
  const filtrer = { libelle: t('apercus.filtrer_arbre'), agir: () => { S.filtreAMoi = true; emit('filtre'); } };
  const moi = {}; // INV-MAIN-4 : trois pastilles, chacune sa liste, la plus ancienne d'abord
  for (const [cle, bouton, panneau, titre, vide] of [['valider', '#btn-avalider', '#panneau-avalider', 'apercus.a_valider', 'apercus.rien_a_valider'],
    ['question', '#btn-questions', '#panneau-questions', 'apercus.questions', 'apercus.rien_questions'], ['faire', '#btn-afaire', '#panneau-afaire', 'apercus.a_faire', 'apercus.rien_a_faire']]) {
    const d = moi[cle] = deroulant({ bouton: $(bouton), panneau: $(panneau), titre: t(titre), toutVoir: filtrer,
      remplir: (c) => fill('fillMine', c, d, cle, vide) });
  }
  const trav = deroulant({ bouton: $('#btn-travaux'), panneau: $('#panneau-travaux'), titre: t('apercus.en_cours'),
    toutVoir: { libelle: tv, agir: () => ouvrirVue('travaux') },
    remplir: (c) => fill('fillRunning', c) });
  on('etat', () => { trav.redessiner(); for (const d of Object.values(moi)) d.redessiner(); });
  on('arbre', () => { for (const d of Object.values(moi)) d.redessiner(); });
  const infos = deroulant({ bouton: $('#btn-etat'), panneau: $('#panneau-etat'), titre: t('apercus.infos'), garder: true });
  new MutationObserver(() => compterInfos(infos)).observe($('#panneau-etat'), { subtree: true, attributes: true, attributeFilter: ['hidden'] });
  compterInfos(infos);
}
