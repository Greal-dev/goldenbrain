// Tâches en ligne : pastille, étoile, marques, liste qui ne dessine que le visible.
import { useRef, useState, type ReactNode } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { ArrowDown, ArrowUp, Repeat, Star } from 'lucide-react'
import { fmtDay as fmtDayJs, fmtTime as fmtTimeJs, isoDay as isoDayJs } from '../../gb/web/core.js'
import { api, nomCourt, rafraichir, route, tenter, useEtat, type Etat, type Tache } from './donnees'
import { cn } from './composants'
export const fmtDay = fmtDayJs as (s: string) => string, fmtTime = fmtTimeJs as (s: string) => string, isoDay = isoDayJs as () => string

export const libelle = (etat: Etat | null, statut: string) => etat?.statuts.find((s) => s.valeur === statut)?.libelle ?? statut ?? '—'
/** Validée ou annulée : plus rien à en attendre. Une tâche terminée attend encore sa validation. */
export const finie = (etat: Etat | null, t: Tache) => t.groupe === 'clos' && !(etat?.roles.valide && t.statut === etat.roles.termine)
export const aMoi = (etat: Etat | null, t: { statut: string; reportee?: boolean }) => !t.reportee && (t.statut === etat?.roles.attente_utilisateur || (!!etat?.roles.valide && t.statut === etat.roles.termine))

export function Pastille({ statut, groupe, active }: { statut: string; groupe?: string; active?: boolean }) {
  const etat = useEtat(), g = groupe ?? etat?.statuts.find((s) => s.valeur === statut)?.groupe
  const c = active ? 'border-action bg-action animate-pulse' : aMoi(etat, { statut }) ? 'border-or bg-or' : statut === etat?.roles.lancement ? 'border-action bg-action'
    : statut === etat?.roles.valide ? 'border-ok bg-ok' : g === 'clos' ? 'border-trait bg-trait' : g === 'attente' ? 'border-or' : 'border-encre-3'
  return <span role="img" aria-label={active ? 'Exécution en cours' : libelle(etat, statut)} title={active ? 'Exécution en cours' : libelle(etat, statut)} className={cn('inline-block size-2.5 shrink-0 rounded-full border-2', c)} />
}
export function Etoile({ t }: { t: Tache }) {
  const etat = useEtat(), [occupe, setOccupe] = useState(false)
  if (finie(etat, t)) return <span className="size-7 shrink-0" />
  const nom = t.importante ? 'Retirer des tâches importantes' : 'Marquer comme importante'
  return <button type="button" data-etoile={t.id} disabled={occupe} aria-pressed={t.importante} aria-label={`${nom} : ${t.titre}`} title={nom}
    onClick={async (e) => { e.preventDefault(); e.stopPropagation(); setOccupe(true); await tenter(() => api('PATCH', '/tache', { id: t.id, importante: t.importante ? '' : 'oui' })); await rafraichir(); setOccupe(false) }}
    className="grid size-7 shrink-0 place-items-center rounded-md text-encre-3 hover:bg-fond-3 hover:text-encre"><Star className={cn('size-4', t.importante && 'fill-or text-or')} /></button>
}
export const Echeance = ({ t }: { t: Tache }) => t.echeance ? <span title="Échéance" className={cn(t.groupe !== 'clos' && t.echeance < isoDay() && 'font-semibold text-danger')}>{fmtDay(t.echeance)}</span> : null
export const Marques = ({ t }: { t: Tache }) => <>
  {t.a_trier > 0 && <span className="font-medium text-or-encre" title="Fichiers à trier">{t.a_trier} à trier</span>}
  {t.etapes_total > 0 && <span title="Étapes faites">{t.etapes_faites}/{t.etapes_total}</span>}
  {t.priorite === 'haute' && <ArrowUp aria-label="Priorité haute" className="size-3.5 text-encre" />}
  {t.priorite === 'basse' && <ArrowDown aria-label="Priorité basse" className="size-3.5" />}
  {t.routine_active && <Repeat aria-label={'Routine : ' + t.routine} className="size-3.5" />}</>

