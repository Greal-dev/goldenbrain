// Ce que la création partage avec le reste : demande d'ouverture, choix du niveau.
import { signal, useEtat, useLecture, type NoeudArbre } from './donnees'

export type Genre = 'tache' | 'note' | 'lien' | 'routine' | 'projet'
export const creation = signal<{ genre: Genre; niveau: string } | null>(null)
export const aEcrire = signal<string | null>(null) // note créée vide : elle s'ouvre prête à écrire
/** `racine` : une note ou un projet s'y rangent, une tâche non quand un niveau de capture existe. */
export function OptionsNiveaux({ choisi, racine }: { choisi: string; racine?: boolean }) {
  const etat = useEtat(), arbre = useLecture<NoeudArbre>('/arbre').donnee, capture = racine ? '' : etat?.capture ?? '', l: { v: string; nom: string }[] = []
  const voir = (n: NoeudArbre, p: number) => {
    if (p || !capture) l.push({ v: n.chemin, nom: '\u00a0\u00a0\u00a0'.repeat(capture ? Math.max(p - 1, 0) : p) + (capture && n.chemin === capture ? `${n.nom} (projet à choisir plus tard)` : p ? n.nom : racine ? 'À la racine' : `${n.nom} (direction générale)`) })
    n.enfants?.forEach((x) => voir(x, p + 1))
  }
  if (arbre) voir(arbre, 0)
  if (capture && !l.some((o) => o.v === capture)) l.unshift({ v: capture, nom: `${capture} (projet à choisir plus tard)` })
  if (!l.some((o) => o.v === choisi)) l.unshift({ v: choisi, nom: choisi || 'À la racine' })
  return <>{l.map((o) => <option key={o.v} value={o.v}>{o.nom}</option>)}</>
}
