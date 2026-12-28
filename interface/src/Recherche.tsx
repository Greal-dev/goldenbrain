import { useEffect, useState } from 'react'
import { Command } from 'cmdk'
import { FileText } from 'lucide-react'
import { aller, api, nomCourt, q as param, route, toast, type Tache } from './donnees'
import { Pastille } from './taches'
import { VUES, type Vue } from './Exploration'

export interface Commande { nom: string; touche?: string; faire: () => void }
const plat = (s: string) => s.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
const ligne = 'flex h-11 cursor-pointer items-center gap-3 rounded-lg px-3 data-[selected=true]:bg-action-doux'
export default function Recherche({ ouvert, fermer, voir, commandes = [] }: { ouvert: boolean; fermer: () => void; voir?: (v: Vue) => void; commandes?: Commande[] }) {
  const [q, setQ] = useState(''), [r, setR] = useState<{ q: string; taches: Tache[]; notes: { chemin: string; titre: string }[] } | null>(null), brut = q.trim(), seules = brut.startsWith('>'), mots = plat(brut.replace(/^>/, '')).split(/\s+/).filter(Boolean), texte = seules ? '' : brut
  const choix = commandes.filter((c) => mots.every((m) => plat(c.nom).includes(m)))
  useEffect(() => {
    if (!texte) { setR(null); return }
    let vivant = true
    const m = setTimeout(() => api('GET', '/recherche' + param({ q: texte })).then((d) => { if (vivant) setR({ ...d, q: texte }) }, (e) => { if (vivant) toast(e.message, true) }), 160)
    return () => { vivant = false; clearTimeout(m) }
  }, [texte])
  const vers = (hash: string) => { fermer(); aller(hash) }, vues = seules || !voir ? [] : VUES.filter((v) => v.nom.toLowerCase().includes(texte.toLowerCase()))
  return <Command.Dialog open={ouvert} onOpenChange={(o) => { if (!o) fermer() }} shouldFilter={false} label="Rechercher" overlayClassName="fixed inset-0 z-40 bg-black/35" contentClassName="fixed left-1/2 top-[10vh] z-50 w-[min(660px,94vw)] -translate-x-1/2 overflow-hidden rounded-xl border border-trait bg-fond shadow-2xl">
    <Command.Input value={q} onValueChange={setQ} placeholder={commandes.length ? 'Chercher une tâche ou une note, ou > pour une commande' : 'Chercher une tâche ou une note…'} className="h-13 w-full border-b border-trait bg-transparent px-4 text-base outline-none placeholder:text-encre-3" />
    <Command.List className="max-h-[56vh] overflow-y-auto p-1.5">
      {r?.taches.map((t) => <Command.Item key={t.id} value={'t:' + t.id} onSelect={() => vers(route('tache', t.id))} className={ligne}><Pastille statut={t.statut} groupe={t.groupe} active={t.active} /><span className="min-w-0 flex-1 truncate" title={t.titre}>{nomCourt(t)}</span><span className="max-w-[40%] truncate text-xs text-encre-2">{t.niveau || 'racine'}</span></Command.Item>)}
      {r?.notes.map((n) => <Command.Item key={n.chemin} value={'n:' + n.chemin} onSelect={() => vers(route('note', n.chemin))} className={ligne}><FileText className="size-4 shrink-0 text-encre-3" /><span className="min-w-0 flex-1 truncate">{n.titre}</span><span className="max-w-[40%] truncate text-xs text-encre-2">{n.chemin}</span></Command.Item>)}
      {(!r || !texte) && vues.map(({ id, nom, Icone }) => <Command.Item key={id} value={'v:' + id} onSelect={() => { fermer(); voir!(id) }} className={ligne}><Icone className="size-4 text-encre-2" />{nom}</Command.Item>)}
      {choix.map((c) => <Command.Item key={c.nom} value={'c:' + c.nom} onSelect={() => { fermer(); c.faire() }} className={ligne}><span className="text-encre-3">&gt;</span><span className="min-w-0 flex-1 truncate">{c.nom}</span>{c.touche && <kbd className="rounded border border-trait px-1.5 font-mono text-[11px] text-encre-2">{c.touche}</kbd>}</Command.Item>)}
      {texte && r?.q === texte && !r.taches.length && !r.notes.length && !choix.length && <p className="p-4 text-encre-2">Aucun résultat pour « {texte} ».</p>}</Command.List></Command.Dialog>
}
