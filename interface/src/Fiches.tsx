// Volet d'affichage : tâche, note, niveau.
import { useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ArrowDown, ArrowUp, ChevronDown, Pencil, Repeat, Trash2 } from 'lucide-react'
import { stripComments } from '../../gb/web/core.js'
import { aller, api, nomCourt, Panneau, poserGarde, q, rafraichir, releves, relire, route, routeDoc, store, tenter, toast, useEtat, useLecture, useNiveaux, type Branche, type Case, type NoeudArbre, type TacheEntiere } from './donnees'
import { MarquePage } from './favoris'
import { Ajout, Attente, Bouton, BoutonGeste, Champ, Choix, ChoixDanger, Echec, Md, Menu, Onglets, Trait, Vide, champ, cn, confirmer, styleBouton } from './composants'
import { Etoile, LigneTache, Pastille, aMoi, libelle } from './taches'
import { Edition, porteNote } from './Edition'
import { Discussion, Fichiers } from './Discussion'
import { libelleRole, prochaineFois } from './Exploration'
import { OptionsNiveaux, aEcrire } from './creation'

export type Onglet = 'fiche' | 'details' | 'discussion'
export interface Cadre { deux: boolean; onglet: Onglet; choisir: (o: Onglet) => void; cible: string; parler: (cible: string) => void; /** Second volet : son nom, à la place de « Affichage ». */ nom?: string; /** Après une suppression ; par défaut, retour au dossier. */ supprimee?: (id: string) => void; fichierSupprime?: () => void }
const memoire = (cle: string) => ({ get: () => store.drafts.get(cle) || '', set: (v: string) => { if (v) store.drafts.set(cle, v); else store.drafts.delete(cle) } })
const NOMS: Record<string, string[]> = { fini: ['fini quand', 'definition of done', 'dod', 'definition de fini', 'criteres de fin'], deroule: ['deroule', 'etapes', 'plan'], etat: ['etat'], notes: ['notes'] }
const norme = (s: string) => s.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

export function Fil({ niveau, fichier }: { niveau: string; fichier?: string }) {
  const etat = useEtat(), p = niveau ? niveau.split('/') : []
  return <nav aria-label="Niveaux" className="truncate text-[13px] text-encre-2"><a className="hover:text-encre hover:underline" href={route('niveau', '')}>{etat?.cerveau.nom || 'Racine'}</a>
    {p.map((x, i) => <span key={i}> / <a className="hover:text-encre hover:underline" href={route('niveau', p.slice(0, i + 1).join('/'))}>{x}</a></span>)}{fichier && <span> / {fichier}</span>}</nav>
}
/** Cadre commun des fiches : en deux volets, la discussion est un onglet. */
export function Page({ cadre, tete, onglets, actions, children }: { cadre: Cadre; tete: ReactNode; onglets?: [Onglet, ReactNode][]; actions?: ReactNode; children: ReactNode }) {
  const choix: [Onglet, ReactNode][] = [...(onglets ?? [['fiche', 'Contenu']] as [Onglet, ReactNode][]), ...(cadre.deux ? [['discussion', 'Discussion']] as [Onglet, ReactNode][] : [])]
  const actif = choix.some(([o]) => o === cadre.onglet) ? cadre.onglet : 'fiche'
  return <main id={cadre.nom ? undefined : 'affichage'} aria-label={cadre.nom ?? 'Affichage'} className="flex h-full min-h-0 flex-col bg-fond"><header className="shrink-0 px-5 pb-2 pt-3">{tete}</header>
    <Onglets choix={choix} actif={actif} choisir={cadre.choisir}>{actif === 'fiche' && actions}</Onglets>
    {actif === 'discussion' ? <Discussion key={cadre.cible} cible={cadre.cible} /> : children}</main>
}

