// La conversation : moteur partagé avec l'ancienne interface et le téléphone, posé dans un cadre React.
import { useEffect, useRef } from 'react'
import { Conversation } from '../../gb/web/detail.js'
import { rafraichir, releves, useEtat, useLecture, type Fichier } from './donnees'
import { BoutonsTri } from './Exploration'

/** Fichiers protégés touchés, puis fichiers créés à trier. */
export function Fichiers({ finis, crees, qui }: { finis: Fichier[]; crees: Fichier[]; qui: Record<string, string> }) {
  const proteges = finis.filter((f) => f.protege && f.etat !== 'cree'), attente = crees.filter((f) => f.etat === 'cree' && f.tri === 'attente')
  if (!proteges.length && !attente.length) return null
  return <div className="space-y-2">
    {proteges.length > 0 && <div role="alert" className="rounded-lg bg-danger-doux p-3"><strong className="font-semibold text-danger">{proteges.length > 1 ? 'Des fichiers protégés ont été touchés' : 'Un fichier protégé a été touché'}</strong>
      {proteges.map((f) => <p key={f.chemin} className="break-all"><code className="font-mono text-xs">{f.chemin}</code> {f.etat === 'supprime' ? 'supprimé' : 'modifié'}</p>)}</div>}
    {attente.length > 0 && <div className="rounded-lg bg-or-doux p-3 text-or-encre"><strong className="font-semibold">Fichiers créés à trier ({attente.length})</strong>
      {attente.map((f) => <div key={f.chemin} className="mt-1.5 flex items-center gap-2"><code className="min-w-0 flex-1 break-all font-mono text-xs">{f.chemin}{f.ephemere && ' (éphémère)'}</code><BoutonsTri corps={{ ...qui, chemin: f.chemin }} /></div>)}</div>}</div>
}

export const conversation: { courante: any } = { courante: null }
export function Discussion({ cible }: { cible: string }) {
  const etat = useEtat(), hote = useRef<HTMLDivElement>(null), fil = useRef<HTMLDivElement>(null), corps = useRef<HTMLDivElement>(null), pied = useRef<HTMLDivElement>(null), conv = useRef<any>(null)
  const niveau = cible.startsWith('d:'), jour = useLecture<{ a_trier: (Fichier & { cible: string })[] }>(niveau && etat?.a_trier ? '/aujourdhui' : null).donnee, finis = releves.use()[cible] ?? []
  useEffect(() => {
    const c: any = new Conversation(cible, {
      scroller: fil.current, host: hote.current, onState: () => {}, onEnd: () => rafraichir(),
      onFiles: () => { if (conv.current?.ended && JSON.stringify(releves.lire()[cible] ?? []) !== JSON.stringify(conv.current.ended)) releves.poser({ ...releves.lire(), [cible]: conv.current.ended }) },
    })
    conv.current = conversation.courante = c
    c.stick = true
    corps.current!.replaceChildren(c.el)
    pied.current!.replaceChildren(c.composer)
    // Onglet masqué : la connexion se ferme, plusieurs onglets restent utilisables.
    const vue = () => (document.hidden ? c.pause() : c.resume())
    document.addEventListener('visibilitychange', vue)
    return () => { document.removeEventListener('visibilitychange', vue); c.destroy(); conv.current = null; if (conversation.courante === c) conversation.courante = null }
  }, [cible])
  useEffect(() => { if (!etat || !conv.current) return; conv.current.setActive(etat.actives.includes(cible)); conv.current.refreshState() }, [etat, cible])
  return <div className="flex h-full min-h-0 flex-1 flex-col"><div ref={hote} className="shrink-0" />
    <div ref={fil} data-fil className="min-h-0 flex-1 overflow-y-auto px-5 py-4"><div ref={corps} className="max-w-[80ch]" />
      {niveau && <div className="mt-4"><Fichiers finis={finis} crees={(jour?.a_trier ?? []).filter((f) => f.cible === cible).map((f) => ({ ...f, etat: 'cree', tri: 'attente' }))} qui={{ cible }} /></div>}</div>
    <div ref={pied} className="shrink-0" /></div>
}
