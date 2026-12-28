import { aller, api, enc, gardeCourante, rafraichir, route, toast, type Doc, type Tache } from './donnees'
import { confirmer } from './composants'

export interface Lieu { genre: string; nom: string; chemin?: string }
export interface Deplacable extends Lieu { href?: string; t?: Tache; doc?: Doc }
// ---------- Déplacer, avec retour en arrière ----------
const RANGE = { tache: 'Tâche rangée', note: 'Note rangée', doc: 'Document rangé' } as Record<string, string>
async function envoyer(corps: Record<string, unknown>): Promise<any> {
  toast('Déplacement…', false, null, 90000)
  try { return await api('POST', '/deplacement', corps) }
  catch (e: any) {
    if (e.status !== 428 || corps.confirmer) { toast(e.message, true); return null }
    if (await confirmer('Déplacer quand même ?', 'Déplacer', e.message)) return envoyer({ ...corps, confirmer: true })
    toast('Déplacement abandonné')
    return null
  }
}
export async function deplacer(n: Deplacable, cible: Lieu) {
  if (gardeCourante()?.modifie() && location.hash === n.href) { toast('Enregistrez d’abord vos modifications.', true); return }
  const source = n.doc?.source ?? 'cerveau', adresse = (r: any) => (n.genre === 'tache' ? route('tache', r.id) : n.genre === 'note' ? route('note', r.chemin) : `#/doc/${encodeURIComponent(r.source)}/${enc(r.chemin)}`)
  const suit = (avant: string, apres: string) => { if (location.hash === avant) aller(apres); rafraichir() }
  const r = await envoyer({ ...(n.genre === 'tache' ? { id: n.t!.id } : { chemin: n.chemin, source }), ...(cible.genre === 'dossier' && n.doc ? { dossier: cible.chemin } : { niveau: cible.chemin }) })
  if (!r) return
  const apres = adresse(r)
  suit(n.href!, apres)
  toast(`${RANGE[n.genre]} dans ${cible.nom}${r.liens ? `, ${r.liens} lien${r.liens > 1 ? 's' : ''} mis à jour` : ''}`, false, { label: 'Annuler', run: async () => {
    const u = await envoyer(n.genre === 'tache' ? { id: r.id, niveau: r.origine } : { chemin: r.chemin, source: r.source, dossier: r.origine, vers: source })
    if (u) { suit(apres, adresse(u)); toast('Remis à sa place') }
  } })
}

