// Rôle : brouillon automatique du composeur d'une tâche (INV-BROUILLON-1).
// Frontières : enregistre et relit le texte par `/taches/{id}/brouillon` ; n'envoie rien à l'IA, n'écrit pas dans le fil ;
// l'appelant le vide quand le message part (`effacer`) et le garde si l'envoi échoue.
import { api } from './api.js';

const DELAI_MS = 600;

export function brouillon(ta, repere, ident) {
  const url = `/taches/${encodeURIComponent(ident)}/brouillon`;
  let minuteur = null, file = Promise.resolve(), dernier = '';
  const marquer = (oui) => { repere.hidden = !oui; };
  // Les écritures partent dans l'ordre : un « vide » d'envoi ne peut être dépassé par une frappe plus ancienne.
  const poser = (texte) => {
    dernier = texte;
    file = file.then(() => api(url, { methode: 'PUT', corps: { texte } })).then(() => { if (dernier === texte) marquer(!!texte.trim()); }, () => {});
    return file;
  };
  const vider = () => { // enregistre aussitôt ce qui attendait le délai (changement de tâche)
    if (minuteur === null) return file;
    clearTimeout(minuteur); minuteur = null;
    return poser(ta.value);
  };
  ta.addEventListener('input', () => {
    clearTimeout(minuteur);
    if (!ta.value.trim()) marquer(false);
    minuteur = setTimeout(() => { minuteur = null; poser(ta.value); }, DELAI_MS);
  });
  // Rechargement ou fermeture dans le délai : la page part, l'écriture doit suivre.
  addEventListener('pagehide', () => {
    if (minuteur === null || !ta.isConnected) return;
    fetch('/api' + url, { method: 'PUT', keepalive: true, headers: { 'X-Orchestrateur': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ texte: ta.value }) }).catch(() => {});
  });
  api(url).then((b) => {
    if (!b?.texte || ta.value) return; // l'utilisateur a déjà tapé : sa frappe prime
    dernier = ta.value = b.texte;
    ta.setSelectionRange(b.texte.length, b.texte.length);
    marquer(true);
  }).catch(() => {});
  return {
    vider,
    effacer() { clearTimeout(minuteur); minuteur = null; marquer(false); return poser(''); },
  };
}
