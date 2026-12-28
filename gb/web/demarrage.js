// Choix de la coquille : volets au-dessus de 928 px, application mobile en dessous.
import { store } from './core.js';

const PASSAGE = 'gb0.passage';
const etroit = matchMedia('(max-width: 927px)');

// Interface de bureau choisie dans les paramètres : la nouvelle a sa propre page. Le téléphone garde celle-ci.
const nouvelle = () => { try { return localStorage.getItem('gb0.interface') === 'nouvelle'; } catch { return false; } };
const ailleurs = !etroit.matches && nouvelle();

// Les saisies en cours passent d'une coquille à l'autre.
if (!ailleurs) try {
  for (const [cle, valeur] of JSON.parse(sessionStorage.getItem(PASSAGE)) || []) store.drafts.set(cle, valeur);
  sessionStorage.removeItem(PASSAGE);
} catch { /* rien à reprendre */ }

// La conversation d'une tâche n'a pas d'adresse propre sur le bureau : elle accompagne la fiche.
if (!etroit.matches) {
  const m = /^#\/discuter\/(.*)$/.exec(location.hash);
  if (m) history.replaceState(null, '', '#/tache/' + m[1]);
  else if (/^#\/(a-traiter|fichiers|reglages|partage)\b/.test(location.hash)) history.replaceState(null, '', '#/');
}

const changer = () => {
  if (document.documentElement.dataset.dictee) return; // un enregistrement ne se coupe pas
  try { sessionStorage.setItem(PASSAGE, JSON.stringify([...store.drafts])); } catch { /* saisie trop longue */ }
  location.reload(); // l'avertissement de modifications non enregistrées peut s'y opposer
};
etroit.addEventListener('change', changer);

if (ailleurs) location.replace('/nouvelle.html' + location.hash);
else await import(etroit.matches ? './mobile.js' : './app.js');
