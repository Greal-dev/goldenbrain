// Modifier un fichier texte : chargement, conflit d'écriture, donnée protégée, saisie jamais perdue sans confirmation.
import { useContext, Suspense, lazy, useEffect, useRef, useState } from 'react'
import { api, Panneau, poserGarde, q, store, tenter, toast } from './donnees'
import { Attente, Bouton, Echec, confirmer } from './composants'
const Editeur = lazy(() => import('./Editeur'))

interface Version { texte: string; mtime: string }
interface Porte { charger: () => Promise<Version>; ecrire: (texte: string, mtime: string) => Promise<boolean> }
export const porteNote = (chemin: string): Porte => ({
  charger: async () => { const n = await api('GET', '/note' + q({ chemin })); return { texte: n.contenu || '', mtime: n.mtime } },
  ecrire: async (contenu, mtime) => { await api('PUT', '/note', { chemin, contenu, mtime }); return true },
})
/** Écriture avec confirmation des données protégées (428). */
export async function ecrireDocument(route: string, corps: Record<string, unknown>): Promise<boolean> {
  try { await api('PUT', route, corps); return true }
  catch (e: any) {
    if (e.status !== 428) throw e
    if (!await confirmer('Enregistrer dans un fichier protégé ?', 'Enregistrer', 'Ce fichier est une donnée protégée.')) return false
    await api('PUT', route, { ...corps, confirmer: true })
    return true
  }
}
export const porteTexte = (chemin: string, source: string): Porte => ({
  charger: async () => {
    const f = await api('GET', '/texte' + q({ chemin, source }))
    if (f.tronque) throw new Error('Fichier trop long : modifiez-le dans un éditeur.')
    return f
  },
  ecrire: (texte, mtime) => ecrireDocument('/texte', { chemin, source, texte, mtime }),
})

export function Edition({ cle, porte, ext, plie = true, nom, fermer }: { cle: string; porte: Porte; ext: string; plie?: boolean; nom: string; fermer: (enregistre: boolean) => void }) {
  const [v, setV] = useState<Version & { depart: string; crlf: boolean } | null>(null), [err, setErr] = useState(''), [sale, setSale] = useState(false)
  const [conflit, setConflit] = useState<'' | 'signale' | { texte: string }>(''), occupe = useRef(false), valeur = useRef('')
  const lire = async () => {
    setErr('')
    try {
      const n = await porte.charger(), crlf = n.texte.includes('\r\n'), base = n.texte.replace(/\r\n/g, '\n'), garde = store.drafts.get(cle) as { texte: string; base: string; mtime: string } | undefined
      valeur.current = garde?.texte ?? base
      setSale(valeur.current !== base)
      setV({ texte: garde?.base ?? base, mtime: garde && garde.base !== base ? garde.mtime : n.mtime, depart: valeur.current, crlf })
    } catch (e: any) { setErr(e.message) }
  }
  useEffect(() => { lire() }, []) // eslint-disable-line
  const finir = (ok: boolean) => { store.drafts.delete(cle); fermer(ok) }
  const enregistrer = async () => {
    if (!v || occupe.current) return
    if (valeur.current === v.texte) { finir(false); return }
    occupe.current = true
    const envoye = valeur.current
    try {
      if (await porte.ecrire(v.crlf ? envoye.replace(/\n/g, '\r\n') : envoye, v.mtime)) { toast('Enregistré'); finir(true) }
    } catch (e: any) { if (e.status === 409) setConflit('signale'); else if (!e.muet) toast(e.message, true, { label: 'Réessayer', run: () => refs.current.enregistrer() }) }
    finally { occupe.current = false }
  }
  const refs = useRef({ enregistrer, v }); refs.current = { enregistrer, v }
  const panneau = useContext(Panneau)
  useEffect(() => poserGarde({ panneau, modifie: () => !!refs.current.v && valeur.current !== refs.current.v.texte, enregistrer: () => refs.current.enregistrer(), abandonner: () => store.drafts.delete(cle) }), [cle])
  const annuler = async () => { if (!sale || await confirmer('Abandonner vos modifications ?', 'Abandonner', undefined, true)) finir(false) }
  const comparer = () => tenter(async () => {
    const n = await porte.charger(), base = n.texte.replace(/\r\n/g, '\n')
    setV({ ...v!, texte: base, mtime: n.mtime }); setSale(valeur.current !== base); setConflit({ texte: base })
  })
  if (err) return <div><Echec message={err} reessayer={lire} /><Bouton className="ml-3" onClick={() => fermer(false)}>Fermer</Bouton></div>
  if (!v) return <Attente />
  return <div className="flex min-h-0 flex-1 flex-col">
    {conflit && <div role="alert" className="mx-5 mt-3 rounded-lg bg-or-doux p-3 text-or-encre">
      <p className="font-semibold">{conflit === 'signale' ? 'Le fichier a été modifié entre-temps.' : 'Version actuelle chargée.'}</p>
      <p className="mb-2">{conflit === 'signale' ? 'Votre saisie est conservée. Chargez la version actuelle pour comparer avant d’enregistrer.' : 'Reportez ce qui vous manque : « Enregistrer » remplacera cette version par votre saisie.'}</p>
      {conflit === 'signale' ? <Bouton onClick={comparer}>Charger la version actuelle</Bouton> : <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-fond p-2 font-mono text-xs text-encre">{conflit.texte}</pre>}</div>}
    <div className="min-h-0 flex-1 overflow-hidden"><Suspense fallback={<Attente />}>
      <Editeur texte={v.depart} ext={ext} plie={plie} nom={nom} onSave={enregistrer} onChange={(s) => { valeur.current = s; const m = s !== v.texte; if (m !== sale) setSale(m); if (m) store.drafts.set(cle, { texte: s, base: v.texte, mtime: v.mtime }); else store.drafts.delete(cle) }} /></Suspense></div>
    <footer className="flex shrink-0 items-center gap-2 border-t border-trait px-5 py-2.5"><Bouton genre="plein" disabled={!sale} onClick={enregistrer}>Enregistrer</Bouton><Bouton genre="nu" onClick={annuler}>Annuler</Bouton>
      <span role="status" className="text-xs text-encre-2">{sale ? 'Modifications non enregistrées' : 'Ctrl+S enregistre, Ctrl+F cherche'}</span></footer></div>
}
