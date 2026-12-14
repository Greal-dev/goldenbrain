// Rôle : alignement des dossiers sur l'arbre — pastille du bandeau, lecture des écarts, sélection.
// Frontières : API GET /alignement (au chargement et après chaque geste d'arbre) ; le panneau est dans alignment-panel.js,
// le plan et l'application dans alignement-plan.js, chargés au premier geste (INV-REACTIVITE-1).
import { tn } from './langues.js';
import { $ } from './dom.js';
import { on, erreur } from './store.js';
import { ouvert } from './interface.js';
import { api } from './api.js';
import { charger } from './paresseux.js';
import { deroulant } from './deroulant.js';

const choisis = new Set();
let ecarts = [], minuteur = 0, indisponible = false, der = null;

export async function rafraichirEcarts() {
  if (!ouvert('alignement')) { ecarts = []; dessiner(); return ecarts; } // INV-INTERFACE-1 : la route répondrait 409
  if (indisponible) return ecarts;
  try { ecarts = await api('/alignement'); } catch (e) { if (e.statut === 404 || e.statut === 501) indisponible = true; ecarts = []; }
  for (const c of [...choisis]) if (!ecarts.some((e) => e.conteneur === c && !e.conflit)) choisis.delete(c);
  dessiner();
  return ecarts;
}

function dessiner() {
  const b = $('#btn-align');
  b.hidden = !ecarts.length;
  $('#n-align').textContent = ecarts.length;
  $('#lib-align').textContent = tn('alignement.libelle', ecarts.length);
  der?.redessiner();
}

export function initAlignement() {
  der = deroulant({ bouton: $('#btn-align'), panneau: $('#panneau-align'), // INV-DEROULANT-1
    remplir: (c) => charger('alignment-panel').then((m) => m.fillAlignment(c, ecarts, choisis, () => der.fermer())).catch((e) => erreur(e.message)) });
  // Après chaque geste d'arbre (ou changement signalé par le serveur) ; regroupé pour ne pas multiplier les appels.
  let premiere = true; // INV-FROID-1 : la première lecture suit l'arbre sans attendre (600 ms de regroupement la repoussaient en fin de chargement)
  on('arbre', () => { clearTimeout(minuteur); minuteur = setTimeout(rafraichirEcarts, premiere ? 50 : 600); premiere = false; });
}
