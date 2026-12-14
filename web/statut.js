// Rôle : choix du statut d'une tâche — une seule liste de choix (détail : <select> ; arbre et cascade : menu sur la pastille),
// une seule écriture (POST /taches/<id>/statut, la route du détail) ; menu et annulation : status-menu.js, chargé au premier geste (INV-REACTIVITE-1).
// Frontières : n'écrit rien d'autre.
import { h, ORDRE_STATUTS, libelleStatut, cleHuit } from './dom.js';
import { post } from './api.js';
import { erreur } from './store.js';
import { charger } from './paresseux.js';
import { t } from './langues.js';

const enc = encodeURIComponent;
export const INFO_VERROU = t('statut.verrou_info');

// Transitions proposées en premier à l'humain, selon le statut courant ; les autres restent atteignables (« Autres statuts »).
const SUITES = {
  'a-faire': ['en-cours', 'annule'], 'en-cours': ['en-attente', 'pause', 'bloque', 'termine', 'annule'], pause: ['en-cours', 'annule'],
  'en-attente': ['en-cours', 'termine', 'bloque', 'annule'], bloque: ['en-cours', 'en-attente', 'annule'],
  termine: ['valide', 'en-cours', 'en-attente'], valide: ['en-cours'], annule: ['a-faire', 'en-cours'],
};
const suites = (g) => SUITES[g] || [];

// Choix offerts pour un statut courant : le statut lui-même, les transitions courantes, puis les autres (même ordre partout).
export function groupesStatut(g) { // g : clé huit (cleHuit)
  const sug = suites(g);
  return [{ titre: null, statuts: [g] }, { titre: t('statut.transitions'), statuts: sug },
    { titre: t('statut.autres'), statuts: ORDRE_STATUTS.filter((s) => s !== g && !sug.includes(s)) }].filter((x) => x.statuts.length);
}

export const ecrireStatut = (id, statut) => post(`/taches/${enc(id)}/statut`, { statut });

// Rend une pastille d'arbre ou de cascade cliquable : bouton focalisable ; clic, Entrée ou Espace ouvre le menu sans sélectionner la ligne.
export function rendreChangeable(el, n) {
  const verrou = !!n.statut_verrouille;
  el.classList.add('st-chg');
  el.setAttribute('role', 'button');
  el.tabIndex = 0;
  el.setAttribute('aria-haspopup', 'menu');
  el.setAttribute('aria-label', t('statut.aria', { statut: libelleStatut(cleHuit(n)), titre: n.titre }));
  if (verrou) { el.setAttribute('aria-disabled', 'true'); el.title = INFO_VERROU; } else el.title = el.title ? `${t('statut.changer')}\n${el.title}` : t('statut.changer'); // garde « à qui la main » (INV-MAIN-1) que badgeStatut a posé en infobulle
  const agir = () => { if (!verrou) charger('status-menu').then((m) => m.toggleMenu(n, el)).catch((e) => erreur(e.message)); };
  el.addEventListener('click', (e) => { e.stopPropagation(); agir(); });
  el.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown') { e.preventDefault(); e.stopPropagation(); agir(); }
  });
  el.addEventListener('dragstart', (e) => e.preventDefault());
  return el;
}