// ---------- Tâche ----------
/** Valide une tâche après confirmation : registre versé à l'historique, fichier archivé. */
export async function validerTache(id: string, valide: string, apres?: () => void) {
  await tenter(async () => {
    const t: TacheEntiere = await api('GET', '/tache' + q({ id })), n = t.registre.length
    if (!await confirmer('Valider et archiver la tâche ?', 'Valider et archiver', `${n > 1 ? `Les ${n} lignes du registre seront versées` : n ? 'La ligne du registre sera versée' : 'Le registre, vide, sera versé'} dans l’historique du dossier, puis la tâche sera archivée.`)) return
    const r = await api('PATCH', '/tache', { id, statut: valide })
    if (r.archivee) { const k = r.archivee.lignes; toast(`Validée : ${k} ligne${k > 1 ? 's versées' : ' versée'} dans ${r.archivee.historique}`); apres?.() }
    await rafraichir()
  })
}
/** Met une tâche à la corbeille après confirmation. */
export async function supprimerTache(id: string, apres?: (id: string) => void) {
  await tenter(async () => {
    const t: TacheEntiere = await api('GET', '/tache' + q({ id })), n = t.registre.length
    if (!await confirmer(`Supprimer « ${t.titre} » ?`, 'Supprimer', `Le fichier ira à la corbeille${n ? `, avec ${n > 1 ? `les ${n} lignes` : 'la ligne'} de son registre : rien ne sera versé dans l’historique` : ''}. Les documents produits restent en place.`, true)) return
    await api('POST', '/suppression', { id }); toast('Tâche mise à la corbeille')
    if (apres) apres(id); else aller(route('niveau', t.niveau))
    await rafraichir()
  })
}
/** Met une note ou un document à la corbeille après confirmation ; sa copie en ligne part avec lui. */
export async function supprimerFichier(chemin: string, source: string, apres?: () => void) {
  const nom = chemin.split('/').pop()!, adresse = source === 'cerveau' && chemin.endsWith('.md') ? route('note', chemin) : routeDoc({ source, chemin })
  if (!await confirmer(`Supprimer « ${nom} » ?`, 'Supprimer', 'Le fichier ira à la corbeille : celle de l’ordinateur, et celle de Google Drive s’il est en ligne.', true)) return
  await tenter(async () => {
    const corps = { chemin, source }
    try { await api('POST', '/suppression', corps) }
    catch (e: any) {
      if (e.status !== 428) throw e
      if (!await confirmer('Supprimer quand même ?', 'Supprimer', e.message, true)) return
      await api('POST', '/suppression', { ...corps, confirmer: true })
    }
    for (const k of source === 'cerveau' && chemin.endsWith('.md') ? ['note:' + chemin] : [`doc:${source}/${chemin}`, `para:${source}/${chemin}`]) store.drafts.delete(k)
    toast('Fichier mis à la corbeille')
    if (apres) apres(); else if (location.hash === adresse) aller(route('niveau', chemin.split('/').slice(0, -1).join('/')))
    await rafraichir()
  })
}
export const BoutonSupprimer = ({ chemin, source, cadre }: { chemin: string; source: string; cadre: Cadre }) => <Bouton genre="nu" data-supprimer title="Supprimer ce fichier" aria-label="Supprimer ce fichier" onClick={() => supprimerFichier(chemin, source, cadre.fichierSupprime)}><Trash2 /></Bouton>
function CaseACocher({ t, zone, c, courante }: { t: TacheEntiere; zone: 'fini' | 'deroule'; c: Case; courante?: boolean }) {
  const [fait, setFait] = useState(c.fait), [occupe, setOccupe] = useState(false)
  useEffect(() => setFait(c.fait), [c.fait])
  return <li className={cn('rounded-md px-1', courante && 'bg-action-doux')}><div className="flex items-start gap-2.5 py-1">
    <input type="checkbox" checked={fait} disabled={occupe} aria-label={c.texte} data-case={`${zone}:${c.i}`} className="mt-1 size-4 shrink-0 cursor-pointer accent-(--action)"
      onChange={async (e) => { const v = e.target.checked; setFait(v); setOccupe(true); if (!await tenter(() => api('POST', '/case', { id: t.id, zone, i: c.i, fait: v }))) setFait(!v); await relire('/tache' + q({ id: t.id })); setOccupe(false) }} />
    <Md texte={c.texte} className={cn('min-w-0 flex-1', fait && 'text-encre-2 line-through decoration-encre-3')} /></div></li>
}
// Seule la section « Fini quand » du fichier reçoit la ligne.
async function ajouterCritere(chemin: string, texte: string) {
  const note = await api('GET', '/note' + q({ chemin })), eol = note.contenu.includes('\r\n') ? '\r\n' : '\n', l: string[] = note.contenu.split(/\r?\n/), ligne = '- [ ] ' + texte
  const debut = l.findIndex((x) => x.startsWith('## ') && NOMS.fini.includes(norme(x.slice(3))))
  if (debut < 0) { let i = l.findIndex((x) => /^##\s/.test(x)); if (i < 0) i = l.length; l.splice(i, 0, '## Fini quand', '', ligne, '') }
  else {
    let fin = debut + 1; while (fin < l.length && !/^##\s/.test(l[fin])) fin++
    let i = fin; while (i > debut + 1 && !l[i - 1].trim()) i--
    l.splice(i, 0, ...(i === debut + 1 ? ['', ligne] : [ligne]))
  }
  await api('PUT', '/note', { chemin, contenu: l.join(eol), mtime: note.mtime })
}
// « État » et « Notes » s'éditent en place ; Ctrl+S ou la sortie du champ enregistrent, Échap abandonne.
function Zone({ t, zone, nom, invite }: { t: TacheEntiere; zone: 'etat' | 'notes'; nom: string; invite: string }) {
  const cle = `zone:${t.id}:${zone}`, texte = t[zone] || '', [ouvert, setOuvert] = useState(store.drafts.has(cle)), ref = useRef<HTMLTextAreaElement>(null), fini = useRef(false)
  const enregistrer = async () => {
    const v = ref.current?.value
    if (fini.current || v === undefined) return
    fini.current = true
    if (v !== texte && !await tenter(async () => { await api('PUT', '/zone', { id: t.id, zone, texte: v }); await relire('/tache' + q({ id: t.id })) })) { fini.current = false; return }
    store.drafts.delete(cle); setOuvert(false)
  }
  const refs = useRef(enregistrer); refs.current = enregistrer
  const panneau = useContext(Panneau)
  useEffect(() => { if (!ouvert) return; fini.current = false; ref.current?.focus(); return poserGarde({ panneau, modifie: () => !fini.current && !!ref.current && ref.current.value !== texte, enregistrer: () => refs.current(), abandonner: () => { fini.current = true; store.drafts.delete(cle) } }) }, [ouvert, texte]) // eslint-disable-line
  if (ouvert) return <textarea ref={ref} data-zone={zone} aria-label={nom} defaultValue={store.drafts.get(cle) ?? texte} rows={3} onChange={(e) => store.drafts.set(cle, e.target.value)} onBlur={() => enregistrer()}
    onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fini.current = true; store.drafts.delete(cle); setOuvert(false) } }} className={cn(champ, 'deplie h-auto min-h-20 resize-none py-2 leading-relaxed')} />
  return texte.trim() ? <div role="button" tabIndex={0} data-ouvrir={zone} aria-label={'Modifier : ' + nom} title="Cliquer pour modifier" onClick={(e) => { if (!(e.target as Element).closest('a')) setOuvert(true) }} onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) { e.preventDefault(); setOuvert(true) } }} className="-mx-2 cursor-text rounded-md px-2 py-1 hover:bg-fond-2"><Md texte={texte} long /></div>
    : <button type="button" data-ouvrir={zone} onClick={() => setOuvert(true)} className="text-encre-2 hover:text-encre hover:underline">{invite}</button>
}
const Section = ({ nom, children, fin }: { nom: string; children: ReactNode; fin?: ReactNode }) => <section className="mt-6 first:mt-0"><h2 className="mb-1.5 flex items-center gap-2 text-[17px] font-semibold tracking-tight">{nom}<span className="text-[13px] font-normal text-encre-2">{fin}</span></h2>{children}</section>

