// Fichiers favoris : un marque-page sur les notes et documents, une vue qui les rassemble.
import { Bookmark, FileText, Globe, Paperclip, X } from 'lucide-react'
import { api, rafraichir, route, routeDoc, tenter, useLecture } from './donnees'
import { cn } from './composants'

export interface Favori { chemin: string; source: string; nom: string; note: boolean; absent: boolean; dossier: string; quand: string; lien?: string }
const LISTE = '/favoris'
export const estFavori = (liste: Favori[] | undefined, chemin: string, source = 'cerveau') => !!liste?.some((f) => f.chemin === chemin && f.source === source)
export const useFavoris = () => useLecture<{ fichiers: Favori[] }>(LISTE).donnee?.fichiers
export const marquer = (chemin: string, source: string, favori: boolean) => tenter(async () => { await api('POST', '/favori', { chemin, source, favori }); await rafraichir() })
export const adresseFavori = (f: Favori) => (f.note ? route('note', f.chemin) : routeDoc(f))

/** Marque-page : plein, le fichier figure dans la vue « Fichiers favoris ». */
export function MarquePage({ chemin, source = 'cerveau', nom, className, discret }: { chemin: string; source?: string; nom: string; className?: string; discret?: boolean }) {
  const on = estFavori(useFavoris(), chemin, source), dit = on ? 'Retirer des fichiers favoris' : 'Ajouter aux fichiers favoris'
  return <button type="button" data-favori={chemin} aria-pressed={on} aria-label={`${dit} : ${nom}`} title={dit} tabIndex={discret ? -1 : undefined}
    onClick={(e) => { e.preventDefault(); e.stopPropagation(); marquer(chemin, source, !on) }}
    className={cn('grid size-7 shrink-0 place-items-center rounded-md text-encre-3 hover:bg-fond-3 hover:text-encre', discret && !on && 'opacity-0 focus-visible:opacity-100 group-hover:opacity-100', className)}><Bookmark className={cn('size-4', on && 'fill-or text-or')} /></button>
}
export function LigneFavori({ f, choisie, dense }: { f: Favori; choisie: boolean; dense?: boolean }) {
  const Icone = f.note ? FileText : f.lien ? Globe : Paperclip, lieu = f.dossier || 'racine'
  return <div className={cn('flex items-center gap-1 rounded-lg pl-1 pr-2 hover:bg-fond-3', dense ? 'h-7 rounded-md' : 'h-[50px]', choisie && 'bg-action-doux hover:bg-action-doux')}>
    <MarquePage chemin={f.chemin} source={f.source} nom={f.nom} className={dense ? 'size-6' : undefined} />
    {f.absent ? <span title={f.chemin} className="flex min-w-0 flex-1 items-center gap-2 text-encre-2"><X className="size-4 shrink-0" /><span className="min-w-0 truncate line-through">{f.nom}</span><span className="shrink-0 text-xs">introuvable</span></span>
      : <a href={f.lien || adresseFavori(f)} {...(f.lien && { target: '_blank', rel: 'noopener noreferrer', 'data-href': adresseFavori(f) })} data-fichier={f.chemin} aria-current={choisie || undefined} title={f.lien ? `Ouvrir ${f.lien}` : f.chemin} className="flex h-full min-w-0 flex-1 items-center gap-2"><Icone className="size-4 shrink-0 text-encre-3" />
        {dense ? <><span className="min-w-0 flex-1 truncate">{f.nom}</span><span className="max-w-[40%] truncate text-xs text-encre-2">{lieu.split('/').pop()}</span></>
          : <span className="min-w-0"><span className="block truncate font-medium">{f.nom}</span><span className="block truncate text-xs text-encre-2">{lieu.split('/').slice(-2).join(' / ')}</span></span>}</a>}</div>
}
