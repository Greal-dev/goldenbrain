import { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react'
import { Group, Panel, Separator, type Layout } from 'react-resizable-panels'
import { Tooltip } from 'radix-ui'
import { Columns2, Columns3, Moon, Search, Settings2, Sun } from 'lucide-react'
import { parseRoute, recall, remember } from '../../gb/web/core.js'
import { aller, gardeCourante, rafraichir, route } from './donnees'
import { lireJson, useSocle } from './socle'
import { Confirmation, Echec, Info, cn } from './composants'
import { Exploration, VUES, type Vue } from './Exploration'
import { FicheNiveau, FicheNote, FicheTache, type Cadre, type Onglet } from './Fiches'
import { Discussion, conversation } from './Discussion'
import { creation } from './creation'

// Le premier affichage ne charge que ce qu'il montre.
const FicheDocument = lazy(() => import('./Document')), Nouveau = lazy(() => import('./Nouveau')), Parametres = lazy(() => import('./Parametres')), Recherche = lazy(() => import('./Recherche'))

export default function Volets() {
  const [vue, setVueBrute] = useState<Vue>(() => { const v = recall('gb0.vue.nouvelle'); return VUES.some((x) => x.id === v) ? v : 'attente' }), [trois, setTroisBrut] = useState(recall('gb0.plan') === '3')
  const [onglet, setOnglet] = useState<Onglet>(() => (parseRoute(location.hash).type === 'parler' ? 'discussion' : 'fiche')), [masque, setMasque] = useState({ exploration: false, discussion: false }), [cherche, setCherche] = useState(false), [regle, setRegle] = useState(false)
  const setVue = (v: Vue) => { setVueBrute(v); remember('gb0.vue.nouvelle', v); setMasque((m) => ({ ...m, exploration: false })) }, setTrois = (t: boolean) => { setTroisBrut(t); remember('gb0.plan', t ? '3' : '2') }
  const parlerRef = useRef<(c: string) => void>(() => {})
  const { etat, erreur, niveaux, hash, sel, cible, theme, setTheme, sombre } = useSocle({ parler: (c) => parlerRef.current(c), jour: () => setVue('attente') })
  const cree = creation.use()
  // Un nouvel élément s'ouvre sur son contenu, sauf quand on demande à parler.
  const voulu = useRef<Onglet | null>(null)
  useEffect(() => { const o = voulu.current ?? (sel.type === 'parler' ? 'discussion' : 'fiche'); voulu.current = null; setOnglet(o); if (o === 'discussion') setMasque((m) => ({ ...m, discussion: false })) }, [hash]) // eslint-disable-line
  const parler = useCallback((c: string) => {
    const h = c.startsWith('d:') ? route('parler', c.slice(2)) : route('tache', c.slice(2))
    setMasque((m) => ({ ...m, discussion: false }))
    if (location.hash === h) setOnglet('discussion'); else { voulu.current = 'discussion'; aller(h) }
  }, [])
  const niveauSel = useRef(sel.niveau); niveauSel.current = sel.niveau
  const vueRef = useRef({ vue, trois, sel }); vueRef.current = { vue, trois, sel }
  const creer = useCallback((niveau?: string) => creation.poser({ genre: 'tache', niveau: niveau ?? niveauSel.current }), [])

  parlerRef.current = parler
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      const ctrl = e.ctrlKey || e.metaKey, saisie = (e.target as Element)?.matches?.('input,textarea,select,[contenteditable=true]'), fenetre = document.querySelector('[role=dialog],[role=menu]:not([hidden])')
      if (ctrl && !e.altKey && e.code === 'KeyS') { e.preventDefault(); gardeCourante()?.enregistrer() }
      else if (ctrl && e.key === 'k') { e.preventDefault(); setCherche((x) => !x) }
      else if (ctrl && !e.altKey && !e.shiftKey && e.code === 'KeyB') { e.preventDefault(); setMasque((m) => ({ ...m, exploration: !m.exploration })) }
      else if (ctrl && !e.altKey && !e.shiftKey && e.code === 'KeyJ') { e.preventDefault(); if (vueRef.current.trois) setMasque((m) => ({ ...m, discussion: !m.discussion })); else setOnglet((o) => (o === 'discussion' ? 'fiche' : 'discussion')) }
      else if (fenetre || e.defaultPrevented) return
      else if (e.key === 'Escape') { if (saisie) (e.target as HTMLElement).blur(); else if (vueRef.current.sel.type !== 'niveau') aller(route('niveau', niveauSel.current)) }
      else if (ctrl || e.altKey || saisie) return
      else if (e.key === '/') { e.preventDefault(); setCherche(true) }
      else if (e.key === 'n') { e.preventDefault(); creer() }
    }
    addEventListener('keydown', f); return () => removeEventListener('keydown', f)
  }, [creer])
  useEffect(() => { if (sel.type === 'parler') setTimeout(() => conversation.courante?.area.focus(), 50) }, [hash, trois]) // eslint-disable-line

  const cadre: Cadre = { deux: !trois, onglet, choisir: setOnglet, cible, parler }, coupe = sel.arg.indexOf('/')
  const fiche = sel.type === 'tache' ? <FicheTache key={hash} id={sel.arg} cadre={cadre} /> : sel.type === 'note' ? <FicheNote key={hash} chemin={sel.arg} niveau={sel.niveau} cadre={cadre} />
    : sel.type === 'doc' ? <FicheDocument key={hash} source={sel.arg.slice(0, coupe)} chemin={sel.arg.slice(coupe + 1)} niveau={sel.niveau} cadre={cadre} /> : <FicheNiveau key={sel.arg} chemin={sel.arg} cadre={cadre} />
  const explo = !masque.exploration, disc = trois && !masque.discussion, plan = `gb0.volets.nouvelle.${trois ? 3 : 2}${explo ? 'e' : ''}${disc ? 'd' : ''}`
  const poignee = <Separator className="w-px bg-trait outline-none data-[separator=active]:bg-action data-[separator=hover]:bg-action focus-visible:bg-action" />
  const rail = 'relative grid size-10 place-items-center rounded-lg text-encre-2 hover:bg-fond-3 hover:text-encre', a_moi = (etat?.a_moi ?? 0) + (etat?.interrompues ?? 0)
  return <Tooltip.Provider delayDuration={400}><div className="flex h-full">
    <nav aria-label="Vues" className="flex w-14 shrink-0 flex-col items-center gap-1 border-r border-trait bg-fond-2 py-2.5">
      {VUES.map(({ id, nom, Icone }) => <Info key={id} texte={nom} cote="right"><button type="button" data-vue={id} aria-label={id === 'attente' && a_moi ? `${nom} : ${a_moi}` : nom} aria-pressed={vue === id && explo} onClick={() => { if (vue === id && explo) setMasque({ ...masque, exploration: true }); else setVue(id) }} className={cn(rail, vue === id && explo && 'bg-action-doux text-action hover:bg-action-doux hover:text-action')}><Icone className="size-5" />
        {id === 'attente' && a_moi > 0 && <span className="absolute -right-0.5 -top-0.5 grid h-4.5 min-w-4.5 place-items-center rounded-full bg-or px-1 text-[11px] font-semibold text-fond">{a_moi > 99 ? '99+' : a_moi}</span>}</button></Info>)}
      <Info texte="Rechercher (Ctrl+K ou /)" cote="right"><button type="button" data-chercher aria-label="Rechercher" onClick={() => setCherche(true)} className={rail}><Search className="size-5" /></button></Info><span className="flex-1" />
      <Info texte={trois ? 'Passer à deux volets' : 'Garder la discussion à l’écran : trois volets'} cote="right"><button type="button" data-plan aria-label={trois ? 'Passer à deux volets' : 'Passer à trois volets'} onClick={() => setTrois(!trois)} className={rail}>{trois ? <Columns2 className="size-5" /> : <Columns3 className="size-5" />}</button></Info>
      <Info texte={sombre ? 'Thème clair' : 'Thème sombre'} cote="right"><button type="button" data-theme aria-label={sombre ? 'Thème clair' : 'Thème sombre'} onClick={() => setTheme(sombre ? 'clair' : 'sombre')} className={rail}>{sombre ? <Sun className="size-5" /> : <Moon className="size-5" />}</button></Info>
      <Info texte="Paramètres, affichage, harnais" cote="right"><button type="button" data-parametres aria-label="Paramètres" onClick={() => setRegle(true)} className={rail}><Settings2 className="size-5" /></button></Info></nav>
    <div className="flex min-w-0 flex-1 flex-col">{erreur && <Echec message={erreur} reessayer={rafraichir} />}<div className="min-h-0 flex-1">
      <Group key={plan} orientation="horizontal" defaultLayout={lireJson<Layout>(plan)} onLayoutChanged={(l) => remember(plan, JSON.stringify(l))}>
        {explo && <><Panel id="exploration" defaultSize={trois ? '26%' : '40%'} minSize={260}><Exploration vue={vue} sel={sel} large={!trois} creer={creer} parler={parler} /></Panel>{poignee}</>}
        {disc && <><Panel id="discussion" defaultSize="33%" minSize={300}><section aria-label="Discussion" className="flex h-full min-h-0 flex-col bg-fond"><header className="flex h-13 shrink-0 items-center border-b border-trait px-5"><h2 className="truncate font-semibold">{sel.type === 'tache' ? 'Discussion avec l’exécutant' : `Responsable : ${sel.niveau.split('/').pop() || 'direction générale'}`}</h2></header><Discussion key={cible} cible={cible} /></section></Panel>{poignee}</>}
        <Panel id="affichage" minSize={360}><Suspense>{niveaux.size || sel.type === 'niveau' ? fiche : null}</Suspense></Panel></Group></div></div>
    <Suspense>{cree && <Nouveau />}{regle && <Parametres ouvert fermer={() => setRegle(false)} theme={theme} setTheme={setTheme} trois={trois} setTrois={setTrois} />}{cherche && <Recherche ouvert fermer={() => setCherche(false)} voir={setVue} />}</Suspense><Confirmation />
  </div></Tooltip.Provider>
}
