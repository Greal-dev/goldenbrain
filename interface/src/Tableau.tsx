// Tableau dense des tâches : filtre écrit, tri par colonne, sélection multiple, tout au clavier.
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { ArrowDown, ArrowUp, CalendarPlus, ChevronDown, Repeat, Star } from 'lucide-react'
import { recall, remember } from '../../gb/web/core.js'
import { aller, api, nomCourt, rafraichir, route, tenter, toast, useEtat, type Tache } from './donnees'
import { Attente, Bouton, Choix, Menu, cn } from './composants'
import { Etoile, Pastille, court, finie, isoDay } from './taches'
import { AIDES, compiler } from './filtre'
import { SaisieCase, type Case } from './Cellules'

type Colonne = 'priorite' | 'titre' | 'statut' | 'niveau' | 'echeance' | 'etapes' | 'activite'
const COLS: [Colonne, string][] = [['priorite', 'P'], ['titre', 'Tâche'], ['statut', 'Statut'], ['niveau', 'Projet'], ['echeance', 'Échéance'], ['etapes', 'Étapes'], ['activite', 'Activité']]
const GRILLE = 'grid grid-cols-[26px_18px_minmax(0,1fr)_minmax(0,120px)_64px_48px] @3xl:grid-cols-[26px_22px_minmax(180px,1fr)_minmax(90px,140px)_minmax(80px,.42fr)_74px_64px_62px] items-center gap-x-2 px-2'
const CASE = '-mx-1 flex h-[22px] min-w-0 items-center gap-1.5 rounded px-1 text-left text-xs text-encre-2 outline-none hover:bg-fond hover:text-encre hover:ring-1 hover:ring-trait'
const depuis = (iso: string) => { const m = (Date.now() - +new Date(iso)) / 6e4; return !(m >= 0) ? '' : m < 60 ? Math.floor(m) + ' min' : m < 1440 ? Math.floor(m / 60) + ' h' : m < 43200 ? Math.floor(m / 1440) + ' j' : m < 525600 ? Math.floor(m / 43200) + ' mois' : Math.floor(m / 525600) + ' an' }
export const champFiltre = { courant: null as HTMLInputElement | null, poser: (_: string) => {} }

