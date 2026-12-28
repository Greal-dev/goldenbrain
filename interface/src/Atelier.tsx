// Atelier : interface dense pour qui travaille au clavier. Onglets, tableau, problèmes à traiter, barre d'état, commandes.
import { Fragment, Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Group, Panel, Separator, type Layout } from 'react-resizable-panels'
import { Tooltip } from 'radix-ui'
import { Plus, ArrowLeftToLine, Bookmark, CalendarDays, Columns2, FileText, Folder, FolderTree, MessageSquare, PanelBottom, Paperclip, Search, Star, Settings2, Table2, X } from 'lucide-react'
import { recall, remember } from '../../gb/web/core.js'
import { aller, api, Panneau, gardeCourante, gardeDe, niveauDe, nomCourt, TOUTES, rafraichir, route, saisies, store, tenter, useLecture, type Selection, type Tache } from './donnees'
import { COQUES, choisirCoque, lireJson, quitterLibrement, useSocle } from './socle'
import { Attente, Bouton, Choix, ChoixDanger, Confirmation, Echec, Info, Trait, cn, confirmer } from './composants'
import { BoutonsTri, Exploration, basculerRoutines, prochaineFois, type Jour, type Vue } from './Exploration'
import { estFavori, marquer, useFavoris } from './favoris'
import { FicheNiveau, FicheNote, FicheTache, supprimerFichier, supprimerTache, validerTache, type Cadre, type Onglet } from './Fiches'
import { Discussion, conversation } from './Discussion'
import { Pastille, finie, fmtTime, dans } from './taches'
import { Tableau, champFiltre } from './Tableau'
import { creation } from './creation'
import { MenuOnglets } from './Onglets'
import type { Commande } from './Recherche'

