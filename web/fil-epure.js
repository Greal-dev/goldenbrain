// Rôle : épuration d'affichage du fil d'une tâche — erreurs résolues retirées, échecs identiques et échos fusionnés.
// Frontières : fonction pure sur la liste de messages du serveur (aucun DOM, aucun appel API) ; ne réécrit ni le transcript ni le journal.
// INV-FIL-2 : seul point de cette épuration ; idempotente, car detail.js l'applique au fil entier avant de le couper en deux rendus.

// Texte comparable : tout mot qui porte un chiffre (heure, durée « 3h9m45s », identifiant) devient « # », espaces repliés.
const normaliser = (s) => String(s || '').replace(/\S*\d\S*/g, '#').replace(/\s+/g, ' ').trim().toLowerCase();
const espaces = (s) => String(s || '').replace(/\s+/g, ' ').trim();
const echec = (m) => m.role === 'systeme' && (m.genre || 'echec') === 'echec';
const texteAgent = (m) => m.role === 'assistant' && !!m.texte?.trim();

function fusionnable(a, b) {
  if (a.role !== b.role || (a.genre || '') !== (b.genre || '') || !!a.etape !== !!b.etape) return false;
  if (echec(a)) return normaliser(a.texte) === normaliser(b.texte);
  const t = espaces(a.texte);
  return !!t && t === espaces(b.texte) && !(a.outils || []).length && !(b.outils || []).length;
}
const fondre = (a, b) => (echec(a)
  ? { ...b, n: (a.n || 1) + (b.n || 1) } // l'alerte porte l'heure et le motif du dernier échec
  : { ...a, n: (a.n || 1) + (b.n || 1), suite: b.suite || a.suite, dernier: a.dernier || b.dernier });

export function epurerFil(msgs) {
  // INV-EXEC-8 : un échec est résolu dès qu'un message de l'agent, avec du texte, le suit ; il quitte le fil (il reste au journal et aux Incidents).
  const gardes = [];
  let reprise = false;
  for (let k = msgs.length - 1; k >= 0; k--) {
    if (texteAgent(msgs[k])) reprise = true;
    if (!(reprise && echec(msgs[k]))) gardes.push(msgs[k]);
  }
  gardes.reverse();
  const res = [];
  for (const m of gardes) {
    // Précédent comparable : le dernier message ; pour un échec, les étapes masquées intercalées (relances de GoldenBrain) sont transparentes.
    let i = res.length - 1;
    if (echec(m)) while (i >= 0 && res[i].etape && !echec(res[i])) i--;
    if (i >= 0 && fusionnable(res[i], m)) { const [a] = res.splice(i, 1); res.push(fondre(a, m)); } else res.push(m);
  }
  return res;
}
