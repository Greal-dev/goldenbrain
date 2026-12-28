// Ce que toutes les interfaces partagent : adresse, saisies protégées, thème, flux du serveur.
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { parseRoute, recall, remember } from '../../gb/web/core.js'
import { annoncerAppareils } from '../../gb/web/appareils.js'
import { gardeCourante, niveauDe, rafraichir, saisieEnAttente, signal, store, useEtat, useLecture, useNiveaux, type Selection } from './donnees'

export type Coque = 'volets' | 'atelier'
export type Theme = 'auto' | 'clair' | 'sombre'
export const COQUES: { id: Coque | 'ancienne'; nom: string; dit: string }[] = [
  { id: 'ancienne', nom: 'Ancienne', dit: 'Celle que vous utilisez depuis le début.' },
  { id: 'volets', nom: 'Volets', dit: 'Une liste à gauche, la fiche à droite.' },
  { id: 'atelier', nom: 'Atelier', dit: 'Dense, au clavier : onglets, tableau filtrable, palette de commandes.' }]
// « carte » : interface retirée le 25/12/2026, son choix mène à l'Atelier.
const initiale = recall('gb0.coque')
export const coque = signal<Coque>(initiale === 'atelier' || initiale === 'carte' ? 'atelier' : 'volets')
export const choisirCoque = (c: Coque) => { remember('gb0.coque', c); coque.poser(c) }

/** Atelier : plusieurs fichiers ouverts, une saisie quittée attend dans son onglet au lieu d'être abandonnée. */
let libre = false
export const quitterLibrement = (v: boolean) => { libre = v }
const adresse = { suivre: (f: () => void) => { addEventListener('gb:adresse', f); return () => removeEventListener('gb:adresse', f) }, lire: () => location.hash }
// Quitter une saisie se confirme : refus, on revient sur l'élément.
let profondeur = 0, retour = false
history.replaceState({ gb: 0 }, '')
addEventListener('hashchange', () => {
  const connue = history.state?.gb !== undefined
  if (retour) { retour = false; return }
  const g = gardeCourante()
  if (g?.modifie() && !libre) {
    if (!confirm('Des modifications ne sont pas enregistrées. Les abandonner ?')) { retour = true; if (connue && history.state.gb < profondeur) history.forward(); else history.back(); return }
    g.abandonner()
  }
  profondeur = connue ? history.state.gb : profondeur + 1
  if (!connue) history.replaceState({ gb: profondeur }, '')
  dispatchEvent(new Event('gb:adresse'))
})
addEventListener('beforeunload', (e) => { if (gardeCourante()?.modifie() || saisieEnAttente()) e.preventDefault() })


const systeme = matchMedia('(prefers-color-scheme: dark)')
export function useSocle({ parler, jour, vide = '' }: { parler: (cible: string) => void; jour: () => void; vide?: string }) {
  const etat = useEtat(), lu = useLecture('/etat'), niveaux = useNiveaux(), hash = useSyncExternalStore(adresse.suivre, adresse.lire) || vide
  const [theme, setTheme] = useState<Theme>(() => recall('gb0.theme') || 'auto'), rappels = useRef({ parler, jour })
  rappels.current = { parler, jour }
  const sel = useMemo<Selection>(() => {
    const { type, arg } = parseRoute(hash)
    if (type === 'today' || type === 'recents') return { type: 'niveau', arg: '', niveau: '' }
    return { type, arg, niveau: type === 'niveau' || type === 'parler' ? arg : niveauDe(type === 'doc' ? arg.slice(arg.indexOf('/') + 1) : arg, niveaux) }
  }, [hash, niveaux])
  const cible = sel.type === 'tache' ? 't:' + sel.arg : 'd:' + sel.niveau
  useEffect(() => { const f = () => document.documentElement.classList.toggle('dark', theme === 'sombre' || (theme === 'auto' && systeme.matches)); f(); remember('gb0.theme', theme); systeme.addEventListener('change', f); return () => systeme.removeEventListener('change', f) }, [theme])
  useEffect(() => { if (etat) document.title = `${etat.cerveau.nom || 'Cerveau'} · GoldenBrain Zéro` }, [etat?.cerveau.nom]) // eslint-disable-line
  // Flux du serveur, fermé quand l'onglet est masqué.
  useEffect(() => {
    let flux: EventSource | undefined, perdu = false, attente = 0
    const plus_tard = () => { clearTimeout(attente); attente = window.setTimeout(async () => { await rafraichir(); annoncerAppareils(store.etat?.distant.actif && !store.etat.distant.a_distance) }, 200) }
    const ouvrir = () => {
      flux?.close(); flux = new EventSource('/api/flux?cible=*')
      flux.onmessage = (m) => { let e: any; try { e = JSON.parse(m.data) } catch { return } if (e.t === 'etat') plus_tard(); if (e.t === 'aller' && !store.etat?.distant.a_distance) rappels.current.parler(e.cible) }
      flux.onerror = () => { perdu = true }; flux.onopen = () => { if (perdu) { perdu = false; plus_tard() } }
    }
    const visible = () => { if (document.hidden) flux?.close(); else { ouvrir(); plus_tard() } }, fermer = () => flux?.close(), revenue = (e: PageTransitionEvent) => { if (e.persisted) visible() }, jour = () => rappels.current.jour()
    ouvrir(); document.addEventListener('visibilitychange', visible); addEventListener('pagehide', fermer); addEventListener('pageshow', revenue); document.addEventListener('gb:today', jour)
    return () => { flux?.close(); clearTimeout(attente); document.removeEventListener('visibilitychange', visible); removeEventListener('pagehide', fermer); removeEventListener('pageshow', revenue); document.removeEventListener('gb:today', jour) }
  }, []) // eslint-disable-line
  return { etat, erreur: lu.erreur, niveaux, hash, sel, cible, theme, setTheme, sombre: theme === 'sombre' || (theme === 'auto' && systeme.matches) }
}
export const lireJson = <T,>(cle: string): T | undefined => { try { return JSON.parse(recall(cle)) ?? undefined } catch { return undefined } }