export function LigneTache({ t, choisie, sous, large, dense }: { t: Tache; choisie?: boolean; sous?: ReactNode; large?: boolean; dense?: boolean }) {
  const etat = useEtat(), statut = <><Pastille statut={t.statut} groupe={t.groupe} active={t.active} /><span className="truncate">{t.active ? 'En cours d’exécution' : t.libelle || libelle(etat, t.statut)}</span></>
  if (dense) return <div className={cn('flex h-7 items-center rounded-md pr-2 hover:bg-fond-3', choisie && 'bg-action-doux hover:bg-action-doux')}><Etoile t={t} />
    <a href={route('tache', t.id)} data-tache={t.id} aria-current={choisie || undefined} title={`${t.titre}\n${t.niveau || 'racine'}`} className="flex h-full min-w-0 flex-1 items-center gap-2"><span className={cn('min-w-0 flex-1 truncate', finie(etat, t) && 'text-encre-2')}>{nomCourt(t)}</span><span className="flex shrink-0 items-center gap-1.5 text-xs text-encre-2"><Echeance t={t} /><Pastille statut={t.statut} groupe={t.groupe} active={t.active} /></span></a></div>
  return <div className={cn('flex h-[50px] items-center gap-1 rounded-lg pl-1 pr-3 hover:bg-fond-3', choisie && 'bg-action-doux hover:bg-action-doux')}><Etoile t={t} />
    <a href={route('tache', t.id)} data-tache={t.id} aria-current={choisie || undefined} title={t.titre} className="flex h-full min-w-0 flex-1 items-center gap-3">
      <span className="min-w-0 flex-1"><span className={cn('block truncate font-medium', finie(etat, t) && 'font-normal text-encre-2')}>{nomCourt(t)}</span>
        <span className="block truncate text-xs text-encre-2">{sous ?? (t.niveau.split('/').slice(-2).join(' / ') || 'racine')}</span></span>
      <span className={cn('hidden w-40 shrink-0 items-center gap-2 text-[13px] text-encre-2', large && 'xl:flex')}>{statut}</span>
      <span className="flex min-w-16 shrink-0 flex-col items-end gap-0.5 text-xs text-encre-2"><span className="flex items-center gap-1.5"><Marques t={t} /><span className={cn('flex', large && 'xl:hidden')}><Pastille statut={t.statut} groupe={t.groupe} active={t.active} /></span></span><Echeance t={t} /></span>
    </a></div>
}

export interface Ligne { cle: string; hauteur?: number; tache?: Tache; rendu: ReactNode }
/** Hauteurs mesurées au passage : les lignes peuvent différer. */
export function ListeVirtuelle({ lignes }: { lignes: Ligne[] }) {
  const boite = useRef<HTMLDivElement>(null)
  const v = useVirtualizer({ count: lignes.length, getScrollElement: () => boite.current, estimateSize: (i) => lignes[i].hauteur ?? 52, getItemKey: (i) => lignes[i].cle, overscan: 8 })
  const pas = (delta: number) => {
    const taches = lignes.flatMap((l, i) => (l.tache ? [i] : [])), id = (document.activeElement as HTMLElement)?.dataset?.tache
    const ici = taches.findIndex((i) => lignes[i].tache!.id === id), k = taches[Math.max(0, Math.min(taches.length - 1, ici + delta))]
    if (k === undefined) return
    v.scrollToIndex(k)
    requestAnimationFrame(() => requestAnimationFrame(() => boite.current?.querySelector<HTMLElement>(`[data-index="${k}"] [data-tache]`)?.focus({ preventScroll: true })))
  }
  return <div ref={boite} data-liste className="min-h-0 flex-1 overflow-y-auto px-2 pb-2" onKeyDown={(e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); pas(e.key === 'ArrowDown' ? 1 : -1) } }}>
    <ul className="relative" style={{ height: v.getTotalSize() }}>{v.getVirtualItems().map((r) =>
      <li key={r.key} data-index={r.index} ref={v.measureElement} className="absolute inset-x-0 top-0 pb-0.5" style={{ transform: `translateY(${r.start}px)` }}>{lignes[r.index].rendu}</li>)}</ul></div>
}

/** « 1 janv. » : l'année n'aide que loin d'aujourd'hui. */
export const court = (j: string) => (Math.abs(+new Date(j) - Date.now()) < 180 * 864e5 ? fmtDay(j).replace(/ \d{4}$/, '') : fmtDay(j))

/** La date dans `jours` jours, au format AAAA-MM-JJ, en heure locale. */
export const dans = (jours: number) => { const d = new Date(); d.setDate(d.getDate() + jours); return d.toLocaleDateString('sv') }