export function Tableau({ taches, actif, montre, ouvrir, aCote, supprimer, valider }: { taches: Tache[] | undefined; actif: string; montre: boolean; ouvrir: (h: string, devant: boolean) => void; aCote: (h: string) => void; supprimer: (id: string) => void; valider: (t: Tache) => void }) {
  const etat = useEtat(), [filtre, setFiltre] = useState(() => recall('gb0.atelier.filtre') ?? 'est:ouvert'), [tri, setTri] = useState<[Colonne, 1 | -1]>(['echeance', 1]), [aide, setAide] = useState(false)
  const [curseur, setCurseur] = useState(0), [choisies, setChoisies] = useState<Set<string>>(new Set()), ancre = useRef(0), boite = useRef<HTMLDivElement>(null)
  useEffect(() => { remember('gb0.atelier.filtre', filtre) }, [filtre])
  champFiltre.poser = (f) => { setFiltre(f); setCurseur(0) }
  const { garde, inconnus } = useMemo(() => compiler(filtre, etat), [filtre, etat])
  // L'aide suit le mot en cours et s'efface dès qu'il est complet : elle ne cache pas les résultats.
  const mot = /\S*$/.exec(filtre)![0], aides = !filtre.trim() ? AIDES : mot ? AIDES.filter(([m]) => m.startsWith(mot) && m !== mot) : []
  const lignes = useMemo(() => {
    const rang = new Map(etat?.statuts.map((s, i) => [s.valeur, i])), [c, sens] = tri
    const cle = (t: Tache): string | number => ({ priorite: { haute: 0, '': 1, basse: 2 }[t.priorite] ?? 1, titre: t.titre.toLowerCase(), statut: rang.get(t.statut) ?? 99, niveau: t.niveau, echeance: t.echeance, etapes: t.etapes_total ? t.etapes_faites / t.etapes_total : -1, activite: t.activite })[c]
    // Une échéance vide reste en bas dans les deux sens.
    return (taches ?? []).filter(garde).sort((a, b) => { const x = cle(a), y = cle(b); if (c === 'echeance' && !x !== !y) return x ? -1 : 1; return x < y ? -sens : x > y ? sens : a.id < b.id ? -1 : 1 })
  }, [taches, garde, tri, etat])
  const v = useVirtualizer({ count: lignes.length, getScrollElement: () => boite.current, estimateSize: () => 26, overscan: 12 }), ici = Math.min(curseur, lignes.length - 1)
  const viser = (i: number, etendre = false) => {
    const n = Math.max(0, Math.min(lignes.length - 1, i))
    setCurseur(n); v.scrollToIndex(n)
    if (etendre) { const [a, b] = [Math.min(ancre.current, n), Math.max(ancre.current, n)]; setChoisies(new Set(lignes.slice(a, b + 1).map((t) => t.id))) } else ancre.current = n
  }
  const basculer = (id: string) => setChoisies((s) => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n })
  const cibles = lignes.filter((t) => choisies.has(t.id))
  const changer = (ts: Tache[], champs: Record<string, string>) => tenter(async () => { for (const t of ts) await api('PATCH', '/tache', { id: t.id, ...champs }); await rafraichir() })
  const [ouverte, setOuverte] = useState<Case | null>(null)
  /** Ouvre la case d'une ligne ; sur une ligne choisie, le geste vaut pour toutes celles qui le sont. */
  const saisir = (t: Tache, champ: Case['champ'], i: number, e?: MouseEvent) => {
    if (e?.shiftKey || e?.ctrlKey || e?.metaKey) return
    e?.stopPropagation()
    const r = document.querySelector(`#l${i} [data-case=${champ}]`)?.getBoundingClientRect()
    if (r) { setCurseur(i); ancre.current = i; setOuverte({ champ, t, ts: choisies.has(t.id) ? cibles : [t], x: r.left, y: r.bottom }) }
  }
  const poser = (ts: Tache[], champ: Case['champ'], valeur: string) => tenter(async () => {
    const change = ts.filter((t) => t[champ] !== valeur), faits: Tache[] = []
    if (!change.length) return
    try { for (const t of change) { await api('PATCH', '/tache', { id: t.id, [champ]: valeur }); faits.push(t) } } finally { await rafraichir() }
    const dit = champ === 'statut' ? etat?.statuts.find((s) => s.valeur === valeur)?.libelle : valeur ? 'échéance le ' + court(valeur) : 'sans échéance'
    toast(`${faits.length > 1 ? faits.length + ' tâches' : nomCourt(faits[0])} : ${dit}`, false, { label: 'Annuler', run: () => { tenter(async () => { for (const t of faits) await api('PATCH', '/tache', { id: t.id, [champ]: t[champ] }); await rafraichir() }) } })
  })
  const touche = (e: KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) { if (e.key === 'a' && e.ctrlKey) { e.preventDefault(); setChoisies(new Set(lignes.map((t) => t.id))) } else if (e.key === 'Enter' && lignes[ici]) { e.preventDefault(); ouvrir(route('tache', lignes[ici].id), false) } return }
    const t = lignes[ici], pas: Record<string, number> = { ArrowDown: 1, j: 1, J: 1, ArrowUp: -1, k: -1, K: -1, PageDown: 20, PageUp: -20, Home: -1e6, End: 1e6 }
    if (e.key in pas) viser(ici + pas[e.key], e.shiftKey)
    else if (!t) return
    else if (e.key === 'Enter') aller(route('tache', t.id))
    else if (e.key === 'c') aCote(route('tache', t.id))
    else if (e.key === 's' || e.key === 'd') saisir(t, e.key === 's' ? 'statut' : 'echeance', ici)
    else if (e.key === 'Delete') { if (choisies.size > 1) toast('La suppression se fait une tâche à la fois : effacez la sélection.', true); else supprimer(t.id) }
    else if (e.key === 'x' || e.key === ' ') basculer(t.id)
    else if (e.key === 'e' && !finie(etat, t)) changer([t], { importante: t.importante ? '' : 'oui' })
    else if (e.key === 'Escape' && choisies.size) setChoisies(new Set())
    else return
    e.preventDefault(); e.stopPropagation()
  }
  const clic = (e: MouseEvent, i: number) => { if (e.shiftKey) { e.preventDefault(); viser(i, true) } else if (e.ctrlKey || e.metaKey) { e.preventDefault(); basculer(lignes[i].id); setCurseur(i) } else { setCurseur(i); ancre.current = i; aller(route('tache', lignes[i].id)) } }
  return <section aria-label="Tableau des tâches" className={cn('@container flex h-full min-h-0 flex-col', !montre && 'hidden')}>
    <div className="relative flex h-9 shrink-0 items-center gap-2 border-b border-trait px-2">
      <input ref={(e) => { champFiltre.courant = e }} value={filtre} spellCheck={false} aria-label="Filtre" data-filtre placeholder="Filtrer : mots, est:retard, projet:maison, -exclure" onChange={(e) => { setFiltre(e.target.value); setCurseur(0) }} onFocus={() => setAide(true)} onBlur={() => setAide(false)}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === 'ArrowDown') { e.preventDefault(); boite.current?.focus() } else if (e.key === 'Escape') { e.stopPropagation(); boite.current?.focus() } }} className="h-7 min-w-0 flex-1 rounded border border-trait bg-fond px-2 font-mono text-xs outline-none focus:border-action" />
      {inconnus.length > 0 && <span className="text-xs text-danger">Inconnu : {inconnus.join(' ')}</span>}
      {choisies.size > 0 ? <span className="flex items-center gap-1"><span className="text-xs">{cibles.length} choisies</span>
        <Menu declencheur={<Bouton data-lot>Statut<ChevronDown /></Bouton>}>{etat?.statuts.filter((s) => s.valeur !== etat.roles.valide).map((s) => <Choix key={s.valeur} onSelect={() => changer(cibles, { statut: s.valeur })}><Pastille statut={s.valeur} groupe={s.groupe} />{s.libelle}</Choix>)}</Menu>
        <Menu declencheur={<Bouton>Priorité<ChevronDown /></Bouton>}>{[['haute', 'Haute'], ['', 'Aucune'], ['basse', 'Basse']].map(([x, n]) => <Choix key={n} onSelect={() => changer(cibles, { priorite: x })}>{n}</Choix>)}</Menu>
        <Bouton taille="icone" aria-label="Marquer comme importantes" title="Marquer comme importantes" onClick={() => changer(cibles.filter((t) => !finie(etat, t)), { importante: 'oui' })}><Star /></Bouton><Bouton genre="nu" onClick={() => setChoisies(new Set())}>Effacer</Bouton></span>
        : <span className="shrink-0 font-mono text-xs text-encre-2">{lignes.length}/{taches?.length ?? 0}</span>}
      {aide && aides.length > 0 && <ul className="absolute left-2 top-full z-20 grid w-[560px] max-w-[95%] grid-cols-2 gap-x-3 rounded border border-trait bg-fond p-1.5 shadow-lg shadow-black/20">{aides.map(([m, d]) => <li key={m}><button type="button" tabIndex={-1} onMouseDown={(e) => { e.preventDefault(); if (m !== '-mot') { const t = filtre.replace(/\S*$/, '') + m; setFiltre(/:$/.test(m) ? t : t + ' ') } }} className="flex w-full gap-2 rounded px-1.5 py-0.5 text-left text-xs hover:bg-fond-3"><code className="shrink-0 font-mono text-action">{m}</code><span className="truncate text-encre-2">{d}</span></button></li>)}</ul>}</div>
    <div role="row" className={cn(GRILLE, 'h-6 shrink-0 border-b border-trait bg-fond-2 text-xs text-encre-2')}><span />{COLS.map(([c, nom]) => <button key={c} type="button" data-tri={c} title={c === 'priorite' ? 'Priorité' : undefined} aria-label={'Trier par ' + (c === 'priorite' ? 'Priorité' : nom)} onClick={() => setTri(([x, s]) => [c, x === c ? (-s as 1 | -1) : c === 'activite' ? -1 : 1])} className={cn('flex items-center gap-0.5 truncate text-left hover:text-encre', (c === 'niveau' || c === 'etapes') && 'hidden @3xl:flex', tri[0] === c && 'font-semibold text-encre')}>{nom}{tri[0] === c && (tri[1] > 0 ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}</button>)}</div>
    {!taches ? <Attente /> : <div ref={boite} data-tableau tabIndex={0} role="grid" aria-label="Tâches" aria-rowcount={lignes.length} aria-activedescendant={lignes[ici] ? 'l' + ici : undefined} onKeyDown={touche} className="group/t min-h-0 flex-1 overflow-y-auto outline-none">
      {!lignes.length && <p className="p-4 text-encre-2">Aucune tâche pour ce filtre. <button type="button" className="text-action underline" onClick={() => setFiltre('est:ouvert')}>Revenir aux tâches ouvertes</button></p>}
      <div className="relative" style={{ height: v.getTotalSize() }}>{v.getVirtualItems().map((r) => { const t = lignes[r.index]
        return <div key={t.id} id={'l' + r.index} role="row" data-ligne={t.id} data-href={route('tache', t.id)} aria-selected={choisies.has(t.id)} onClick={(e) => clic(e, r.index)} style={{ transform: `translateY(${r.start}px)` }}
          className={cn(GRILLE, 'absolute inset-x-0 top-0 h-[26px] cursor-default border-l-2 border-transparent hover:bg-fond-2', r.index === ici && 'bg-fond-3 group-focus/t:border-action', t.id === actif && 'text-action', choisies.has(t.id) && 'bg-action-doux')}>
          <Etoile t={t} /><span>{t.priorite === 'haute' ? <ArrowUp aria-label="Haute" className="size-3.5" /> : t.priorite === 'basse' ? <ArrowDown aria-label="Basse" className="size-3.5 text-encre-3" /> : null}</span>
          <span className="flex min-w-0 items-center gap-1.5"><span title={t.titre} className={cn('truncate', finie(etat, t) && 'text-encre-2')}>{nomCourt(t)}</span>{t.routine_active && <Repeat aria-label={'Routine : ' + t.routine} className="size-3 shrink-0 text-encre-3" />}</span>
          <button type="button" tabIndex={-1} data-case="statut" aria-haspopup="menu" aria-label={`Statut : ${t.libelle}, modifier`} title="Changer le statut (s)" onClick={(e) => saisir(t, 'statut', r.index, e)} className={CASE}><Pastille statut={t.statut} groupe={t.groupe} active={t.active} /><span className="truncate">{t.active ? 'Agent au travail' : t.libelle}</span></button>
          <span title={t.niveau} className="hidden truncate text-xs text-encre-2 @3xl:block">{t.niveau.split('/').slice(-2).join('/') || 'racine'}</span><button type="button" tabIndex={-1} data-case="echeance" aria-haspopup="dialog" aria-label={t.echeance ? `Échéance : ${court(t.echeance)}, modifier` : 'Fixer une échéance'} title="Changer l’échéance (d)" onClick={(e) => saisir(t, 'echeance', r.index, e)} className={cn(CASE, 'group/c')}>{t.echeance ? <span className={cn('whitespace-nowrap', t.groupe !== 'clos' && t.echeance < isoDay() && 'font-semibold text-danger')}>{court(t.echeance)}</span> : <CalendarPlus className="size-3.5 text-encre-3 opacity-0 group-hover/c:opacity-100" />}</button>
          <span className="hidden items-center gap-1.5 text-xs text-encre-2 @3xl:flex">{t.etapes_total > 0 && <><span className="h-1 w-6 overflow-hidden rounded-full bg-trait"><span className="block h-full bg-action" style={{ width: `${(100 * t.etapes_faites) / t.etapes_total}%` }} /></span>{t.etapes_faites}/{t.etapes_total}</>}</span>
          <span className="text-right text-xs text-encre-2">{depuis(t.activite)}</span></div> })}</div></div>}
    {ouverte && <SaisieCase key={ouverte.champ + ouverte.t.id} c={ouverte} fermer={() => setOuverte(null)} changer={poser} valider={valider} />}
  </section>
}
