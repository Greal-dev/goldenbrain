// Lectures du serveur gardées en mémoire, relues quand le flux signale un changement.
import { createContext, useCallback, useMemo, useSyncExternalStore } from 'react'
import { api as apiJs, store as storeJs, toast as toastJs, route as routeJs, enc as encJs, q as qJs } from '../../gb/web/core.js'

export interface Profil { id: string; libelle: string; harnais: string; defaut?: boolean; installe: boolean; verifie?: boolean; epuise_jusqua?: string }
export interface Etat {
  a_moi: number; cerveau: { nom: string; racine: string; miroirs: boolean }
  statuts: { valeur: string; libelle: string; groupe: string }[]
  roles: { defaut: string; lancement: string; termine: string; attente_utilisateur: string; valide?: string }
  capture: string; profils: Profil[]; ordre: string[]; actives: string[]; a_trier: number; routines_en_pause: boolean; interrompues: number
  telegram?: { actif: boolean; configure: boolean; erreur?: string }; distant: { actif: boolean; a_distance: boolean }
}
export interface Tache {
  id: string; titre: string; titre_court: string; statut: string; libelle: string; groupe: string; reporte: string; reportee?: boolean; echeance: string; routine: string; automatisation: string
  activite: string; parent: string; priorite: string; importante: boolean; occurrence: string; niveau: string; fini_total: number; fini_faits: number; etapes_total: number; etapes_faites: number
  fini_definie: boolean; active: boolean; routine_active: boolean; pilote: boolean; a_trier: number; prochaine?: string | null; etat?: string
}
export interface Case { i: number; fait: boolean; texte: string }
export interface Fichier { chemin: string; etat: string; tri?: string; protege?: boolean; ephemere?: boolean }
export interface Branche { chemin: string; nom: string; ouvertes_total: number; active?: boolean; taches: Tache[]; enfants: Branche[] }
export interface TacheEntiere extends Tache {
  corps: string; mtime: string; registre: { date: string; auteur: string; texte: string }[]; mere: Tache | null; filles: Tache[]; superieures: Branche[]; subordonnees: Branche[]; supervisees: number
  proprietes: { cle: string; valeur: string }[]; redondantes: string[]; fini: Case[]; deroule: Case[]; etat: string; notes: string; fichiers: Fichier[]; routines_en_pause: boolean
}
export interface NoeudArbre { chemin: string; nom: string; ouvertes: number; ouvertes_total: number; notes: number; notes_total: number; documents: number; documents_total: number; enfants: NoeudArbre[] }
/** `lien` : adresse du site, pour un fichier lien (.url) ; il s'ouvre d'un clic, comme un document. */
export interface Doc { nom: string; chemin: string; source: string; url?: string; lien?: string }
export const ouvrirSite = (adresse: string) => { window.open(adresse, '_blank', 'noopener,noreferrer') }

export const store = storeJs as { etat: Etat | null; drafts: Map<string, any>; documents: Map<string, Doc> }
export const api = apiJs as <T = any>(methode: string, chemin: string, corps?: unknown) => Promise<T>
export const toast = toastJs as (message: string, echec?: boolean, action?: { label: string; run: () => void } | null, ms?: number) => void
export const route = routeJs as (genre: string, arg?: string) => string
export const enc = encJs as (chemin: string) => string
export const q = qJs as (p: Record<string, string | number>) => string
export const aller = (hash: string) => { location.hash = hash }
export const routeDoc = (d: { source?: string; chemin: string }) => `#/doc/${encodeURIComponent(d.source || 'cerveau')}/${enc(d.chemin)}`

export interface Lecture<T> { donnee?: T; erreur?: string }
interface Entree { vue: Lecture<any>; brut: string; suivis: Set<() => void>; seq: number; perimee: boolean }
const VIDE: Lecture<never> = {}
const cache = new Map<string, Entree>()
const entree = (chemin: string) => {
  let e = cache.get(chemin)
  if (!e) cache.set(chemin, (e = { vue: VIDE, brut: '', suivis: new Set(), seq: 0, perimee: true }))
  return e
}
export async function relire(chemin: string) {
  const e = entree(chemin), seq = ++e.seq
  e.perimee = false
  let vue: Lecture<any>, brut = ''
  try { const donnee = await api('GET', chemin); brut = JSON.stringify(donnee); vue = { donnee } }
  catch (err: any) { vue = { donnee: e.vue.donnee, erreur: err.message } }
  if (seq !== e.seq || (brut && brut === e.brut && !e.vue.erreur)) return
  if (chemin === '/etat' && vue.donnee) store.etat = vue.donnee
  if (brut) e.brut = brut
  e.vue = vue
  for (const f of [...e.suivis]) f()
}
export function suivre(chemin: string, f: () => void) {
  const e = entree(chemin)
  e.suivis.add(f)
  if (e.perimee) relire(chemin)
  return () => { e.suivis.delete(f) }
}
export const vueDe = <T,>(chemin: string) => (cache.get(chemin)?.vue ?? VIDE) as Lecture<T>
/** Tout ce qui est à l'écran est relu ; le reste le sera à son retour. */
export async function rafraichir() {
  await relire('/etat') // les libellés et les rôles d'abord
  for (const [chemin, e] of [...cache]) {
    if (chemin === '/etat') continue
    if (e.suivis.size) relire(chemin)
    else if (cache.size > 150) cache.delete(chemin)
    else e.perimee = true
  }
}
export function useLecture<T>(chemin: string | null): Lecture<T> {
  const abonner = useCallback((f: () => void) => (chemin ? suivre(chemin, f) : () => {}), [chemin])
  return useSyncExternalStore(abonner, () => (chemin ? vueDe<T>(chemin) : VIDE))
}
export const useEtat = () => useLecture<Etat>('/etat').donnee ?? null

