// Briques d'interface au modèle de shadcn/ui : Radix pour le comportement, Tailwind pour le style, code dans le projet.
import { forwardRef, memo, useEffect, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { Dialog as D, DropdownMenu as M, Tooltip as T } from 'radix-ui'
import { Check, X } from 'lucide-react'
import { md as mdJs } from '../../gb/web/core.js'
import { signal } from './donnees'

export const cn = (...c: ClassValue[]) => twMerge(clsx(c))
const bouton = cva('inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0', {
  variants: {
    genre: { plein: 'bg-action text-action-encre hover:opacity-90', trait: 'border border-trait bg-fond hover:bg-fond-3', nu: 'text-encre-2 hover:bg-fond-3 hover:text-encre', danger: 'text-danger hover:bg-danger-doux' },
    taille: { m: 'h-9 px-3.5', s: 'h-8 px-2.5 text-[13px]', icone: 'size-8' },
  },
  defaultVariants: { genre: 'trait', taille: 's' },
})
type Proprietes = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof bouton>
export const Bouton = forwardRef<HTMLButtonElement, Proprietes>(({ className, genre, taille, ...p }, ref) =>
  <button ref={ref} type="button" className={cn(bouton({ genre, taille }), className)} {...p} />)
export const styleBouton = bouton
/** Bouton qui se désactive pendant son geste. */
export function BoutonGeste({ geste, ...p }: Omit<Proprietes, 'onClick'> & { geste: () => Promise<unknown> }) {
  const [occupe, setOccupe] = useState(false)
  return <Bouton {...p} disabled={p.disabled || occupe} onClick={async () => { setOccupe(true); try { await geste() } finally { setOccupe(false) } }} />
}
export const Info = ({ texte, cote = 'bottom', children }: { texte: string; cote?: 'right' | 'bottom' | 'top'; children: ReactNode }) => (
  <T.Root><T.Trigger asChild>{children}</T.Trigger><T.Portal>
    <T.Content side={cote} sideOffset={6} className="z-[70] max-w-72 rounded-md bg-encre px-2 py-1 text-xs text-fond">{texte}</T.Content></T.Portal></T.Root>)
export const Menu = ({ declencheur, children }: { declencheur: ReactNode; children: ReactNode }) => (
  <M.Root modal={false}><M.Trigger asChild>{declencheur}</M.Trigger><M.Portal>
    <M.Content align="start" sideOffset={4} className="pop z-[60] max-h-[70vh] min-w-48 overflow-y-auto rounded-lg border border-trait bg-fond p-1 shadow-lg shadow-black/10">{children}</M.Content></M.Portal></M.Root>)
export const Choix = ({ actif, onSelect, children }: { actif?: boolean; onSelect: () => void; children: ReactNode }) => (
  <M.Item onSelect={onSelect} className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 outline-none data-[highlighted]:bg-fond-3">{children}{actif && <Check className="ml-auto size-4 text-action" />}</M.Item>)
export const Trait = () => <M.Separator className="my-1 h-px bg-trait" />
export const ChoixDanger = ({ onSelect, children }: { onSelect: () => void; children: ReactNode }) => <M.Item onSelect={onSelect} className="flex h-8 cursor-pointer items-center gap-2 rounded-md px-2 text-danger outline-none data-[highlighted]:bg-danger-doux">{children}</M.Item>
export const Fenetre = ({ ouvert, fermer, titre, cote, children }: { ouvert: boolean; fermer: () => void; titre: string; cote?: boolean; children: ReactNode }) => (
  <D.Root open={ouvert} onOpenChange={(o) => { if (!o) fermer() }}><D.Portal><D.Overlay className="fixed inset-0 z-40 bg-black/35" />
    <D.Content aria-describedby={undefined} onInteractOutside={(e) => { if ((e.target as Element)?.closest?.('.toast')) e.preventDefault() }}
      className={cn('pop fixed z-50 overflow-y-auto border-trait bg-fond p-5 shadow-2xl', cote ? 'inset-y-0 right-0 w-[min(460px,94vw)] border-l' : 'left-1/2 top-[7vh] max-h-[86vh] w-[min(600px,94vw)] -translate-x-1/2 rounded-xl border')}>
      <D.Title className="mb-4 text-lg font-semibold">{titre}</D.Title>
      {children}
      <D.Close asChild><Bouton genre="nu" taille="icone" aria-label="Fermer" className="absolute right-3 top-3"><X /></Bouton></D.Close>
    </D.Content></D.Portal></D.Root>)

// ---------- Confirmation ----------
interface Demande { titre: string; texte?: string; oui: string; danger?: boolean; rendre: (ok: boolean) => void }
const demande = signal<Demande | null>(null)
export const confirmer = (titre: string, oui: string, texte?: string, danger = false) =>
  new Promise<boolean>((rendre) => demande.poser({ titre, texte, oui, danger, rendre }))
export function Confirmation() {
  const d = demande.use()
  const finir = (ok: boolean) => { d?.rendre(ok); demande.poser(null) }
  return <Fenetre ouvert={!!d} fermer={() => finir(false)} titre={d?.titre ?? ''}>
    {d?.texte && <p className="mb-5 max-w-[60ch] whitespace-pre-line text-encre-2">{d.texte}</p>}
    <div className="flex justify-end gap-2"><Bouton genre="nu" taille="m" onClick={() => finir(false)}>Annuler</Bouton>
      <Bouton autoFocus genre="plein" taille="m" className={cn(d?.danger && 'bg-danger text-fond')} onClick={() => finir(true)}>{d?.oui}</Bouton></div></Fenetre>
}

/** Markdown sûr du module partagé ; les liens cités sont activés après coup par `links.js`. */
export const Md = memo(({ texte, long, className }: { texte: string; long?: boolean; className?: string }) =>
  <div className={cn('md', long && 'long', className)} dangerouslySetInnerHTML={{ __html: mdJs(texte) as string }} />)
export const Attente = ({ n = 6 }: { n?: number }) => <div className="skeleton" aria-label="Chargement">{Array.from({ length: n }, (_, i) => <i key={i} style={{ width: `${92 - (i * 17) % 40}%` }} />)}</div>
export const Vide = ({ children }: { children: ReactNode }) => <p className="p-5 text-encre-2">{children}</p>
export const Echec = ({ message, reessayer }: { message: string; reessayer: () => void }) => (
  <div role="alert" className="m-3 flex items-center gap-3 rounded-lg bg-danger-doux px-3 py-2 text-danger"><span className="min-w-0 flex-1 break-words">{message}</span><Bouton onClick={reessayer}>Réessayer</Bouton></div>)

export function Onglets<T extends string>({ choix, actif, choisir, children }: { choix: [T, ReactNode][]; actif: T; choisir: (x: T) => void; children?: ReactNode }) {
  return <div className="flex shrink-0 items-center border-b border-trait px-5"><div role="tablist" className="flex gap-1">
    {choix.map(([id, nom]) => <button key={id} type="button" role="tab" data-onglet={id} aria-selected={actif === id} onClick={() => choisir(id)}
      className={cn('-mb-px h-9 border-b-2 border-transparent px-2 text-encre-2 hover:text-encre', actif === id && 'border-action font-medium text-encre')}>{nom}</button>)}</div>
    <span className="ml-auto flex items-center gap-1">{children}</span></div>
}
export const champ = 'w-full min-w-0 rounded-md border border-trait bg-fond px-2.5 h-9 outline-none hover:border-encre-3 focus:border-action disabled:opacity-50'
export const Champ = ({ nom, aide, children }: { nom: string; aide?: ReactNode; children: ReactNode }) => (
  <label className="block min-w-0"><span className="mb-1 block text-[13px] font-medium">{nom}</span>{children}{aide && <span className="mt-1 block text-xs text-encre-2">{aide}</span>}</label>)

/** Une ligne à ajouter : Entrée valide ; la saisie survit à un changement d'écran. */
export function Ajout({ invite, memoire, envoyer }: { invite: string; memoire: { get: () => string; set: (v: string) => void }; envoyer: (texte: string) => Promise<boolean> }) {
  const [v, setV] = useState(memoire.get), [occupe, setOccupe] = useState(false)
  useEffect(() => { memoire.set(v) }, [v]) // eslint-disable-line
  return <form className="flex items-center gap-2" onSubmit={async (e) => { e.preventDefault(); if (!v.trim() || occupe) return; setOccupe(true); if (await envoyer(v.trim())) setV(''); setOccupe(false) }}>
    <input value={v} maxLength={200} autoComplete="off" aria-label={invite} placeholder={invite} onChange={(e) => setV(e.target.value)} className={cn(champ, 'h-8 border-dashed')} />
    {v.trim() && <Bouton type="submit" disabled={occupe}>Ajouter</Bouton>}</form>
}