const FicheDocument = lazy(() => import('./Document')), Nouveau = lazy(() => import('./Nouveau')), Parametres = lazy(() => import('./Parametres')), Recherche = lazy(() => import('./Recherche'))
import { toast } from './donnees'
const ACCUEIL = '#/recents', CLE = 'gb0.atelier.onglets'
interface Ouvert { hash: string; fixe: boolean }
const canon = (h: string) => (!h || h === '#/' ? ACCUEIL : h.replace(/^#\/parler\b/, '#/niveau'))
const cleSaisie = (s: Selection) => (s.type === 'tache' || s.type === 'note' ? ['note:' + s.arg] : s.type === 'doc' ? ['doc:' + s.arg, 'para:' + s.arg] : [])
const lireHash = (h: string): Selection => { const m = /^#\/(\w+)\/?(.*)$/.exec(h), arg = (m?.[2] ?? '').split('/').map((x) => { try { return decodeURIComponent(x) } catch { return x } }).join('/'); return { type: m?.[1] ?? '', arg, niveau: '' } }

/** Ce qui demande un geste, une ligne chacun, comme la liste des problèmes d'un éditeur de code. */
function ATraiter({ jour, onglet }: { jour?: Jour; onglet: 'traiter' | 'fichiers' | 'cours' | 'routines' }) {
  if (!jour) return <Attente n={3} />
  const L = ({ genre, ton, titre, lieu, href, fin }: { genre: string; ton: string; titre: string; lieu: string; href?: string; fin?: ReactNode }) => <li className="flex h-7 items-center [contain-intrinsic-size:auto_28px] [content-visibility:auto] gap-2 px-3 hover:bg-fond-2"><span className={cn('w-24 shrink-0 text-xs', ton)}>{genre}</span><a href={href} title={titre} className="min-w-0 flex-1 truncate">{titre} <span className="pl-2 text-xs text-encre-2">{lieu}</span></a>{fin}</li>
  const agir = (i: number, action: string) => tenter(async () => { await api('POST', '/reprise', { i, action }); await rafraichir() })
  const tache = (t: Tache, genre: string, ton: string, fin?: ReactNode) => <L key={genre + t.id} genre={genre} ton={ton} titre={nomCourt(t)} lieu={t.niveau || 'racine'} href={route('tache', t.id)} fin={fin} />
  const l = onglet === 'fichiers' ? jour.a_trier.map((f) => <L key={'f' + f.cible + f.chemin} genre="Fichier créé" ton="text-or-encre" titre={f.chemin} lieu={f.titre} href={f.cible.startsWith('t:') ? route('tache', f.cible.slice(2)) : route('parler', f.cible.slice(2))} fin={<BoutonsTri corps={{ cible: f.cible, chemin: f.chemin }} />} />) : onglet === 'cours' ? jour.actives.map((t) => tache(t, 'Agent actif', 'text-action')) : onglet === 'routines' ? jour.routines.map((t) => tache(t, 'Routine', 'text-encre-2', <span className="text-xs text-encre-2">{prochaineFois(t.prochaine)}</span>)) : [
    ...jour.interrompues.map((x) => <L key={'i' + x.i} genre="Interrompue" ton="text-danger" titre={x.titre} lieu={fmtTime(x.quand)} href={x.cible.startsWith('t:') ? route('tache', x.cible.slice(2)) : route('parler', x.cible.slice(2))} fin={<><Bouton className="h-6" onClick={() => agir(x.i, 'relancer')}>Relancer</Bouton><Bouton genre="danger" className="h-6" onClick={async () => { if (await confirmer('Écarter cette exécution interrompue ?', 'Écarter', 'Elle ne sera pas relancée.', true)) agir(x.i, 'ecarter') }}>Écarter</Bouton></>} />),
    ...jour.attente.map((t) => tache(t, 'Question', 'text-or-encre')), ...jour.a_valider.map((t) => tache(t, 'À valider', 'text-or-encre')),
    ...jour.echeances.filter((t) => t.echeance < new Date().toLocaleDateString('sv')).map((t) => tache(t, 'En retard', 'text-danger'))]
  return l.length ? <ul className="py-1">{l}</ul> : <p className="px-3 py-3 text-encre-2">{{ traiter: 'Rien à traiter.', fichiers: 'Aucun fichier à trier.', cours: 'Aucun agent au travail.', routines: 'Aucune routine active.' }[onglet]}</p>
}

export default function Atelier() {
  const parlerRef = useRef<(c: string) => void>(() => {}), [bas, setBas] = useState<'' | 'traiter' | 'fichiers' | 'cours' | 'routines'>(() => recall('gb0.atelier.bas') ?? 'traiter')
  const { etat, erreur, niveaux, hash, sel, cible, theme, setTheme, sombre } = useSocle({ parler: (c) => parlerRef.current(c), jour: () => voir('attente'), vide: ACCUEIL })
  const actif = canon(hash), toutes = useLecture<{ taches: Tache[] }>(TOUTES).donnee?.taches, jour = useLecture<Jour>('/aujourdhui').donnee
  const parId = useMemo(() => new Map(toutes?.map((t) => [t.id, t])), [toutes])
  const [onglets, setOnglets] = useState<Ouvert[]>(() => (lireJson<Ouvert[]>(CLE) ?? []).filter((o) => o.hash !== ACCUEIL)), [explo, setExplo] = useState(recall('gb0.atelier.explo') !== 'non'), [disc, setDisc] = useState(recall('gb0.atelier.disc') === 'oui')
  const [lateral, setLateral] = useState<Vue>(() => recall('gb0.atelier.lateral') || 'arbre'), favoris = useFavoris(), [cherche, setCherche] = useState(false), [regle, setRegle] = useState(false), [vues, setVues] = useState<Record<string, Onglet>>({}), [cote, setCote] = useState<string>(() => recall('gb0.atelier.cote') ?? ''), avant = useRef(ACCUEIL), cree = creation.use()
  saisies.use()
  const sale = (h: string) => cleSaisie(lireHash(h)).some((k) => store.drafts.has(k))
  useEffect(() => { quitterLibrement(true); return () => quitterLibrement(false) }, [])
  useEffect(() => { remember(CLE, JSON.stringify(onglets)) }, [onglets])
  useEffect(() => { remember('gb0.atelier.bas', bas); remember('gb0.atelier.explo', explo ? 'oui' : 'non'); remember('gb0.atelier.disc', disc ? 'oui' : 'non'); remember('gb0.atelier.cote', cote); remember('gb0.atelier.lateral', lateral) }, [bas, explo, disc, cote, lateral])
  // Un clic ouvre un aperçu, remplacé par le suivant ; double-clic ou saisie en cours le gardent.
  useEffect(() => {
    // L'élément du second volet passe devant : les deux échangent leur place.
    const quitte = avant.current; avant.current = actif
    if (actif === cote) { const reste = quitte !== actif && onglets.some((o) => o.hash === quitte); setCote(reste ? quitte : ''); if (reste) fixer(quitte) }
    if (actif !== ACCUEIL) setOnglets((l) => { if (l.some((o) => o.hash === actif)) return l; const i = l.findIndex((o) => !o.fixe && !sale(o.hash)), n = { hash: actif, fixe: false }; return i < 0 ? [...l, n] : l.map((o, k) => (k === i ? n : o)) })
    if (/^#\/parler\b/.test(hash)) { setDisc(true); setTimeout(() => conversation.courante?.area.focus(), 60) }
  }, [hash]) // eslint-disable-line
  const parler = useCallback((c: string) => { setDisc(true); aller(c.startsWith('d:') ? route('parler', c.slice(2)) : route('tache', c.slice(2))); setTimeout(() => conversation.courante?.area.focus(), 80) }, [])
  parlerRef.current = parler
  const fermer = async (h: string) => {
    if (h === ACCUEIL) return
    if (sale(h)) { if (!await confirmer('Fermer sans enregistrer ?', 'Fermer', 'Les modifications de cet onglet seront perdues.', true)) return; if (h === actif || h === cote) gardeDe(h === actif ? 'gauche' : 'droite')?.abandonner(); for (const k of cleSaisie(lireHash(h))) store.drafts.delete(k) }
    retirer(h)
  }
  /** L'onglet qui prend la place de h dans le volet principal. */
  const suivant = (h: string) => { const l = onglets.filter((o) => o.hash === h || o.hash !== cote), i = l.findIndex((o) => o.hash === h); return (l[i + 1] ?? l[i - 1])?.hash ?? ACCUEIL }
  const retirer = (h: string) => { setOnglets((l) => l.filter((o) => o.hash !== h)); if (h === cote) setCote(''); if (h === actif) aller(suivant(h)) }
  const aCote = (brut: string) => {
    const h = canon(brut)
    if (h === ACCUEIL) return
    setOnglets((l) => (l.some((o) => o.hash === h) ? l.map((o) => (o.hash === h ? { ...o, fixe: true } : o)) : [...l, { hash: h, fixe: true }]))
    setCote(h)
    // Trois colonnes de texte ne tiennent pas sur un écran de portable : la discussion devient un onglet du second volet.
    if (innerWidth < 1600) setDisc(false)
    if (h === actif) aller(suivant(h))
  }
  const supprimer = (id: string) => supprimerTache(id, () => { const h = canon(route('tache', id)); for (const k of cleSaisie(lireHash(h))) store.drafts.delete(k); retirer(h) })
  /** Note ou document d'une adresse ; rien pour une tâche, un dossier ou un fichier du poste. */
  const fichierDe = (h: string) => { const s = lireHash(h), i = s.arg.indexOf('/'); return s.type === 'note' ? { source: 'cerveau', chemin: s.arg } : s.type === 'doc' && s.arg.slice(0, i) !== 'poste' ? { source: s.arg.slice(0, i), chemin: s.arg.slice(i + 1) } : null }
  const oublier = (h: string) => { for (const k of cleSaisie(lireHash(h))) store.drafts.delete(k); retirer(canon(h)) }
  const supprimerDoc = (h: string) => { const f = fichierDe(h); if (f) supprimerFichier(f.chemin, f.source, () => oublier(h)) }
  const fixer = (h: string) => setOnglets((l) => l.map((o) => (o.hash === h ? { ...o, fixe: true } : o)))
  /** Garde l'élément dans son propre onglet ; « devant » l'affiche aussitôt. */
  const ouvrir = (h: string, devant: boolean) => {
    const c = canon(h)
    setOnglets((l) => (l.some((o) => o.hash === c) ? l.map((o) => (o.hash === c ? { ...o, fixe: true } : o)) : [...l, { hash: c, fixe: true }]))
    if (devant) aller(h)
  }
  const fermerAutres = (h: string) => { setOnglets((l) => l.filter((o) => o.hash === h || sale(o.hash))); if (cote && cote !== h && !sale(cote)) setCote(''); if (actif !== h && cote !== h && !sale(actif)) aller(h); else if (cote === h && !sale(actif)) aller(ACCUEIL) }
  const rang = (i: number) => { const h = [ACCUEIL, ...onglets.map((o) => o.hash)][i]; if (h) aller(h) }
  const voisin = (d: number) => { const l = [ACCUEIL, ...onglets.map((o) => o.hash).filter((h) => h !== cote || h === actif)]; aller(l[(l.indexOf(actif) + d + l.length) % l.length]) }
  const nomDe = (h: string) => { const s = lireHash(h); return s.type === 'tache' ? (parId.get(s.arg) ? nomCourt(parId.get(s.arg)!) : s.arg.split('/').pop()!) : s.type === 'niveau' ? s.arg.split('/').pop() || etat?.cerveau.nom || 'Racine' : s.arg.split('/').pop()! }
  const icone = (h: string) => { const s = lireHash(h), t = parId.get(s.arg), c = 'size-3.5 shrink-0 text-encre-3'; return s.type === 'tache' ? <Pastille statut={t?.statut ?? ''} groupe={t?.groupe} active={t?.active} /> : s.type === 'niveau' ? <Folder className={c} /> : s.type === 'note' ? <FileText className={c} /> : <Paperclip className={c} /> }

  const niveauSel = useRef(''); niveauSel.current = sel.niveau
  const creer = useCallback((niveau?: string) => creation.poser({ genre: 'tache', niveau: niveau ?? niveauSel.current }), [])
  const voir = (v: Vue) => { setLateral(v); setExplo(true) }
  const filtrer = (f: string) => { champFiltre.poser(f); aller(ACCUEIL) }
  const courante = sel.type === 'tache' ? parId.get(sel.arg) : undefined
  const changer = (c: Record<string, string>) => tenter(async () => { await api('PATCH', '/tache', { id: courante!.id, ...c }); await rafraichir() })
  const commandes: Commande[] = [
    ...(courante ? [
      ...etat!.statuts.filter((s) => s.valeur !== courante.statut && s.valeur !== etat!.roles.valide).map((s) => ({ nom: `Statut : ${s.libelle}`, faire: () => { changer({ statut: s.valeur }) } })),
      ...(finie(etat, courante) ? [] : [{ nom: courante.importante ? 'Retirer des tâches importantes' : 'Marquer comme importante', faire: () => { changer({ importante: courante.importante ? '' : 'oui' }) } }]),
      ...['haute', 'basse', ''].filter((p) => p !== courante.priorite).map((p) => ({ nom: 'Priorité : ' + (p || 'aucune'), faire: () => { changer({ priorite: p }) } })),
      ...(courante.active ? [] : [{ nom: 'Confier la tâche à l’agent', faire: () => { tenter(async () => { await api('POST', '/message', { cible: 't:' + courante.id, texte: 'Traite la tâche.' }); setDisc(true); await rafraichir() }) } }]),
      { nom: 'Supprimer la tâche…', faire: () => { supprimer(courante.id) } }] : []),
    ...(fichierDe(actif) ? [{ nom: 'Supprimer le fichier…', faire: () => supprimerDoc(actif) }] : []),
    ...(cote ? [{ nom: 'Fermer le second volet', touche: 'c', faire: () => setCote('') }] : actif !== ACCUEIL ? [{ nom: 'Mettre cet onglet à côté', touche: 'c', faire: () => aCote(actif) }] : []),
    { nom: 'Nouveau : tâche, note, routine ou projet', touche: 'n', faire: () => creer() }, { nom: 'Filtrer le tableau', touche: '/', faire: () => { aller(ACCUEIL); setTimeout(() => champFiltre.courant?.focus(), 60) } },
    { nom: 'Voir ce qui m’attend', faire: () => filtrer('est:amoi') }, { nom: 'Voir les retards', faire: () => filtrer('est:retard') }, { nom: 'Voir les tâches importantes', faire: () => filtrer('est:ouvert est:important') }, { nom: 'Voir les agents au travail', faire: () => filtrer('est:actif') },
    { nom: 'Volet : aujourd’hui', faire: () => voir('attente') }, { nom: 'Volet : tâches importantes', faire: () => voir('importantes') }, { nom: 'Volet : fichiers favoris', faire: () => voir('favoris') }, { nom: 'Volet : arborescence', faire: () => voir('arbre') },
    { nom: 'Voir ce projet dans le tableau', faire: () => filtrer(`est:ouvert projet:"${sel.niveau}"`) }, { nom: 'Parler au responsable de ce niveau', faire: () => parler('d:' + sel.niveau) },
    { nom: 'Volet de gauche : afficher ou masquer', touche: 'Ctrl+B', faire: () => setExplo((x) => !x) }, { nom: 'Discussion : afficher ou masquer', touche: 'Ctrl+J', faire: () => setDisc((x) => !x) }, { nom: 'Panneau du bas : afficher ou masquer', touche: 'b', faire: () => setBas((x) => (x ? '' : 'traiter')) },
    { nom: 'Onglet suivant', touche: ']', faire: () => voisin(1) }, { nom: 'Onglet précédent', touche: '[', faire: () => voisin(-1) }, { nom: 'Fermer l’onglet', touche: 'w', faire: () => { fermer(actif) } }, { nom: 'Garder cet onglet ouvert', faire: () => fixer(actif) }, { nom: 'Fermer les autres onglets', faire: () => fermerAutres(actif) },
    { nom: etat?.routines_en_pause ? 'Reprendre les routines' : 'Mettre les routines en pause', faire: () => { basculerRoutines(!!etat?.routines_en_pause) } }, { nom: sombre ? 'Thème clair' : 'Thème sombre', faire: () => setTheme(sombre ? 'clair' : 'sombre') }, { nom: 'Paramètres', faire: () => setRegle(true) },
    ...COQUES.filter((c) => c.id !== 'atelier' && c.id !== 'ancienne').map((c) => ({ nom: 'Interface : ' + c.nom, faire: () => choisirCoque(c.id as 'volets') }))]
  const geste = useRef<(e: KeyboardEvent) => void>(() => {})
  geste.current = (e) => {
    const ctrl = e.ctrlKey || e.metaKey, saisie = (e.target as Element)?.matches?.('input,textarea,select,[contenteditable=true]')
    if (ctrl && !e.altKey && e.code === 'KeyS') { e.preventDefault(); gardeCourante()?.enregistrer() }
    else if (ctrl && e.key.toLowerCase() === 'k') { e.preventDefault(); setCherche((x) => !x) }
    else if (ctrl && !e.shiftKey && !e.altKey && e.code === 'KeyB') { e.preventDefault(); setExplo((x) => !x) }
    else if (ctrl && !e.shiftKey && !e.altKey && e.code === 'KeyJ') { e.preventDefault(); setDisc((x) => !x) }
    else if (e.defaultPrevented || document.querySelector('[role=dialog],[role=menu]:not([hidden])')) return
    else if (e.key === 'Escape' && saisie) (e.target as HTMLElement).blur()
    else if (e.altKey && !ctrl && /^Digit[1-9]$/.test(e.code)) { e.preventDefault(); rang(+e.code.slice(5) - 1) }
    else if (ctrl || e.altKey || saisie) return
    else if (e.key === 'Escape') aller(ACCUEIL)
    else if (e.key === '/') { e.preventDefault(); aller(ACCUEIL); setTimeout(() => champFiltre.courant?.focus(), 40) }
    else if (e.key === 'n') { e.preventDefault(); creer() } else if (e.key === 'w') fermer(actif); else if (e.key === ']') voisin(1); else if (e.key === '[') voisin(-1); else if (e.key === 'c') { if (cote) setCote(''); else aCote(actif) } else if (e.key === 'b') setBas((x) => (x ? '' : 'traiter'))
  }
  useEffect(() => { const f = (e: KeyboardEvent) => geste.current(e); addEventListener('keydown', f); return () => removeEventListener('keydown', f) }, [])
  useEffect(() => { if (actif === ACCUEIL) document.querySelector<HTMLElement>('[data-tableau]')?.focus({ preventScroll: true }) }, [actif, !!toutes])

  const reporter = (id: string, reporte: string) => tenter(async () => { await api('PATCH', '/tache', { id, reporte }); toast('Tâche reportée'); await rafraichir() })
  const menuDe = (h: string, onglet: boolean) => {
    const s = lireHash(h), touche = (t: string) => <kbd className="ml-auto pl-6 text-xs text-encre-2">{t}</kbd>
    if (onglet) return <>{!onglets.find((o) => o.hash === h)?.fixe && <Choix onSelect={() => fixer(h)}>Garder ouvert{touche('Double-clic')}</Choix>}{h === cote ? <Choix onSelect={() => setCote('')}>Fermer le second volet{touche('c')}</Choix> : <Choix onSelect={() => aCote(h)}>Mettre à côté{touche('c')}</Choix>}<Choix onSelect={() => { fermer(h) }}>Fermer{touche('Clic molette')}</Choix><Choix onSelect={() => fermerAutres(h)}>Fermer les autres</Choix>{s.type === 'tache' && <><Trait /><ChoixDanger onSelect={() => { supprimer(s.arg) }}>Supprimer la tâche…</ChoixDanger></>}{fichierDe(h) && <><Trait /><ChoixDanger onSelect={() => supprimerDoc(h)}>Supprimer le fichier…</ChoixDanger></>}</>
    return <><Choix onSelect={() => ouvrir(h, true)}>Ouvrir dans un nouvel onglet</Choix><Choix onSelect={() => ouvrir(h, false)}>Ouvrir en arrière-plan{touche('Clic molette')}</Choix><Choix onSelect={() => aCote(h)}>Ouvrir à côté</Choix>
      {(s.type === 'niveau' || s.type === 'parler') && <><Trait /><Choix onSelect={() => filtrer(s.arg ? `est:ouvert projet:"${s.arg}"` : 'est:ouvert')}>Voir ses tâches dans le tableau</Choix><Choix onSelect={() => creer(s.arg)}>Créer ici…</Choix><Choix onSelect={() => parler('d:' + s.arg)}>Parler au responsable</Choix></>}
      {(s.type === 'note' || s.type === 'doc') && <><Trait />{(() => { const i = s.arg.indexOf('/'), [source, chemin] = s.type === 'note' ? ['cerveau', s.arg] : [s.arg.slice(0, i), s.arg.slice(i + 1)], on = estFavori(favoris, chemin, source); return <Choix onSelect={() => { marquer(chemin, source, !on) }}>{on ? 'Retirer des fichiers favoris' : 'Ajouter aux fichiers favoris'}</Choix> })()}{fichierDe(h) && <><Trait /><ChoixDanger onSelect={() => supprimerDoc(h)}>Supprimer le fichier…</ChoixDanger></>}</>}
      {s.type === 'tache' && <><Trait /><Choix onSelect={() => { ouvrir(h, false); parler('t:' + s.arg) }}>Ouvrir avec sa discussion</Choix><Choix onSelect={() => reporter(s.arg, dans(1))}>Reporter à demain</Choix><Choix onSelect={() => reporter(s.arg, dans(7))}>Reporter d’une semaine</Choix><Trait /><ChoixDanger onSelect={() => { supprimer(s.arg) }}>Supprimer la tâche…</ChoixDanger></>}</>
  }
  /** La fiche d'une adresse, dans le volet principal ou à côté. */
  const fiche = (h: string, droite: boolean) => {
    const lu = droite ? lireHash(h) : sel, coupe = lu.arg.indexOf('/'), niveau = !droite || lu.type === 'niveau' ? (droite ? lu.arg : sel.niveau) : niveauDe(lu.type === 'doc' ? lu.arg.slice(coupe + 1) : lu.arg, niveaux)
    const choisir = (o: Onglet) => setVues((v) => ({ ...v, [h]: o }))
    const cadre: Cadre = { deux: droite, onglet: vues[h] ?? 'fiche', choisir, cible: droite ? (lu.type === 'tache' ? 't:' + lu.arg : 'd:' + niveau) : cible, parler: droite ? () => choisir('discussion') : parler, fichierSupprime: () => oublier(h), nom: droite ? 'Second volet' : undefined, supprimee: (id) => { for (const k of cleSaisie(lireHash(h))) store.drafts.delete(k); retirer(canon(route('tache', id))) } }
    return lu.type === 'tache' ? <FicheTache key={h} id={lu.arg} cadre={cadre} /> : lu.type === 'note' ? <FicheNote key={h} chemin={lu.arg} niveau={niveau} cadre={cadre} />
      : lu.type === 'doc' ? <FicheDocument key={h} source={lu.arg.slice(0, coupe)} chemin={lu.arg.slice(coupe + 1)} niveau={niveau} cadre={cadre} /> : <FicheNiveau key={h} chemin={lu.arg} cadre={cadre} />
  }
  const montreCote = !!cote && cote !== actif
  const n = { traiter: jour ? jour.interrompues.length + jour.attente.length + jour.a_valider.length  + jour.echeances.filter((t) => t.echeance < new Date().toLocaleDateString('sv')).length : 0, fichiers: jour?.a_trier.length ?? 0, cours: etat?.actives.length ?? 0, routines: jour?.routines.length ?? 0 }
  const v = <Separator className="w-px bg-trait outline-none data-[separator=active]:bg-action data-[separator=hover]:bg-action focus-visible:bg-action" />, h = <Separator className="h-px bg-trait outline-none data-[separator=active]:bg-action data-[separator=hover]:bg-action focus-visible:bg-action" />
  const plan = `gb0.volets.atelier.${explo ? 'e' : ''}${disc ? 'd' : ''}`, rail = (nom: string, Icone: typeof X, on: boolean, faire: () => void, id: string) => <Info texte={nom} cote="right"><button type="button" data-rail={id} aria-label={nom} aria-pressed={on} onClick={faire} className={cn('grid h-10 w-full place-items-center border-l-2 border-transparent text-encre-3 hover:text-encre', on && 'border-action text-encre')}><Icone className="size-5" /></button></Info>
  const pied = 'flex h-full items-center gap-1.5 px-2 hover:bg-fond-3', profil = etat?.profils.find((p) => p.defaut)
  return <Tooltip.Provider delayDuration={400}><div className="flex h-full flex-col"><div className="flex min-h-0 flex-1">
    <nav aria-label="Panneaux" className="flex w-11 shrink-0 flex-col border-r border-trait bg-fond-2 py-1">{rail('Nouvelle tâche (n)', Plus, false, () => creer(), 'nouvelle')}{rail('Tableau des tâches', Table2, actif === ACCUEIL, () => aller(ACCUEIL), 'tableau')}{([['arbre', 'Arborescence', FolderTree], ['attente', 'Aujourd’hui', CalendarDays], ['importantes', 'Tâches importantes', Star], ['favoris', 'Fichiers favoris', Bookmark]] as const).map(([id, nom, Icone]) => <Fragment key={id}>{rail(nom, Icone, explo && lateral === id, () => (explo && lateral === id ? setExplo(false) : voir(id)), id)}</Fragment>)}<hr className="mx-2.5 my-1 border-trait" />{rail('Discussion (Ctrl+J)', MessageSquare, disc, () => setDisc(!disc), 'disc')}{rail('À traiter (b)', PanelBottom, !!bas, () => setBas(bas ? '' : 'traiter'), 'bas')}{rail('Rechercher ou commander (Ctrl+K)', Search, false, () => setCherche(true), 'chercher')}<span className="flex-1" />{rail('Paramètres', Settings2, false, () => setRegle(true), 'param')}</nav>
    <div className="flex min-w-0 flex-1 flex-col">{erreur && <Echec message={erreur} reessayer={rafraichir} />}<Group key={plan} orientation="horizontal" defaultLayout={lireJson<Layout>(plan)} onLayoutChanged={(l) => remember(plan, JSON.stringify(l))} className="min-h-0 flex-1">
      {explo && <><Panel id="explo" defaultSize="21%" minSize={180}><Exploration dense vue={lateral} sel={sel} creer={creer} parler={parler} /></Panel>{v}</>}
      <Panel id="centre" minSize={380}><Group orientation="vertical" key={bas ? 'b' : ''} defaultLayout={lireJson<Layout>('gb0.volets.atelier.v')} onLayoutChanged={(l) => { if (bas) remember('gb0.volets.atelier.v', JSON.stringify(l)) }} className="h-full">
        <Panel id="editeur" minSize={160}><Group orientation="horizontal" defaultLayout={montreCote ? lireJson<Layout>('gb0.volets.atelier.cote') : undefined} onLayoutChanged={(l) => { if (montreCote) remember('gb0.volets.atelier.cote', JSON.stringify(l)) }} className="h-full"><Panel id="gauche" minSize={280}><div className="flex h-full min-h-0 flex-col">
          <div role="tablist" aria-label="Onglets ouverts" className="flex h-8 shrink-0 overflow-x-auto bg-fond-2 [scrollbar-width:none]"><button type="button" role="tab" data-ouvert={ACCUEIL} aria-selected={actif === ACCUEIL} onClick={() => aller(ACCUEIL)} className={cn('flex shrink-0 items-center gap-1.5 border-r border-t-2 border-r-trait border-t-transparent px-3 text-encre-2', actif === ACCUEIL && 'border-t-action bg-fond text-encre')}><Table2 className="size-3.5" />Tâches</button>
            {onglets.map((o) => { const s = sale(o.hash), on = o.hash === actif; return <div key={o.hash} data-onglet-ouvert={o.hash} onAuxClick={(e) => { if (e.button === 1) fermer(o.hash) }} className={cn('group flex max-w-52 shrink-0 items-center border-r border-t-2 border-r-trait border-t-transparent pr-1 text-encre-2', on && 'border-t-action bg-fond text-encre')}>
              <button type="button" role="tab" data-ouvert={o.hash} aria-selected={on} title={(lireHash(o.hash).arg || etat?.cerveau.nom || '') + (o.fixe || s ? '' : '\nAperçu : le prochain clic le remplace. Double-clic pour le garder.')} onClick={() => aller(o.hash)} onDoubleClick={() => fixer(o.hash)} className={cn('flex h-full min-w-0 items-center gap-1.5 pl-2.5 pr-1', !o.fixe && !s && 'italic')}>{icone(o.hash)}<span className="truncate">{nomDe(o.hash)}</span>{o.hash === cote && <Columns2 aria-label="Affiché à côté" className="size-3.5 shrink-0 text-action" />}</button>
              <button type="button" aria-label={(s ? 'Non enregistré, fermer ' : 'Fermer ') + nomDe(o.hash)} onClick={() => fermer(o.hash)} className="grid size-5 shrink-0 place-items-center rounded hover:bg-fond-3">{s ? <><span className="size-2 rounded-full bg-or group-hover:hidden" /><X className="hidden size-3.5 group-hover:block" /></> : <X className={cn('size-3.5', !on && 'opacity-0 group-hover:opacity-100')} />}</button></div> })}<span className="flex-1 border-b border-trait" /></div>
          <div data-panneau="gauche" className="min-h-0 flex-1"><Tableau taches={toutes} actif={sel.type === 'tache' ? sel.arg : ''} montre={actif === ACCUEIL} ouvrir={ouvrir} aCote={aCote} supprimer={supprimer} valider={(t) => { validerTache(t.id, etat!.roles.valide!, () => retirer(canon(route('tache', t.id)))) }} />{actif !== ACCUEIL && <Suspense fallback={<Attente />}>{niveaux.size || sel.type === 'niveau' ? fiche(actif, false) : null}</Suspense>}</div></div></Panel>
          {montreCote && <>{v}<Panel id="droite" defaultSize="50%" minSize={280}><section data-panneau="droite" aria-label="Second volet" className="flex h-full min-h-0 flex-col bg-fond"><header data-onglet-ouvert={cote} className="flex h-8 shrink-0 items-center gap-1.5 border-b border-t-2 border-b-trait border-t-encre-3 bg-fond-2 pl-2.5 pr-1">{icone(cote)}<h2 className="min-w-0 flex-1 truncate" title={lireHash(cote).arg}>{nomDe(cote)}</h2>{sale(cote) && <span title="Non enregistré" className="size-2 rounded-full bg-or" />}
            <Bouton genre="nu" className="size-6 px-0" data-echanger aria-label="Passer dans le volet principal" title="Passer dans le volet principal" onClick={() => aller(cote)}><ArrowLeftToLine /></Bouton><Bouton genre="nu" className="size-6 px-0" data-fermer-cote aria-label="Fermer le second volet (c)" title="Fermer le second volet (c) ; l’onglet reste ouvert" onClick={() => setCote('')}><X /></Bouton></header>
            <div className="min-h-0 flex-1"><Suspense fallback={<Attente />}><Panneau value="droite">{fiche(cote, true)}</Panneau></Suspense></div></section></Panel></>}</Group></Panel>
        {bas && <>{h}<Panel id="bas" defaultSize="26%" minSize={90}><section aria-label="À traiter" className="flex h-full min-h-0 flex-col bg-fond"><div role="tablist" className="flex h-7 shrink-0 items-center gap-1 px-2">{([['traiter', 'À traiter'], ['fichiers', 'Fichiers à trier'], ['cours', 'En cours'], ['routines', 'Routines']] as const).map(([id, nom]) => <button key={id} type="button" role="tab" data-bas={id} aria-selected={bas === id} onClick={() => setBas(id)} className={cn('h-full border-b border-transparent px-1.5 text-encre-2 hover:text-encre', bas === id && 'border-action text-encre')}>{nom} <span className="font-mono text-xs text-encre-2">{n[id]}</span></button>)}<Bouton genre="nu" className="ml-auto size-6 px-0" aria-label="Fermer le panneau" onClick={() => setBas('')}><X /></Bouton></div>
          <div className="min-h-0 flex-1 overflow-y-auto"><ATraiter jour={jour} onglet={bas} /></div></section></Panel></>}</Group></Panel>
      {disc && <>{v}<Panel id="disc" defaultSize="30%" minSize={280}><section aria-label="Discussion" className="flex h-full min-h-0 flex-col bg-fond"><header className="flex h-8 shrink-0 items-center gap-2 border-b border-trait bg-fond-2 pl-3 pr-1"><MessageSquare className="size-3.5 shrink-0 text-encre-3" /><h2 className="min-w-0 flex-1 truncate">{sel.type === 'tache' ? courante ? nomCourt(courante) : 'Exécutant' : 'Responsable : ' + (sel.niveau || 'direction générale')}</h2><Bouton genre="nu" className="size-6 px-0" aria-label="Fermer la discussion" onClick={() => setDisc(false)}><X /></Bouton></header><Discussion key={cible} cible={cible} /></section></Panel></>}
    </Group></div></div>
    <footer className="flex h-6 shrink-0 items-center border-t border-trait bg-fond-2 text-xs text-encre-2"><button type="button" data-pied="amoi" className={cn(pied, !!etat?.a_moi && 'bg-or-doux text-or-encre')} onClick={() => filtrer('est:amoi')}>{etat?.a_moi ?? 0} à vous</button><button type="button" className={pied} onClick={() => setBas('cours')}>{n.cours} agent{n.cours > 1 ? 's' : ''} au travail</button>{!!etat?.a_trier && <button type="button" className={pied} onClick={() => setBas('fichiers')}>{etat.a_trier} fichier{etat.a_trier > 1 ? 's' : ''} à trier</button>}
      <span className="min-w-0 flex-1 truncate px-2 text-center font-mono">{sel.arg}</span><button type="button" className={cn(pied, etat?.routines_en_pause && 'text-or-encre')} onClick={() => setBas('routines')}>Routines {etat?.routines_en_pause ? 'en pause' : 'actives'}</button>{profil && <button type="button" className={pied} onClick={() => setRegle(true)}>{profil.libelle}</button>}<button type="button" className={cn(pied, 'font-mono')} onClick={() => setCherche(true)}>Ctrl+K</button></footer>
    <Suspense>{cree && <Nouveau />}{regle && <Parametres ouvert fermer={() => setRegle(false)} theme={theme} setTheme={setTheme} />}{cherche && <Recherche ouvert fermer={() => setCherche(false)} commandes={commandes} />}</Suspense><Confirmation /><MenuOnglets ouvrir={ouvrir} menu={menuDe} />
  </div></Tooltip.Provider>
}
