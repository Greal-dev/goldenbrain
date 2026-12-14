// Rôle : chemin d'une note ou d'un dossier dans l'arbre (dossiers à lire, clés à déplier), chargé quand on en révèle un (INV-REACTIVITE-1).
// Frontières : appelé par arbre.js ; lit par `demander` (arbre-notes.js, cache partagé), ne dessine rien. INV-ARBRE-5.
import { S } from './store.js';
import { ouvert } from './interface.js';
import { demander, demanderCasquettes, lieux } from './arbre-notes.js';

// Charge, un à un, les dossiers qui mènent à `dossier` et rend les clés à déplier (celle du projet ou de la casquette porteuse comprise).
export async function chemineVers(dossier) {
  if (!ouvert('notes')) return null;
  if (S.arbre.some((n) => n.type === 'casquette')) await demanderCasquettes();
  const { conts, casq, places } = lieux();
  let ancre = '';
  for (const p of places) if ((dossier === p || dossier.startsWith(`${p}/`)) && p.length > ancre.length) ancre = p;
  const cles = [];
  let cleAncre = null;
  if (!ancre) cles.push('dossier:');
  else if (conts.has(ancre)) { cleAncre = `conteneur:${ancre}`; cles.push(cleAncre); }
  else { cleAncre = [...casq].find(([, f]) => f.chemin === ancre)[0]; cles.push(cleAncre, `dossier:${ancre}`); }
  const lire = [ancre];
  let acc = ancre;
  for (const seg of dossier.slice(ancre.length).split('/').filter(Boolean)) { acc = acc ? `${acc}/${seg}` : seg; cles.push(`dossier:${acc}`); lire.push(acc); }
  for (const c of lire) await demander(c);
  return { cles, ancre: cleAncre };
}
