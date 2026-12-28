// Arborescence : niveaux, tâches et sous-tâches, notes, documents ; lus à l'ouverture, déplaçables.
import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { Tree, type NodeApi, type NodeRendererProps, type TreeApi } from 'react-arborist'
import { ChevronRight, FileText, Folder, Globe, Paperclip, Plus } from 'lucide-react'
import { aller, niveauDe, nomCourt, ouvrirSite, q, route, routeDoc, store, suivre, useEtat, useLecture, useNiveaux, vueDe, type Doc, type Etat, type NoeudArbre, type Selection, type Tache } from './donnees'
import { Attente, cn } from './composants'
import { deplacer } from './deplacer'
import { MarquePage } from './favoris'
import { Echeance, Etoile, Marques, Pastille } from './taches'

export type Filtre = 'tout' | 'taches' | 'notes' | 'documents'
interface N { id: string; genre: 'niveau' | 'tache' | 'note' | 'doc' | 'dossier' | 'charge' | 'mot'; nom: string; href?: string; enfants?: N[]; compte?: number; t?: Tache; doc?: Doc; chemin?: string; de?: string; accueille?: boolean; lire?: string[] }
const rNiveau = (chemin: string) => '/niveau' + q({ chemin }), rDocs = (chemin: string, sous: string) => '/documents' + q({ chemin, sous })
const rNote = (n: string) => 'o:' + n

