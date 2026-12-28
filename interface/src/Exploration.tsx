// Volet de gauche : ce qui attend l'utilisateur, tâches importantes, récentes, toutes, arborescence.
import { Suspense, lazy, useMemo, useState, type ReactNode } from 'react'
import { ArrowDownUp, Bookmark, ChevronDown, Clock, FolderTree, Inbox, ListTodo, Plus, Star } from 'lucide-react'
import { recall, remember } from '../../gb/web/core.js'
import { roleLabel } from '../../gb/web/lists.js'
import { aller, api, q, rafraichir, relire, route, store, tenter, toast, useEtat, useLecture, type Fichier, type Selection, type Tache } from './donnees'
import { Ajout, Attente, Bouton, Choix, Echec, Menu, Vide, cn, confirmer } from './composants'
import { LigneTache, ListeVirtuelle, Pastille, fmtTime, libelle, type Ligne } from './taches'
import { LigneFavori, adresseFavori, type Favori } from './favoris'
import type { Filtre } from './Arbre'

const Arbre = lazy(() => import('./Arbre'))

export type Vue = 'attente' | 'importantes' | 'favoris' | 'recent' | 'toutes' | 'arbre'
export const VUES: { id: Vue; nom: string; Icone: typeof Clock }[] = [
  { id: 'attente', nom: 'À moi de jouer', Icone: Inbox }, { id: 'importantes', nom: 'Importantes', Icone: Star }, { id: 'favoris', nom: 'Fichiers favoris', Icone: Bookmark }, { id: 'recent', nom: 'Récent', Icone: Clock },
  { id: 'toutes', nom: 'Toutes les tâches', Icone: ListTodo }, { id: 'arbre', nom: 'Arborescence', Icone: FolderTree }]
/** L'Atelier garde le nom que porte cette vue dans l'ancienne interface. */
export const nomVue = (v: Vue, dense?: boolean) => (dense && v === 'attente' ? 'Aujourd’hui' : VUES.find((x) => x.id === v)!.nom)
export const libelleRole = roleLabel as (r: string) => string