// Valeur partagée hors de React.
export function signal<T>(valeur: T) {
  const suivis = new Set<() => void>()
  const lire = () => valeur, abonner = (f: () => void) => { suivis.add(f); return () => { suivis.delete(f) } }
  return { lire, poser: (v: T) => { valeur = v; for (const f of [...suivis]) f() }, use: () => useSyncExternalStore(abonner, lire) }
}
/** Change à chaque saisie gardée ou rendue : les onglets montrent ce qui n'est pas enregistré. */
export const saisies = signal(0)
for (const m of ['set', 'delete'] as const) {
  const brut = store.drafts[m].bind(store.drafts) as (...a: any[]) => any
  store.drafts[m] = ((...a: any[]) => { const avant = store.drafts.has(a[0]), r = brut(...a); if (avant !== store.drafts.has(a[0])) saisies.poser(saisies.lire() + 1); return r }) as any
}
/** Fichiers relevés par la dernière exécution, par conversation. */
export const releves = signal<Record<string, Fichier[]>>({})

/** Un geste ; en cas d'échec, le message du serveur et « Réessayer ». */
export async function tenter(geste: () => Promise<unknown>): Promise<boolean> {
  try { await geste(); return true }
  catch (e: any) { if (!e.muet) toast(e.message, true, { label: 'Réessayer', run: () => { tenter(geste) } }); return false }
}

// ---------- Saisie en cours : chaque volet protège la sienne ----------
export interface Garde { panneau?: string; modifie: () => boolean; enregistrer: () => void; abandonner: () => void }
let gardes: Garde[] = []
/** Deux fiches côte à côte : chacune a sa garde, Ctrl+S vise celle où l'on a cliqué en dernier. */
export const gardeDe = (panneau: string) => gardes.findLast((x) => x.panneau === panneau) ?? null
export const gardeCourante = () => gardeDe(dernier) ?? gardes.at(-1) ?? null
export function poserGarde(g: Garde) { gardes.push(g); return () => { gardes = gardes.filter((x) => x !== g) } }
let dernier = 'gauche'
for (const e of ['focusin', 'pointerdown']) addEventListener(e, (x) => { dernier = (x.target as Element)?.closest?.('[data-panneau]')?.getAttribute('data-panneau') ?? dernier }, true)
export const Panneau = createContext('gauche')

// ---------- Adresse ----------
export interface Selection { type: string; arg: string; niveau: string }
export const nomCourt = (t: Tache) => t.titre_court || t.titre
export function useNiveaux() {
  const arbre = useLecture<NoeudArbre>('/arbre').donnee
  return useMemo(() => {
    const m = new Map<string, NoeudArbre>()
    const voir = (n: NoeudArbre) => { m.set(n.chemin, n); n.enfants?.forEach(voir) }
    if (arbre) voir(arbre)
    return m
  }, [arbre])
}
export function niveauDe(chemin: string, niveaux: Map<string, NoeudArbre>) {
  const parts = chemin.split('/').slice(0, -1)
  while (parts.length) { if (niveaux.has(parts.join('/'))) return parts.join('/'); parts.pop() }
  return ''
}
export const NOUVELLE = 'gb0.interface'
const PASSAGE = 'gb0.passage' // même clé que l'ancienne interface : les saisies suivent dans les deux sens
export function reprendre() {
  try { for (const [cle, valeur] of JSON.parse(sessionStorage.getItem(PASSAGE)!) || []) store.drafts.set(cle, valeur); sessionStorage.removeItem(PASSAGE) } catch { /* rien à reprendre */ }
}
let cede = false
/** Fichier modifié puis masqué par un changement d'onglet : sa saisie attend en mémoire. */
export const saisieEnAttente = () => !cede && [...store.drafts.keys()].some((c) => /^(note|doc|para|zone):/.test(c))
export function ceder() {
  try { sessionStorage.setItem(PASSAGE, JSON.stringify([...store.drafts])); cede = true } catch { /* saisie trop longue */ }
  location.replace('/' + location.hash)
}

/** Toutes les tâches, closes comprises : la matière du tableau. */
export const TOUTES = '/recents' + q({ closes: 1, limite: 5000 })