// Les filles sous leur mère, sans boucle.
function foret(liste: Tache[]): N[] {
  const ids = new Set(liste.map((t) => t.id)), vus = new Set<string>()
  const noeud = (t: Tache): N => { vus.add(t.id); const k = liste.filter((c) => c.parent === t.id && !vus.has(c.id)).map(noeud); return { id: 't:' + t.id, genre: 'tache', nom: nomCourt(t), href: route('tache', t.id), t, de: t.niveau, enfants: k.length ? k : undefined } }
  const racines = liste.filter((t) => !ids.has(t.parent)).map(noeud)
  for (const t of liste) if (!vus.has(t.id)) racines.push(noeud(t))
  return racines
}
function batir(racine: NoeudArbre, etat: Etat, filtre: Filtre, closes: boolean, sel: Selection, suivis: Set<string>): N[] {
  const [taches, notes, docs] = (['taches', 'notes', 'documents'] as const).map((f) => filtre === 'tout' || filtre === f), miroirs = etat.cerveau.miroirs
  const total = ({ tout: null, taches: 'ouvertes_total', notes: 'notes_total', documents: 'documents_total' } as const)[filtre]
  const montrer = (n: NoeudArbre) => !total || (filtre === 'documents' && miroirs) || (filtre === 'taches' && closes) || n[total] > 0 || sel.niveau === n.chemin || sel.niveau.startsWith(n.chemin + '/')
  const lecture = (chemin: string, cle: string, faire: (d: any) => N[]): N[] => {
    const v = suivis.has(chemin) ? vueDe<any>(chemin) : {}
    if (v.donnee) return faire(v.donnee)
    return v.erreur ? [{ id: 'x:' + cle, genre: 'mot', nom: v.erreur }] : [{ id: 'c:' + cle, genre: 'charge', nom: 'Lecture…', lire: [chemin] }]
  }
  const documents = (niveau: string, sous: string): N[] => lecture(rDocs(niveau, sous), `d:${niveau}|${sous}`, (d) => {
    for (const x of d.documents || []) store.documents.set(routeDoc(x), x)
    const l: N[] = [...(d.dossiers || []).map((f: any): N => { const chemin = `${niveau}/${f.sous}`.replace(/^\//, ''); return { id: `f:${niveau}|${f.sous}`, genre: 'dossier', nom: f.nom, chemin, accueille: f.niveau, href: f.niveau ? route('niveau', chemin) : undefined, enfants: documents(niveau, f.sous) } }),
      ...(d.documents || []).map((x: Doc): N => ({ id: `d:${x.source}|${x.chemin}`, genre: 'doc', nom: x.lien ? x.nom.slice(0, -4) : x.nom, href: routeDoc(x), doc: x, chemin: x.chemin }))]
    return l.length || !sous ? l : [{ id: `v:${niveau}|${sous}`, genre: 'mot', nom: 'Dossier vide.' }]
  })
  const niveau = (n: NoeudArbre, estRacine = false): N => {
    const enfants: N[] = (n.enfants || []).filter(montrer).map((x) => niveau(x))
    if ((taches && (n.ouvertes > 0 || closes || sel.niveau === n.chemin)) || (notes && n.notes > 0)) enfants.push(...lecture(rNiveau(n.chemin), 'n:' + n.chemin, (d) => [
      ...(taches ? foret((d.taches || []).filter((t: Tache) => closes || t.groupe !== 'clos' || (sel.type === 'tache' && t.id === sel.arg))) : []),
      ...(notes ? (d.notes || []).map((x: any): N => ({ id: rNote(x.chemin), genre: 'note', nom: x.titre, href: route('note', x.chemin), chemin: x.chemin, de: n.chemin })) : [])]))
    if (docs && (n.documents > 0 || miroirs)) enfants.push(...documents(n.chemin, ''))
    return { id: 'n:' + n.chemin, genre: 'niveau', nom: estRacine ? 'Direction générale' : n.nom, href: route('niveau', n.chemin), chemin: n.chemin, compte: n[total ?? 'ouvertes_total'], enfants }
  }
  return [niveau(racine, true)]
}

function Mesure({ children }: { children: (h: number, w: number) => ReactNode }) {
  const ref = useRef<HTMLDivElement>(null), [d, set] = useState([0, 0])
  useEffect(() => { const o = new ResizeObserver(([e]) => set([e.contentRect.height, e.contentRect.width])); o.observe(ref.current!); return () => o.disconnect() }, [])
  return <div ref={ref} className="min-h-0 flex-1 pl-2">{d[0] > 0 && children(d[0], d[1])}</div>
}
export default function Arbre({ filtre, closes, sel, creer, dense }: { filtre: Filtre; closes: boolean; sel: Selection; creer: (niveau: string) => void; dense?: boolean }) {
  const etat = useEtat(), racine = useLecture<NoeudArbre>('/arbre').donnee, arbre = useRef<TreeApi<N>>(null)
  const [suivis, setSuivis] = useState<Set<string>>(new Set())
  const version = useRef(0), abonner = useMemo(() => (f: () => void) => { const fin = [...suivis].map((c) => suivre(c, () => { version.current++; f() })); return () => fin.forEach((x) => x()) }, [suivis])
  const v = useSyncExternalStore(abonner, () => version.current)
  const donnees = useMemo(() => (racine && etat ? batir(racine, etat, filtre, closes, sel, suivis) : []), [racine, etat, filtre, closes, sel, suivis, v])
  const lire = useRef((c: string[]) => setSuivis((s) => (c.every((x) => s.has(x)) ? s : new Set([...s, ...c])))).current
  // Un dossier seulement en ligne est rangé sous le niveau le plus profond qui existe ici.
  const niveaux = useNiveaux(), enLigne = (sel.type === 'niveau' || sel.type === 'parler') && niveaux.size > 0 && !niveaux.has(sel.arg), hote = enLigne ? niveauDe(sel.arg + '/', niveaux) : ''
  const adresse = enLigne ? `f:${hote}|${hote ? sel.arg.slice(hote.length + 1) : sel.arg}` : sel.type === 'niveau' || sel.type === 'parler' ? 'n:' + sel.arg : sel.type === 'tache' ? 't:' + sel.arg : sel.type === 'note' ? rNote(sel.arg) : 'd:' + sel.arg.replace('/', '|')

  // Arrivée sur un élément : déplier son chemin, puis défiler jusqu'à lui dès qu'il est lu.
  const viser = useRef<string | null>(null)
  useEffect(() => { viser.current = adresse }, [adresse, filtre])
  const vues = useRef(new Set<string>())
  useEffect(() => {
    const a = arbre.current
    if (!a || !donnees.length) return
    // Les sous-tâches s'affichent dépliées à leur première lecture.
    const meres: string[] = [], voir = (l?: N[]) => l?.forEach((n) => { if (n.genre === 'tache' && n.enfants && !vues.current.has(n.id)) meres.push(n.id); voir(n.enfants) })
    voir(donnees)
    for (const id of meres) { vues.current.add(id); a.open(id) }
    if (!viser.current) return
    const p = enLigne ? hote.split('/').filter(Boolean) : sel.niveau ? sel.niveau.split('/') : []
    a.open('n:')
    for (let i = 1; i <= p.length; i++) a.open('n:' + p.slice(0, i).join('/'))
    if (enLigne) { const d = adresse.slice(adresse.indexOf('|') + 1).split('/'); for (let i = 1; i <= d.length; i++) a.open(`f:${hote}|${d.slice(0, i).join('/')}`) }
    if (sel.type === 'doc') {
      const chemin = sel.arg.slice(sel.arg.indexOf('/') + 1), dedans = (sel.niveau ? chemin.slice(sel.niveau.length + 1) : chemin).split('/').slice(0, -1)
      for (let i = 1; i <= dedans.length; i++) a.open(`f:${sel.niveau}|${dedans.slice(0, i).join('/')}`)
    }
    const present = (l?: N[]): boolean => !!l?.some((n) => n.id === viser.current || present(n.enfants))
    if (present(donnees)) { const id = viser.current; viser.current = null; a.scrollTo(id, 'smart') }
  }, [donnees, adresse]) // eslint-disable-line

  const Ligne = useMemo(() => function Ligne({ node, style, dragHandle }: NodeRendererProps<N>) {
    const n = node.data, choisie = n.id === adresse, plie = node.isInternal
    useEffect(() => { if (n.lire) lire(n.lire) }, [n.lire?.join()]) // eslint-disable-line
    // S'attarder sur un projet replié le déplie.
    useEffect(() => { if (!node.willReceiveDrop || node.isOpen || !plie) return; const m = setTimeout(() => node.open(), 600); return () => clearTimeout(m) }, [node.willReceiveDrop]) // eslint-disable-line
    if (n.genre === 'charge' || n.genre === 'mot') return <div style={style} className="flex h-full items-center text-xs text-encre-2"><span className="pl-6">{n.nom}</span></div>
    return <div ref={dragHandle} style={style} className={cn('h-full cursor-pointer pr-2', node.isDragging && 'opacity-40')}>
      <div data-noeud={n.id} data-href={n.href} className={cn('group flex h-[calc(100%-2px)] items-center gap-1 rounded-md pr-2 hover:bg-fond-3', choisie && 'bg-action-doux hover:bg-action-doux', node.willReceiveDrop && 'bg-action-doux ring-2 ring-action')}>
        {plie ? <button type="button" tabIndex={-1} aria-label={(node.isOpen ? 'Replier ' : 'Déplier ') + n.nom} onClick={(e) => { e.stopPropagation(); node.toggle() }} className="grid size-6 shrink-0 place-items-center rounded text-encre-3 hover:text-encre"><ChevronRight className={cn('size-4 transition-transform', node.isOpen && 'rotate-90')} /></button> : <span className="w-6 shrink-0" />}
        {n.genre === 'niveau' || n.genre === 'dossier' ? <Folder className={cn('size-4 shrink-0', n.genre === 'niveau' ? 'text-action' : 'text-encre-3')} /> : n.t ? <Etoile t={n.t} /> : n.genre === 'note' ? <FileText className="mx-1.5 size-4 shrink-0 text-encre-3" /> : n.doc?.lien ? <Globe className="mx-1.5 size-4 shrink-0 text-encre-3" /> : <Paperclip className="mx-1.5 size-4 shrink-0 text-encre-3" />}
        <span title={n.doc?.lien ? `Ouvrir ${n.doc.lien}` : n.t?.titre ?? n.nom} className={cn('min-w-0 flex-1 truncate pl-0.5', n.genre === 'niveau' && 'font-medium', n.t?.groupe === 'clos' && 'text-encre-2')}>{n.nom}</span>
        {(n.genre === 'doc' || n.genre === 'note') && <MarquePage chemin={n.chemin!} source={n.doc?.source} nom={n.nom} discret className="size-6" />}
        {(n.genre === 'niveau' || n.accueille) && <button type="button" tabIndex={-1} aria-label={'Créer dans ' + n.nom} title={'Créer dans ' + n.nom} onClick={(e) => { e.stopPropagation(); creer(n.chemin!) }} className="hidden size-6 shrink-0 place-items-center rounded text-encre-2 hover:text-encre group-hover:grid"><Plus className="size-4" /></button>}
        <span className="flex shrink-0 items-center gap-1.5 pl-1 text-xs text-encre-2">{n.genre === 'niveau' || n.accueille ? <>{etat?.actives.includes('d:' + n.chemin) && <Pastille statut="" active />}{n.compte ? n.compte : ''}</> : n.t && <><Marques t={n.t} /><Echeance t={n.t} /><Pastille statut={n.t.statut} groupe={n.t.groupe} active={n.t.active} /></>}</span>
      </div></div>
  }, [adresse, etat, creer, lire])

  const ouvertsAuDepart = useMemo(() => { const o: Record<string, boolean> = { 'n:': true }; for (const c of racine?.enfants ?? []) o['n:' + c.chemin] = true; return o }, [racine === undefined]) // eslint-disable-line
  if (!donnees.length) return <Attente n={8} />
  const refuse = ({ parentNode, dragNodes }: { parentNode: NodeApi<N>; dragNodes: NodeApi<N>[] }) => {
    const p = parentNode?.data, n = dragNodes[0]?.data
    if (!p || !n || parentNode.isRoot) return true
    if (p.genre === 'dossier') return n.genre !== 'doc' && !p.accueille
    return p.genre !== 'niveau' || p.chemin === n.de || (!p.chemin && n.genre === 'tache' && !!etat?.capture)
  }
  return <Mesure>{(h, w) => <Tree<N> ref={arbre as any} data={donnees} childrenAccessor={(d) => d.enfants ?? null} idAccessor="id" openByDefault={false} initialOpenState={ouvertsAuDepart} width={w} height={h} rowHeight={dense ? 24 : 32} indent={dense ? 12 : 16} paddingBottom={12}
    aria-label="Arborescence" disableMultiSelection disableEdit disableDrag={(n: N) => !['tache', 'note', 'doc'].includes(n.genre)} disableDrop={refuse}
    onMove={({ dragNodes, parentNode }) => { if (parentNode && dragNodes[0]) deplacer(dragNodes[0].data, parentNode.data) }}
    onToggle={(id) => { // un projet replié n'est plus relu
      if (arbre.current?.isOpen(id) || !id.startsWith('n:')) return
      const c = id.slice(2); setSuivis((s) => new Set([...s].filter((x) => { const k = new URLSearchParams(x.split('?')[1]).get('chemin') ?? ''; return !(k === c || k.startsWith(c && c + '/')) }))) }}
    onActivate={(n) => { if (n.data.doc?.lien) ouvrirSite(n.data.doc.lien); else if (n.data.href) aller(n.data.href); else if (n.data.genre === 'dossier') n.toggle() }}>{Ligne}</Tree>}</Mesure>
}
