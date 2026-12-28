// Tableau de l'Atelier : statut et échéance se choisissent dans leur case.
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { DropdownMenu as M, Popover as P } from 'radix-ui'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEtat, type Tache } from './donnees'
import { Bouton, Choix, cn } from './composants'
import { Pastille, isoDay } from './taches'

export interface Case { champ: 'statut' | 'echeance'; t: Tache; ts: Tache[]; x: number; y: number }
const iso = (d: Date) => `${String(d.getFullYear()).padStart(4, '0')}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const jour = (s: string) => { const [a, m, j] = s.split('-').map(Number); return new Date(a, m - 1, j) }
const plus = (s: string, n: number) => { const d = jour(s); d.setDate(d.getDate() + n); return iso(d) }
const mois = (s: string, n: number) => { const d = jour(s), v = new Date(d.getFullYear(), d.getMonth() + n, 1); v.setDate(Math.min(d.getDate(), new Date(v.getFullYear(), v.getMonth() + 1, 0).getDate())); return iso(v) }
const enClair = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }), titre = new Intl.DateTimeFormat('fr-FR', { month: 'long', year: 'numeric' })

/** Un mois à la fois, du lundi au dimanche. Flèches : jour ou semaine ; Page haut et bas : mois ; Entrée choisit. */
export function Calendrier({ valeur, choisir }: { valeur: string; choisir: (v: string) => void }) {
  const auj = isoDay(), valide = /^\d{4}-\d{2}-\d{2}$/.test(valeur), [vise, setVise] = useState(valide ? valeur : auj), grille = useRef<HTMLDivElement>(null), clavier = useRef(true)
  useEffect(() => { if (clavier.current) grille.current?.querySelector<HTMLElement>(`[data-jour="${vise}"]`)?.focus(); clavier.current = false }, [vise])
  const debut = vise.slice(0, 8) + '01', avant = (jour(debut).getDay() + 6) % 7, jours = Array.from({ length: 42 }, (_, i) => plus(debut, i - avant))
  const touche = (e: KeyboardEvent) => {
    const pas = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key], m = { PageUp: -1, PageDown: 1 }[e.key]
    if (!pas && !m) return
    e.preventDefault(); clavier.current = true; setVise(pas ? plus(vise, pas) : mois(vise, m!))
  }
  const semaine = plus(auj, 7)
  return <div className="w-60 text-[13px]"><div className="mb-1 flex items-center"><Bouton genre="nu" className="size-7 px-0" aria-label="Mois précédent" onClick={() => setVise(mois(vise, -1))}><ChevronLeft /></Bouton><span aria-live="polite" className="flex-1 text-center font-medium first-letter:uppercase">{titre.format(jour(vise))}</span><Bouton genre="nu" className="size-7 px-0" aria-label="Mois suivant" onClick={() => setVise(mois(vise, 1))}><ChevronRight /></Bouton></div>
    <div className="grid grid-cols-7 text-center text-xs text-encre-2" aria-hidden>{['lu', 'ma', 'me', 'je', 've', 'sa', 'di'].map((x) => <span key={x} className="py-1">{x}</span>)}</div>
    <div ref={grille} onKeyDown={touche} className="grid grid-cols-7">{jours.map((d) => <button key={d} type="button" data-jour={d} tabIndex={d === vise ? 0 : -1} aria-label={enClair.format(jour(d))} aria-current={d === auj ? 'date' : undefined} aria-pressed={d === valeur} onClick={() => choisir(d)}
      className={cn('grid h-7 place-items-center rounded outline-none hover:bg-fond-3 focus-visible:ring-2 focus-visible:ring-action', d.slice(0, 7) !== vise.slice(0, 7) && 'text-encre-3', d === auj && 'font-semibold text-action', d === valeur && 'bg-action text-fond hover:bg-action')}>{+d.slice(8)}</button>)}</div>
    <div className="mt-2 flex flex-wrap gap-1 border-t border-trait pt-2">{([['Aujourd’hui', auj], ['Demain', plus(auj, 1)], ['Dans 7 jours', semaine]] as const).map(([n, d]) => <Bouton key={n} className="h-6 px-1.5 text-xs" onClick={() => choisir(d)}>{n}</Bouton>)}{valeur && <Bouton genre="danger" className="h-6 px-1.5 text-xs" onClick={() => choisir('')}>Retirer l’échéance</Bouton>}</div></div>
}

/** Une seule liste pour tout le tableau, posée sous la case cliquée. */
export function SaisieCase({ c, fermer, changer, valider }: { c: Case; fermer: () => void; changer: (ts: Tache[], champ: Case['champ'], valeur: string) => void; valider: (t: Tache) => void }) {
  const etat = useEtat(), lot = c.ts.length > 1, ancre = <span aria-hidden className="pointer-events-none fixed size-0" style={{ left: c.x, top: c.y }} />, cadre = 'pop z-[60] rounded-lg border border-trait bg-fond shadow-lg shadow-black/10'
  const tete = lot && <p className="px-2 pb-1 pt-0.5 text-xs text-encre-2">Pour les {c.ts.length} tâches choisies</p>, retour = (e: Event) => { e.preventDefault(); if (!document.querySelector('[role=dialog]:not([data-calendrier])')) document.querySelector<HTMLElement>('[data-tableau]')?.focus({ preventScroll: true }) }
  if (c.champ === 'echeance') return <P.Root open onOpenChange={(o) => { if (!o) fermer() }}><P.Anchor asChild>{ancre}</P.Anchor><P.Portal><P.Content data-calendrier aria-label="Échéance" align="start" sideOffset={2} collisionPadding={8} onOpenAutoFocus={(e) => e.preventDefault()} onCloseAutoFocus={retour} className={cn(cadre, 'p-2')}>{tete}<Calendrier valeur={c.t.echeance} choisir={(v) => { fermer(); changer(c.ts, 'echeance', v) }} /></P.Content></P.Portal></P.Root>
  return <M.Root modal={false} open onOpenChange={(o) => { if (!o) fermer() }}><M.Trigger asChild>{ancre}</M.Trigger><M.Portal><M.Content data-statuts align="start" sideOffset={2} collisionPadding={8} onCloseAutoFocus={retour} className={cn(cadre, 'max-h-[70vh] min-w-48 overflow-y-auto p-1')}>{tete}
    {etat?.statuts.filter((s) => !lot || s.valeur !== etat.roles.valide).map((s) => <Choix key={s.valeur} actif={s.valeur === c.t.statut} onSelect={() => { if (s.valeur === etat.roles.valide) valider(c.t); else changer(c.ts, 'statut', s.valeur) }}><Pastille statut={s.valeur} groupe={s.groupe} />{s.libelle}</Choix>)}</M.Content></M.Portal></M.Root>
}