function CorpsTache({ t }: { t: TacheEntiere }) {
  // Les sections connues sont manipulables ; les autres s'affichent telles qu'elles sont écrites, dans leur ordre.
  const morceaux = useMemo(() => {
    const l: { nom: string; lignes: string[] }[] = [{ nom: '', lignes: [] }]; let code = false
    for (const x of (stripComments(t.corps) as string).split('\n')) { if (/^\s*(```|~~~)/.test(x)) code = !code; const m = !code && /^## +(.+?)\s*$/.exec(x); if (m) l.push({ nom: m[1], lignes: [] }); else l[l.length - 1].lignes.push(x) }
    const [intro, ...reste] = l.map((s) => ({ nom: s.nom, texte: s.lignes.join('\n').trim() })), titre = /^#\s+(.+?)\s*(\n|$)/.exec(intro.texte)
    if (titre && titre[1].toLowerCase() === t.titre.toLowerCase()) intro.texte = intro.texte.slice(titre[0].length).trim()
    return { intro: intro.texte, autres: reste.filter((s) => s.texte && !Object.values(NOMS).flat().includes(norme(s.nom))) }
  }, [t.corps, t.titre])
  const courante = t.deroule.find((c) => !c.fait)?.i, critere = memoire('critere:' + t.id), registre = memoire('reg:' + t.id), finis = releves.use()['t:' + t.id] ?? []
  // Une section connue sans case (prose) reste lisible.
  const prose = (z: 'fini' | 'deroule') => { const m = (stripComments(t.corps) as string).split(/^## +/m).slice(1).find((s) => NOMS[z].includes(norme(s.split('\n')[0]))); return m ? m.split('\n').slice(1).filter((x) => !/^\s*(?:[-*+]|\d+[.)])\s+\[[ xX]\]/.test(x)).join('\n').trim() : '' }
  return <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5"><div className="max-w-[80ch]">
    <Fichiers finis={finis} crees={t.fichiers} qui={{ id: t.id }} />
    {morceaux.intro && <div className="mb-6 mt-1"><Md texte={morceaux.intro} long /></div>}
    <Section nom="État"><Zone t={t} zone="etat" nom="État" invite="Décrire où en est la tâche…" /></Section>
    <Section nom="Fini quand" fin={t.fini.length > 0 && `${t.fini_faits}/${t.fini_total}`}>{prose('fini') && <Md texte={prose('fini')} long />}<ul>{t.fini.map((c) => <CaseACocher key={c.i} t={t} zone="fini" c={c} />)}</ul>
      <div className="mt-1 max-w-[60ch]"><Ajout invite="Ajouter un critère de fin" memoire={critere} envoyer={(x) => tenter(async () => { await ajouterCritere(t.id, x); critere.set(''); await rafraichir() })} /></div></Section>
    {(t.deroule.length > 0 || prose('deroule')) && <Section nom="Déroulé" fin={t.deroule.length > 0 && `${t.etapes_faites}/${t.etapes_total}`}>{prose('deroule') && <Md texte={prose('deroule')} long />}<ol>{t.deroule.map((c) => <CaseACocher key={c.i} t={t} zone="deroule" c={c} courante={c.i === courante} />)}</ol></Section>}
    <Section nom="Notes"><Zone t={t} zone="notes" nom="Notes" invite="Ajouter des notes…" /></Section>
    {morceaux.autres.map((s, i) => <Section key={i} nom={s.nom}><Md texte={s.texte} long /></Section>)}
    <Section nom="Registre">{t.registre.length > 0 && <ul className="mb-2 divide-y divide-trait">{t.registre.map((r, i) => <li key={i} className="flex gap-3 py-1.5"><span className="w-28 shrink-0 text-xs leading-6 text-encre-2">{r.date}<br />{r.auteur}</span><Md texte={r.texte} className="min-w-0 flex-1" /></li>)}</ul>}
      <div className="max-w-[60ch]"><Ajout invite="Ajouter une ligne au registre" memoire={registre} envoyer={(texte) => tenter(async () => { await api('POST', '/registre', { id: t.id, texte }); registre.set(''); await rafraichir() })} /></div></Section>
  </div></div>
}
function Supervise({ b }: { b: Branche }) {
  return <details className="pl-3"><summary className="cursor-pointer py-1"><a className="font-medium hover:underline" href={route('niveau', b.chemin)}>{b.nom}</a> <span className="text-xs text-encre-2">{b.ouvertes_total || ''}</span></summary>
    {b.taches.filter((t) => t.groupe !== 'clos').map((t) => <LigneTache key={t.id} t={t} />)}{b.enfants.map((x) => <Supervise key={x.chemin} b={x} />)}</details>
}
function ChampTexte({ valeur, nom, invite, changer, saisir }: { valeur: string; nom: string; invite: string; changer: (v: string) => void; saisir?: (v: string) => void }) {
  const [v, setV] = useState(valeur); useEffect(() => setV(valeur), [valeur])
  return <input value={v} aria-label={nom} placeholder={invite} onChange={(e) => { setV(e.target.value); saisir?.(e.target.value) }} onBlur={() => v.trim() !== valeur && changer(v.trim())} onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur() }} className={cn(champ, 'font-mono text-xs')} />
}
function ChampDate({ valeur, changer, className, nom = 'Échéance' }: { nom?: string; valeur: string; changer: (v: string) => void; className?: string }) {
  const [v, setV] = useState(valeur); useEffect(() => setV(valeur), [valeur])
  // L'année se saisit chiffre par chiffre : attendre une date complète.
  return <input type="date" aria-label={nom} title={nom} value={v} onChange={(e) => { setV(e.target.value); if (!e.target.value || e.target.value >= '1900') changer(e.target.value) }} className={cn(champ, className)} />
}
function DetailsTache({ t, changer, cadre }: { t: TacheEntiere; changer: (c: Record<string, string>) => Promise<boolean>; cadre: Cadre }) {
  const sous = memoire('sub:' + t.id), [auto, setAuto] = useState(t.automatisation)
  useEffect(() => setAuto(t.automatisation), [t.automatisation])
  const ranger = (niveau: string) => tenter(async () => { const r = await api('POST', '/deplacement', { id: t.id, niveau }); toast(`Tâche rangée dans « ${r.niveau.split('/').pop()} »`); await rafraichir(); aller(route('tache', r.id)) })
  const nr = t.redondantes.length
  return <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-5 py-5"><div className="grid max-w-[80ch] gap-4 sm:grid-cols-2">
    <Champ nom="Rangée dans" aide={t.active && 'Un agent y travaille : déplacez-la après.'}><select value={t.niveau} disabled={t.active} onChange={(e) => ranger(e.target.value)} className={champ}><OptionsNiveaux choisi={t.niveau} /></select></Champ>
    <Champ nom="Échéance"><ChampDate valeur={t.echeance} changer={(echeance) => changer({ echeance })} /></Champ>
    <Champ nom="Routine" aide={t.routine && !t.routine_active ? 'Routine inactive : précisez l’heure, par exemple quotidien 08:00, hebdo lun 09:00, mensuel 1 08:30.' : t.routine_active && (t.routines_en_pause ? 'En pause' : 'Prochaine : ' + prochaineFois(t.prochaine))}><ChampTexte nom="routine" valeur={t.routine} invite="quotidien 08:00" changer={(routine) => changer({ routine })} /></Champ>
    <Champ nom="Automatisation"><span className="flex gap-2"><ChampTexte nom="automatisation" valeur={t.automatisation} invite="commande exécutée dans le niveau" saisir={setAuto} changer={(automatisation) => changer({ automatisation })} /><BoutonGeste className="h-9" disabled={!auto.trim() || t.active} geste={() => tenter(async () => { await api('POST', '/automatisation', { id: t.id }); await rafraichir() })}>Exécuter</BoutonGeste></span></Champ>
    {t.routine_active && <div className="flex flex-wrap items-center gap-3 sm:col-span-2"><BoutonGeste geste={() => tenter(async () => { const r = await api('POST', '/occurrence', { id: t.id }); if (r.mode === 'sautee') toast('Une occurrence est déjà en cours ou déjà faite pour cette période'); else if (r.cible) cadre.parler(r.cible) })}>Lancer une occurrence maintenant</BoutonGeste>
      <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={t.occurrence === 'tache'} onChange={(e) => changer({ occurrence: e.target.checked ? 'tache' : '' })} className="size-4 accent-(--action)" />Une sous-tâche par occurrence</label></div>}</div>
    <section className="max-w-[80ch]"><h2 className="mb-2 text-[17px] font-semibold">Hiérarchie</h2>
      <h3 className="text-[13px] font-medium text-encre-2">Supervisée par</h3>{t.superieures.length ? t.superieures.map((s) => <div key={s.chemin} className="py-1"><a className="font-medium hover:underline" href={route('niveau', s.chemin)}>{s.nom || 'Direction générale'}</a><a className="ml-3 text-[13px] text-action hover:underline" href={route('parler', s.chemin)}>{s.taches?.length ? 'Parler' : 'Parler au responsable'}</a>
        {s.taches?.map((x) => <a key={x.id} href={route('tache', x.id)} title={x.titre} className="flex items-center gap-2 pl-3 hover:underline"><Pastille statut={x.statut} groupe={x.groupe} />{nomCourt(x)}</a>)}</div>) : <p className="text-encre-2">Personne : cette tâche est au sommet.</p>}
      {t.mere && <><h3 className="mt-3 text-[13px] font-medium text-encre-2">Tâche mère</h3><LigneTache t={t.mere} /></>}
      <h3 className="mb-1 mt-3 text-[13px] font-medium text-encre-2">Sous-tâches</h3>{t.filles.map((x) => <LigneTache key={x.id} t={x} />)}
      <div className="mt-1 max-w-[60ch]"><Ajout invite="Sous-tâche" memoire={sous} envoyer={(titre) => tenter(async () => { await api('POST', '/tache', { niveau: t.niveau, titre, parent: t.id }); sous.set(''); await rafraichir() })} /></div>
      {t.subordonnees.length > 0 && <><h3 className="mb-1 mt-3 text-[13px] font-medium text-encre-2">Supervise {t.supervisees > 0 && `${t.supervisees} tâche${t.supervisees > 1 ? 's' : ''}`}</h3>{t.subordonnees.map((b) => <Supervise key={b.chemin} b={b} />)}</>}</section>
    {(t.proprietes.length > 0 || nr > 0) && <section className="max-w-[80ch]"><h2 className="mb-2 text-[17px] font-semibold">Propriétés</h2><dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1">{t.proprietes.map((p) => <div key={p.cle} className="contents"><dt className="text-encre-2">{p.cle}</dt><dd className="break-words">{p.valeur}</dd></div>)}</dl>
      {nr > 0 && <p className="mt-1 text-xs text-encre-2">{nr} propriété{nr > 1 ? 's redondantes avec le dossier masquées' : ' redondante avec le dossier masquée'}</p>}</section>}
    <Bouton genre="danger" onClick={() => supprimerTache(t.id, cadre.supprimee)}><Trash2 />Supprimer la tâche</Bouton></div>
}
export function FicheTache({ id, cadre }: { id: string; cadre: Cadre }) {
  const etat = useEtat(), lu = useLecture<TacheEntiere>('/tache' + q({ id })), t = lu.donnee, [edite, setEdite] = useState(store.drafts.has('note:' + id))
  if (!t) return <Page cadre={cadre} tete={<h1 className="text-[22px] font-semibold">{id.split('/').pop()}</h1>}>{lu.erreur ? <Echec message={lu.erreur} reessayer={() => relire('/tache' + q({ id }))} /> : <Attente />}</Page>
  const changer = (c: Record<string, string>) => tenter(async () => { await api('PATCH', '/tache', { id, ...c }); await rafraichir() })
  const valider = () => validerTache(id, etat!.roles.valide!, () => aller(route('niveau', t.niveau)))
  const active = t.active || !!etat?.actives.includes('t:' + id), terminee = t.statut === etat?.roles.termine && !!etat.roles.valide
  const priorite = { '': ['haute', 'Priorité'], haute: ['basse', 'Haute'], basse: ['', 'Basse'] }[t.priorite || ''] ?? ['', t.priorite]
  const tete = <><div className="pl-8"><Fil niveau={t.niveau} /></div>
    <div className="flex items-start gap-1"><span className="pt-0.5"><Etoile t={t} /></span><h1 className="line-clamp-2 min-w-0 text-[21px] font-semibold leading-8 tracking-tight" title={t.titre}>{t.titre}</h1></div>
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5 pl-8">
      <Menu declencheur={<Bouton data-statut aria-label={'Statut : ' + libelle(etat, t.statut)} className={cn(aMoi(etat, t) && 'border-transparent bg-or-doux text-or-encre hover:bg-or-doux')}><Pastille statut={t.statut} groupe={t.groupe} />{t.libelle || libelle(etat, t.statut)}<ChevronDown /></Bouton>}>
        {etat?.statuts.map((s) => <Choix key={s.valeur} actif={s.valeur === t.statut} onSelect={() => { if (s.valeur !== t.statut) s.valeur === etat.roles.valide ? valider() : changer({ statut: s.valeur }) }}><Pastille statut={s.valeur} groupe={s.groupe} />{s.libelle}</Choix>)}<Trait /><ChoixDanger onSelect={() => { supprimerTache(id, cadre.supprimee) }}><Trash2 className="size-3.5" />Supprimer la tâche…</ChoixDanger></Menu>
      {!t.routine && <Bouton genre="nu" data-priorite aria-label={'Priorité : ' + (t.priorite || 'aucune')} title="Priorité, ordre de passage quand la machine sature : cliquer pour changer" onClick={() => changer({ priorite: priorite[0] })}>{t.priorite === 'haute' ? <ArrowUp /> : t.priorite === 'basse' && <ArrowDown />}{priorite[1]}</Bouton>}
      {t.echeance && <ChampDate valeur={t.echeance} changer={(echeance) => changer({ echeance })} className="h-8 w-34 text-[13px]" />}
      {t.routine_active && <span title={'Routine : ' + t.routine} className="flex items-center gap-1 px-1 text-[13px] text-encre-2"><Repeat className="size-3.5" />{t.routines_en_pause ? 'en pause' : prochaineFois(t.prochaine)}</span>}
      {t.mere?.routine && <a href={route('tache', t.mere.id)} title={`Aller à la routine « ${t.mere.titre} » : une remarque faite là vaut pour les prochaines occurrences`} className={styleBouton({ genre: 'nu', taille: 's' })}><Repeat />Routine</a>}
      {t.pilote && <span title="Pilote : ne réalise rien lui-même, délègue à ses subordonnés" className="rounded-full bg-action-doux px-2.5 py-0.5 text-[13px] text-action">Pilote</span>}
      {t.groupe !== 'clos' && <label className="flex items-center gap-1 text-[13px] text-encre-2" title="La tâche sort des listes jusqu’à cette date">{t.reportee ? 'Reportée au' : 'Reporter au'}
        <ChampDate valeur={t.reporte} nom="Reporter au" changer={(reporte) => changer({ reporte })} className="h-8 w-34 text-[13px]" /></label>}
      <span className="ml-auto" />
      {active ? <BoutonGeste genre="danger" geste={() => tenter(async () => { await api('POST', '/stop', { cible: 't:' + id }); await rafraichir() })}>Arrêter</BoutonGeste>
        : terminee ? <Bouton genre="plein" onClick={valider}>Valider et archiver</Bouton>
          : <BoutonGeste genre="plein" geste={() => tenter(async () => { await api('POST', '/message', { cible: 't:' + id, texte: 'Traite la tâche.' }); cadre.parler('t:' + id); await rafraichir() })}>{t.pilote ? 'Confier au pilote' : 'Confier à l’agent'}</BoutonGeste>}</div></>
  return <Page cadre={cadre} tete={tete} onglets={[['fiche', 'Fiche'], ['details', 'Détails']]} actions={!edite && <Bouton genre="nu" data-modifier onClick={() => setEdite(true)}><Pencil />Modifier</Bouton>}>
    {cadre.onglet === 'details' ? <DetailsTache t={t} changer={changer} cadre={cadre} />
      : edite ? <Edition cle={'note:' + id} porte={porteNote(id)} ext="md" nom={'Contenu de ' + t.titre} fermer={() => { setEdite(false); rafraichir() }} /> : <CorpsTache t={t} />}</Page>
}

// ---------- Note ----------
const FRONT = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/
export const ouvrirPoste = (chemin: string, source: string, editeur = false) => tenter(async () => { await api('POST', '/ouvrir', { chemin, source, ...(editeur && { editeur }) }); toast(editeur ? 'Ouvert dans l’éditeur du poste' : 'Ouvert dans l’application par défaut') })
export const Telecharger = ({ chemin, source }: { chemin: string; source: string }) => <a className={styleBouton({ genre: 'nu', taille: 's' })} href={'/api/fichier' + q({ chemin, source })} download={chemin.split('/').pop()}>Télécharger</a>
export function FicheNote({ chemin, niveau, cadre }: { chemin: string; niveau: string; cadre: Cadre }) {
  const lu = useLecture<{ titre: string; contenu: string }>('/note' + q({ chemin })), n = lu.donnee, [edite, setEdite] = useState(() => store.drafts.has('note:' + chemin) || aEcrire.lire() === chemin), nom = chemin.split('/').pop()!
  useEffect(() => { if (aEcrire.lire() === chemin) aEcrire.poser(null) }, [chemin])
  const front = n && FRONT.exec(n.contenu)
  let corps = n ? stripComments(front ? n.contenu.slice(front[0].length) : n.contenu) as string : ''
  const titre = /^\s*#\s+(.+?)[ \t]*(\n|$)/.exec(corps)
  if (titre && titre[1].toLowerCase() === n!.titre.toLowerCase()) corps = corps.slice(titre[0].length)
  return <Page cadre={cadre} tete={<><Fil niveau={niveau} fichier={nom} /><div className="flex items-center gap-1"><MarquePage chemin={chemin} nom={nom} className="-ml-1.5" /><h1 className="min-w-0 truncate text-[21px] font-semibold leading-8 tracking-tight" title={chemin}>{n?.titre ?? nom.replace(/\.md$/i, '')}</h1></div></>}
    actions={!edite && <><Bouton genre="nu" onClick={() => ouvrirPoste(chemin, 'cerveau')}>Ouvrir</Bouton><Telecharger chemin={chemin} source="cerveau" /><BoutonSupprimer chemin={chemin} source="cerveau" cadre={cadre} /><Bouton data-modifier onClick={() => setEdite(true)}><Pencil />Modifier</Bouton></>}>
    {edite ? <Edition cle={'note:' + chemin} porte={porteNote(chemin)} ext="md" nom={'Contenu de ' + nom} fermer={() => { setEdite(false); rafraichir() }} />
      : lu.erreur && !n ? <Echec message={lu.erreur} reessayer={() => relire('/note' + q({ chemin }))} /> : !n ? <Attente />
        : <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5">{front && <details className="mb-4 text-[13px] text-encre-2"><summary className="cursor-pointer">Propriétés</summary><pre className="mt-1 overflow-x-auto rounded-md bg-fond-2 p-2 font-mono text-xs">{front[1]}</pre></details>}
          {corps.trim() ? <Md texte={corps} long /> : <p className="text-encre-2">Pas encore de contenu.</p>}</div>}</Page>
}

// ---------- Niveau ----------
export function FicheNiveau({ chemin, cadre }: { chemin: string; cadre: Cadre }) {
  const etat = useEtat(), n: NoeudArbre | undefined = useNiveaux().get(chemin), lu = useLecture<{ nom: string; role: string; fiche?: { chemin: string }; en_ligne?: boolean; documents_total?: number }>('/niveau' + q({ chemin })), d = lu.donnee
  const fiche = useLecture<{ contenu: string }>(d?.fiche ? '/note' + q({ chemin: d.fiche.chemin }) : null), nom = chemin ? d?.nom ?? chemin.split('/').pop() : etat?.cerveau.nom
  const compte = (v: number | undefined, un: string, des: string) => `${(v ?? 0).toLocaleString('fr-FR')} ${(v ?? 0) > 1 ? des : un}`
  return <Page cadre={cadre} tete={<><Fil niveau={chemin} /><h1 className="truncate text-[21px] font-semibold leading-8 tracking-tight">{nom}</h1>
    <p className="text-[13px] text-encre-2">{d && libelleRole(d.role) + ' : '}{compte(n?.ouvertes_total, 'tâche ouverte', 'tâches ouvertes')}, {compte(n?.notes_total, 'note', 'notes')}, {compte(n?.documents_total ?? d?.documents_total, 'document', 'documents')}</p></>}
    actions={d?.fiche && <a className={styleBouton({ genre: 'nu', taille: 's' })} href={route('note', d.fiche.chemin)}>Ouvrir la note</a>}>
    <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5">{lu.erreur && !d && <Echec message={lu.erreur} reessayer={() => relire('/niveau' + q({ chemin }))} />}
      {!!n?.enfants?.length && <div className="mb-6 grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-1.5">{n.enfants.map((x) => <a key={x.chemin} href={route('niveau', x.chemin)} className="flex items-baseline gap-2 rounded-md border border-trait px-3 py-2 hover:bg-fond-2"><span className="min-w-0 flex-1 truncate font-medium">{x.nom}</span><span className="text-xs text-encre-2">{x.ouvertes_total || ''}</span></a>)}</div>}
      {fiche.donnee ? <Md texte={fiche.donnee.contenu.replace(FRONT, '')} long /> : fiche.erreur ? <Echec message={fiche.erreur} reessayer={rafraichir} /> : d && !d.fiche ? <Vide>{d.en_ligne ? 'Ce dossier n’existe encore qu’en ligne. Parlez à son responsable, ou créez-y une tâche ou une note : il rejoindra vos projets.' : 'Aucune fiche de contexte pour ce niveau.'}</Vide> : <Attente />}</div></Page>
}
