// Clic droit de l'Atelier : ouvrir dans un onglet depuis l'arborescence, le tableau, la liste du bas ou un lien.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { DropdownMenu as M } from 'radix-ui'

const LIEN = '[data-href],a[href^="#/"]', PERMIS = /^#\/(tache|note|doc|niveau|parler)\//
/** Adresse visée par un clic, nulle si l'élément ne s'ouvre pas dans un onglet. */
function adresse(cible: EventTarget | null): string | null {
  const e = cible as Element | null, l = e?.closest?.(LIEN) ?? (e?.matches?.('[role=treeitem]') ? e.querySelector(LIEN) : null), h = l?.getAttribute('data-href') ?? l?.getAttribute('href')
  return h && PERMIS.test(h) ? h : null
}
export function MenuOnglets({ ouvrir, menu }: { ouvrir: (h: string, devant: boolean) => void; menu: (h: string, onglet: boolean) => ReactNode }) {
  const [ici, setIci] = useState<{ x: number; y: number; h: string; onglet: boolean } | null>(null), faire = useRef(ouvrir); faire.current = ouvrir
  useEffect(() => {
    const droit = (e: MouseEvent) => {
      const onglet = (e.target as Element)?.closest?.('[data-onglet-ouvert]')?.getAttribute('data-onglet-ouvert'), h = onglet ?? adresse(e.target)
      if (!h || getSelection()?.toString()) return
      e.preventDefault()
      const r = (e.target as Element).getBoundingClientRect(), clavier = !e.clientX && !e.clientY
      setIci({ x: clavier ? r.left + 24 : e.clientX, y: clavier ? r.top + 20 : e.clientY, h, onglet: !!onglet })
    }
    // Ctrl+clic et clic molette ouvrent derrière, comme dans un navigateur. Dans le tableau, Ctrl+clic garde son rôle : choisir plusieurs lignes.
    const autre = (e: MouseEvent) => {
      const el = e.target as Element
      if (el?.closest?.('[data-onglet-ouvert]') || !(e.type === 'auxclick' ? e.button === 1 : (e.ctrlKey || e.metaKey) && !el?.closest?.('[data-ligne]'))) return
      const h = adresse(el)
      if (h) { e.preventDefault(); e.stopPropagation(); faire.current(h, false) }
    }
    // Sans cela, un appui sur la molette lance le défilement automatique.
    const appui = (e: MouseEvent) => { if (e.button === 1 && ((e.target as Element)?.closest?.('[data-onglet-ouvert]') || adresse(e.target))) e.preventDefault() }
    addEventListener('contextmenu', droit); addEventListener('click', autre, true); addEventListener('auxclick', autre, true); addEventListener('mousedown', appui)
    return () => { removeEventListener('contextmenu', droit); removeEventListener('click', autre, true); removeEventListener('auxclick', autre, true); removeEventListener('mousedown', appui) }
  }, [])
  return <M.Root modal={false} open={!!ici} onOpenChange={(o) => { if (!o) setIci(null) }}><M.Trigger asChild><span aria-hidden className="pointer-events-none fixed size-0" style={{ left: ici?.x ?? 0, top: ici?.y ?? 0 }} /></M.Trigger>
    {ici && <M.Portal><M.Content key={ici.x + ',' + ici.y} align="start" sideOffset={2} data-menu-onglets onCloseAutoFocus={(e) => e.preventDefault()} className="pop z-[60] min-w-56 rounded-lg border border-trait bg-fond p-1 shadow-lg shadow-black/10">{menu(ici.h, ici.onglet)}</M.Content></M.Portal>}</M.Root>
}