interface Interrompue { i: number; cible: string; texte: string; quand: string; titre: string }
export interface Jour { attente: Tache[]; a_valider: Tache[]; actives: Tache[]; echeances: Tache[]; routines: Tache[]; routines_en_pause: boolean; a_trier: (Fichier & { cible: string; id: string; titre: string })[]; interrompues: Interrompue[] }
const Titre = ({ nom, n, children }: { nom: string; n?: number; children?: ReactNode }) => <div className="flex h-9 items-end gap-2 px-2 pb-1"><h3 className="text-[13px] font-semibold">{nom}</h3>{n !== undefined && <span className="text-xs text-encre-2">{n}</span>}<span className="ml-auto">{children}</span></div>
export function BoutonsTri({ corps }: { corps: Record<string, unknown> }) {
  const trier = (action: string) => tenter(async () => { await api('POST', '/tri', { ...corps, action }); await rafraichir() })
  return <span className="flex shrink-0 gap-1"><Bouton onClick={() => trier('garder')}>Garder</Bouton><Bouton genre="danger" onClick={() => trier('supprimer')}>Supprimer</Bouton></span>
}
const reglerRoutines = (pause: boolean) => tenter(async () => { await api('POST', '/routines', { pause }); await rafraichir() })
export const basculerRoutines = async (enPause: boolean) => {
  if (!enPause) return reglerRoutines(true)
  if (await confirmer('Reprendre les routines ?', 'Reprendre', 'Elles se déclencheront de nouveau automatiquement.')) reglerRoutines(false)
}
const quand = new Intl.DateTimeFormat('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
export const prochaineFois = (iso?: string | null) => (iso ? quand.format(new Date(iso)) : 'non planifiée')
const adresseDe = (cible: string) => (cible.startsWith('d:') ? route('parler', cible.slice(2)) : route('tache', cible.slice(2)))

// Récence : intertitre, puis heure ou date.
function age(iso: string): [string, string] {
  const d = new Date(iso), n = new Date(), j = (x: Date) => +new Date(x.getFullYear(), x.getMonth(), x.getDate())
  if (isNaN(+d)) return ['Plus ancien', '']
  const jours = Math.round((j(n) - j(d)) / 864e5), h = d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
  if (jours <= 0) return ['Aujourd’hui', h]
  if (jours === 1) return ['Hier', 'hier ' + h]
  const date = d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', ...(d.getFullYear() !== n.getFullYear() && { year: 'numeric' }) })
  if (jours <= (n.getDay() + 6) % 7) return ['Cette semaine', date]
  return [d.getMonth() === n.getMonth() && d.getFullYear() === n.getFullYear() ? 'Ce mois-ci' : 'Plus ancien', date]
}

export function Exploration({ vue, sel, large, dense, creer, parler }: { vue: Vue; sel: Selection; large?: boolean; dense?: boolean; creer: (niveau?: string) => void; parler: (cible: string) => void }) {
  const etat = useEtat(), [filtre, setFiltre] = useState('ouvertes'), [ordre, setOrdre] = useState<'echeance' | 'activite' | 'projet'>('echeance'), [closes, setCloses] = useState(false), [branche, setBrancheBrute] = useState<Filtre>(() => recall('gb0.contenu') || 'tout'), setBranche = (f: Filtre) => { setBrancheBrute(f); remember('gb0.contenu', f) }
  const chemin = { attente: '/aujourdhui', importantes: '/importantes', favoris: '/favoris', recent: '/recents' + q({ closes: closes ? 1 : 0, limite: 1000 }), toutes: '/recents' + q({ closes: 1, limite: 5000 }), arbre: null }[vue]
  const lu = useLecture<any>(chemin), id = sel.type === 'tache' ? sel.arg : ''
  const lignes = useMemo(() => {
    const d = lu.donnee
    if (!d) return null
    const l: Ligne[] = [], tache = (t: Tache, prefixe = '', sous?: ReactNode) => l.push({ cle: prefixe + t.id, tache: t, rendu: <LigneTache t={t} choisie={t.id === id} sous={sous} large={large} dense={dense} /> })
    const titre = (nom: string, n?: number, fin?: ReactNode) => l.push({ cle: '#' + nom, hauteur: 36, rendu: <Titre nom={nom} n={n}>{fin}</Titre> })
    if (vue === 'attente') {
      const j = d as Jour
      if (j.interrompues.length) {
        titre('Interrompues', j.interrompues.length)
        const agir = (i: number, action: string) => tenter(async () => { await api('POST', '/reprise', { i, action }); await rafraichir() })
        for (const x of j.interrompues) l.push({ cle: 'i:' + x.i + x.quand, hauteur: 96, rendu: <div className="rounded-lg bg-or-doux p-2.5 text-or-encre"><button type="button" className="block w-full text-left" title={x.texte} onClick={() => parler(x.cible)}><span className="flex gap-2"><strong className="min-w-0 flex-1 truncate font-medium">{x.titre}</strong><time className="text-xs">{fmtTime(x.quand)}</time></span><span className="block truncate text-xs">{x.texte}</span></button>
          <span className="mt-2 flex gap-1"><Bouton onClick={() => agir(x.i, 'relancer')}>Relancer</Bouton><Bouton genre="danger" onClick={async () => { if (await confirmer('Écarter cette exécution interrompue ?', 'Écarter', 'Elle ne sera pas relancée.', true)) agir(x.i, 'ecarter') }}>Écarter</Bouton></span></div> })
      }
      for (const [nom, k, ts] of [['Attend ma réponse', 'a', j.attente], ['À valider', 'v', j.a_valider], ['En cours d’exécution', 'e', j.actives], ['Échéances', 'd', j.echeances]] as const)
        if (ts.length) { titre(nom, ts.length); for (const t of ts) tache(t, k) }
      if (j.a_trier.length) {
        titre('Fichiers à trier', j.a_trier.length)
        for (const f of j.a_trier) l.push({ cle: 'f:' + f.cible + f.chemin, hauteur: 60, rendu: <div className="flex items-center gap-2 px-2 py-1.5"><span className="min-w-0 flex-1"><code className="block truncate font-mono text-xs" title={f.chemin}>{f.chemin}</code><a className="block truncate text-xs text-encre-2 hover:underline" href={adresseDe(f.cible)}>{f.titre}</a></span><BoutonsTri corps={{ cible: f.cible, chemin: f.chemin }} /></div> })
      }
      if (j.routines.length || j.routines_en_pause) {
        titre('Routines', j.routines.length, <Bouton genre="nu" className="h-7" onClick={() => basculerRoutines(j.routines_en_pause)}>{j.routines_en_pause ? 'Reprendre' : 'Mettre en pause'}</Bouton>)
        if (j.routines_en_pause) l.push({ cle: 'pause', hauteur: 40, rendu: <p role="alert" className="rounded-lg bg-or-doux px-3 py-2 text-or-encre">Routines en pause : aucun déclenchement.</p> })
        for (const t of j.routines) tache(t, 'r', `${prochaineFois(t.prochaine)}, ${t.niveau.split('/').pop() || 'racine'}`)
      }
      return l
    }
    if (vue === 'favoris') return (d.fichiers as Favori[]).map((f) => ({ cle: f.source + '|' + f.chemin, hauteur: dense ? 30 : 52, rendu: <LigneFavori f={f} choisie={location.hash === adresseFavori(f)} dense={dense} /> }))
    const ts = d.taches as Tache[]
    if (vue === 'recent') { let g = ''; for (const t of ts) { const [nom, h] = age(t.activite), n = t.active ? 'Aujourd’hui' : nom; if (n !== g) titre((g = n)); tache(t, '', `${t.niveau.split('/').pop() || 'racine'}${h && ', ' + h}`) } }
    else if (vue === 'toutes') {
      const cle = (t: Tache) => (ordre === 'echeance' ? t.echeance || '9' : t.niveau), choix = ts.filter((t) => filtre === 'tout' || (filtre === 'ouvertes' ? t.groupe !== 'clos' && !t.reportee : t.statut === filtre))
      for (const t of ordre === 'activite' ? choix : choix.sort((a, b) => cle(a).localeCompare(cle(b)))) tache(t)
    } else for (const t of ts) tache(t)
    return l
  }, [lu.donnee, vue, sel, large, dense, filtre, ordre]) // eslint-disable-line
  const ORDRES = { echeance: 'Échéance', activite: 'Activité', projet: 'Projet' }, nomFiltre = filtre === 'ouvertes' ? 'Ouvertes' : filtre === 'tout' ? 'Tous les statuts' : libelle(etat, filtre)
  const voirCloses = <label className="flex cursor-pointer items-center gap-2 text-[13px] text-encre-2"><input type="checkbox" checked={closes} onChange={(e) => setCloses(e.target.checked)} className="size-4 accent-(--action)" />Closes</label>
  const brouillon = 'new:note:' + sel.niveau
  return <section id="exploration" aria-label="Exploration" className="flex h-full min-h-0 flex-col bg-fond-2">
    {dense ? <header className="flex h-8 shrink-0 items-center gap-1 pl-3 pr-1"><h2 className="min-w-0 flex-1 truncate font-semibold">{nomVue(vue, true)}</h2>{vue === 'arbre' && (branche === 'tout' || branche === 'taches') && voirCloses}<Bouton genre="nu" className="size-6 px-0" aria-label="Nouveau (n)" title="Nouveau (n)" onClick={() => creer()}><Plus /></Bouton></header>
    : <header className="flex h-13 shrink-0 items-center gap-2 pl-4 pr-3"><h2 className="truncate text-[17px] font-semibold tracking-tight">{nomVue(vue)}</h2>
      </header>}
    <div className="shrink-0 px-3 py-2"><Bouton genre="plein" data-nouvelle-tache className="w-full justify-center" title="Nouvelle tâche, note, routine ou projet (n)" onClick={() => creer()}><Plus />Nouvelle tâche</Bouton></div>
    {vue === 'toutes' && <div className="flex items-center gap-1 px-3 pb-2">
      <Menu declencheur={<Bouton>{nomFiltre}<ChevronDown /></Bouton>}><Choix actif={filtre === 'ouvertes'} onSelect={() => setFiltre('ouvertes')}>Ouvertes</Choix><Choix actif={filtre === 'tout'} onSelect={() => setFiltre('tout')}>Tous les statuts</Choix>
        {etat?.statuts.map((s) => <Choix key={s.valeur} actif={filtre === s.valeur} onSelect={() => setFiltre(s.valeur)}><Pastille statut={s.valeur} groupe={s.groupe} />{s.libelle}</Choix>)}</Menu>
      <Menu declencheur={<Bouton genre="nu" aria-label={'Trier par : ' + ORDRES[ordre]}><ArrowDownUp />{ORDRES[ordre]}</Bouton>}>{(Object.keys(ORDRES) as (keyof typeof ORDRES)[]).map((o) => <Choix key={o} actif={ordre === o} onSelect={() => setOrdre(o)}>{ORDRES[o]}</Choix>)}</Menu>
      <span className="ml-auto truncate pl-1 text-xs text-encre-2">{lignes?.length.toLocaleString('fr-FR')} tâches</span></div>}
    {vue === 'recent' && <div className="px-4 pb-2">{voirCloses}</div>}
    {vue === 'arbre' && <div className={cn('space-y-2 px-3 pb-2', dense && 'px-2 pb-1')}><div className="flex flex-wrap items-center gap-x-2 gap-y-1"><div role="radiogroup" aria-label="Contenu" className={cn('flex rounded-md bg-fond-3 p-0.5', dense && 'w-full')}>
      {([['tout', 'Tout'], ['taches', 'Tâches'], ['notes', 'Notes'], ['documents', 'Docs']] as [Filtre, string][]).map(([f, nom]) => <button key={f} type="button" role="radio" aria-checked={branche === f} onClick={() => setBranche(f)} data-contenu={f} className={cn('h-7 rounded px-2 text-[13px] text-encre-2', dense && 'h-5.5 flex-1 px-0 text-xs', branche === f && 'bg-fond font-medium text-encre shadow-sm')}>{nom}</button>)}</div>{!dense && (branche === 'tout' || branche === 'taches') && voirCloses}</div>
      {branche === 'notes' && <Ajout key={brouillon} invite={'Nouvelle note dans ' + (sel.niveau.split('/').pop() || 'la direction générale')} memoire={{ get: () => store.drafts.get(brouillon) || '', set: (v) => store.drafts.set(brouillon, v) }} envoyer={(titre) => tenter(async () => { const { chemin: c } = await api('POST', '/note', { dossier: sel.niveau, titre }); store.drafts.delete(brouillon); await rafraichir(); aller(route('note', c)); toast('Note créée') })} />}</div>}
    {lu.erreur && <Echec message={lu.erreur} reessayer={() => relire(chemin!)} />}
    {vue === 'arbre' ? <Suspense fallback={<Attente n={8} />}><Arbre key={branche} dense={dense} filtre={branche} closes={closes} sel={sel} creer={creer} /></Suspense> : !lignes ? !lu.erreur && <Attente n={8} /> : lignes.length ? <ListeVirtuelle key={vue + filtre + ordre} lignes={lignes} />
      : <Vide>{{ attente: 'Rien ne vous attend : créez une tâche ou parlez à la direction générale.', importantes: 'Aucune tâche importante : cliquez sur l’étoile à gauche d’un titre.', favoris: 'Aucun fichier favori : cliquez sur le marque-page d’une note ou d’un document.', recent: 'Aucune tâche récente.', toutes: 'Aucune tâche dans cette sélection.', arbre: '' }[vue]}</Vide>}
  </section>
}
