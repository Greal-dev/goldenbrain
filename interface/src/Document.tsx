// Document : aperçu selon le type, modification du texte ou des paragraphes quand elle est fiable.
import { useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { Globe, Pencil } from 'lucide-react'
import { api, enc, ouvrirSite, Panneau, poserGarde, q, relire, routeDoc, store, toast, useEtat, useLecture, type Doc } from './donnees'
import { Attente, Bouton, Echec, Md, Vide, champ, cn, confirmer } from './composants'
import { MarquePage } from './favoris'
import { Edition, ecrireDocument, porteTexte } from './Edition'
import { BoutonSupprimer, Fil, Page, Telecharger, ouvrirPoste, type Cadre } from './Fiches'

const ens = (s: string) => new Set(s.split(' '))
// Sources d'interface à compiler : leur code, faute de rendu.
const SOURCES = 'jsx tsx mjs cjs vue svelte astro scss sass less php webmanifest'
const PAGES = ens('html htm xhtml'), TEXTES = ens('md txt log csv tsv json toml yaml yml xml py js ts sh css ini cfg conf sql beancount tg url ' + SOURCES), IMAGES = ens('jpg jpeg png gif webp svg heic')
const SONS = ens('mp3 wav ogg mid m4a flac'), VIDEOS = ens('mp4 webm'), BUREAU = ens('docx doc odt rtf pptx ppt odp xlsx xls ods'), PARAGRAPHES = ens('docx pptx'), PLIES = ens('md txt log ini cfg conf beancount tg')

// Le PDF passe par une adresse locale : l'en-tête « sandbox » du fichier bloquerait le lecteur, et l'échec d'une conversion reste lisible.
function Pdf({ adresse, nom, attente }: { adresse: string; nom: string; attente: string }) {
  const [url, setUrl] = useState(''), [err, setErr] = useState(''), [essai, setEssai] = useState(0), [verrou, setVerrou] = useState(false)
  useEffect(() => {
    let vivant = true, u = ''
    setErr(''); setUrl(''); setVerrou(false)
    fetch(adresse).then(async (r) => { if (r.status === 423) { if (vivant) setVerrou(true); return null } if (!r.ok) throw new Error((await r.json().catch(() => null))?.erreur || `Aperçu impossible (erreur ${r.status}).`); return r.arrayBuffer() })
      .then((b) => { if (vivant && b) setUrl((u = URL.createObjectURL(new Blob([b], { type: 'application/pdf' })))) }).catch((e) => { if (vivant) setErr(e.message) })
    return () => { vivant = false; if (u) URL.revokeObjectURL(u) }
  }, [adresse, essai])
  if (verrou) return <Protege adresse={adresse} />
  return err ? <Echec message={err} reessayer={() => setEssai(essai + 1)} /> : url ? <iframe src={url} title={nom} className="h-full w-full" /> : <div role="status"><Attente n={4} /><p className="px-4 text-encre-2">{attente}</p></div>
}
// Document protégé : le mot de passe part au serveur local, qui rend le texte sans rien écrire.
function Protege({ adresse }: { adresse: string }) {
  const [parties, setParties] = useState<Bureautique['parties'] | null>(null), [mot, setMot] = useState(''), [message, setMessage] = useState('')
  const ouvrir = (motDePasse: string) => {
    const p = new URLSearchParams(adresse.split('?')[1])
    api<Bureautique>('POST', '/deverrouiller', { chemin: p.get('chemin'), source: p.get('source') || 'cerveau', mot_de_passe: motDePasse })
      .then((d) => setParties(d.parties), (e) => setMessage(e.message))
  }
  useEffect(() => { setParties(null); setMot(''); ouvrir('') }, [adresse])
  if (parties) return <div className="max-w-[80ch] px-5 py-4"><p role="note" className="mb-3 rounded-md bg-or-doux px-3 py-2 text-or-encre">Document protégé : texte en lecture seule.</p>
    {parties.map((p, i) => <section key={i} className="mb-5"><h2 className="mb-1.5 font-semibold">{p.nom}</h2>{p.paragraphes.map((x) => <p key={x.id} className="mb-2">{x.texte}</p>)}</section>)}</div>
  if (!message) return <Attente />
  return <form className="flex max-w-sm flex-col gap-2 px-5 py-4" onSubmit={(e) => { e.preventDefault(); if (mot) ouvrir(mot) }}><p role="alert">{message}</p>
    <input type="password" autoFocus autoComplete="off" aria-label="Mot de passe du document" className={champ} value={mot} onChange={(e) => setMot(e.target.value)} /><Bouton type="submit" genre="plein">Ouvrir</Bouton></form>
}
interface Bureautique { mtime: string; parties: { nom: string; paragraphes: { id: string; texte: string }[] }[] }
function Paragraphes({ chemin, source, fermer }: { chemin: string; source: string; fermer: () => void }) {
  const cle = `para:${source}/${chemin}`, route = '/bureautique' + q({ chemin, source }), [d, setD] = useState<Bureautique | null>(null), [err, setErr] = useState(''), [v, setVBrut] = useState<Record<string, string>>(store.drafts.get(cle) ?? {}), [conflit, setConflit] = useState(false), occupe = useRef(false)
  const lire = () => { setErr(''); api<Bureautique>('GET', route).then(setD, (e) => setErr(e.message)) }
  useEffect(lire, [route])
  const setV = (n: Record<string, string>) => { setVBrut(n); store.drafts.set(cle, n) }, fini = () => { store.drafts.delete(cle); fermer() }
  const base = new Map(d?.parties.flatMap((p) => p.paragraphes.map((x) => [x.id, x.texte] as const))), modifies = Object.entries(v).filter(([id, x]) => base.has(id) && base.get(id) !== x), n = modifies.length
  const enregistrer = async () => {
    if (!d || !n || occupe.current) return
    occupe.current = true
    try { if (await ecrireDocument('/bureautique', { chemin, source, mtime: d.mtime, modifications: Object.fromEntries(modifies) })) { toast('Enregistré'); fini() } }
    catch (e: any) { if (e.status === 409) setConflit(true); else toast(e.message, true) } finally { occupe.current = false }
  }
  const refs = useRef({ enregistrer, n }); refs.current = { enregistrer, n }
  const panneau = useContext(Panneau)
  useEffect(() => poserGarde({ panneau, modifie: () => refs.current.n > 0, enregistrer: () => refs.current.enregistrer(), abandonner: () => store.drafts.delete(cle) }), [cle])
  if (err) return <Echec message={err} reessayer={lire} />
  if (!d) return <Attente />
  return <div className="flex min-h-0 flex-1 flex-col"><div className="min-h-0 flex-1 overflow-y-auto px-5 py-4"><div className="max-w-[80ch]">
    {conflit && <div role="alert" className="mb-3 rounded-lg bg-or-doux p-3 text-or-encre"><p className="mb-2">Le fichier a été modifié entre-temps. Votre saisie est conservée ; chargez la version actuelle avant d’enregistrer.</p><Bouton onClick={() => { setConflit(false); lire() }}>Charger la version actuelle</Bouton></div>}
    <p className="mb-3 text-[13px] text-encre-2">Seul le texte change ; un paragraphe modifié prend la mise en forme de son début.</p>
    {d.parties.map((p, i) => <section key={i} className="mb-5"><h2 className="mb-1.5 font-semibold">{p.nom}</h2>{p.paragraphes.map((x) => { const t = v[x.id] ?? x.texte
      return <textarea key={x.id} value={t} rows={1} spellCheck aria-label={`${p.nom}, paragraphe`} onKeyDown={(e) => { if (e.key === 'Enter') e.preventDefault() }} onChange={(e) => setV({ ...v, [x.id]: e.target.value.replace(/[\r\n]+/g, ' ') })} className={cn(champ, 'deplie mb-1 h-auto resize-none border-transparent bg-fond-2 py-1.5', t !== x.texte && 'border-l-4 border-action bg-fond')} /> })}</section>)}</div></div>
    <footer className="flex shrink-0 items-center gap-2 border-t border-trait px-5 py-2.5"><Bouton genre="plein" disabled={!n} onClick={enregistrer}>Enregistrer</Bouton><Bouton genre="nu" onClick={async () => { if (!n || await confirmer('Abandonner vos modifications ?', 'Abandonner', undefined, true)) fini() }}>Annuler</Bouton><Bouton genre="nu" onClick={() => ouvrirPoste(chemin, source, true)}>Ouvrir dans LibreOffice</Bouton><span role="status" className="text-xs text-encre-2">{n > 0 && `${n} paragraphe${n > 1 ? 's modifiés' : ' modifié'}`}</span></footer></div>
}
export default function FicheDocument({ source, chemin, niveau, cadre }: { source: string; chemin: string; niveau: string; cadre: Cadre }) {
  const etat = useEtat(), nom = chemin.split('/').pop()!, ext = nom.includes('.') ? nom.split('.').pop()!.toLowerCase() : '', p = q({ chemin, source }), url = '/api/fichier' + p, cle = `doc:${source}/${chemin}`
  const texte = TEXTES.has(ext), page = PAGES.has(ext), lu = useLecture<{ texte: string; tronque: boolean; lien?: string }>(texte ? '/texte' + p : null), [edite, setEdite] = useState<'' | 'texte' | 'paragraphes'>(store.drafts.has(cle) ? 'texte' : store.drafts.has(`para:${source}/${chemin}`) ? 'paragraphes' : ''), [actifs, setActifs] = useState(false), [scripts, setScripts] = useState(false), [version, setVersion] = useState(0), [illisible, setIllisible] = useState(false)
  // Scripts inactifs par défaut ; l'activation vaut pour cette page, tant qu'elle est affichée.
  useEffect(() => { if (page) fetch(url).then((r) => r.text()).then((t) => setScripts(/<script\b|\son[a-z]+\s*=/i.test(t)), () => {}) }, [url, page, version])
  const ouvrir = async () => {
    if (lu.donnee?.lien) return ouvrirSite(lu.donnee.lien)
    const reste = niveau ? chemin.slice(niveau.length + 1) : chemin, sous = reste.includes('/') ? reste.slice(0, reste.lastIndexOf('/')) : ''
    const info: Doc | undefined = store.documents.get(routeDoc({ source, chemin })) ?? (await api('GET', '/documents' + q({ chemin: niveau, sous })).catch(() => null))?.documents?.find((d: Doc) => d.chemin === chemin && d.source === source)
    if (/^https?:\/\//i.test(info?.url || '')) window.open(info!.url, '_blank', 'noopener,noreferrer'); else ouvrirPoste(chemin, source)
  }
  const fermer = () => { setEdite(''); setVersion(version + 1); if (texte) relire('/texte' + p) }
  const actions: ReactNode = !edite && <>
    {page && scripts && !etat?.distant.a_distance && <Bouton genre="nu" aria-pressed={actifs} title={actifs ? 'Recharger la page sans ses scripts' : 'Cadre isolé : la page n’accède ni à GoldenBrain ni à vos notes, mais peut contacter Internet'} onClick={() => setActifs(!actifs)}>{actifs ? 'Désactiver les scripts' : 'Activer les scripts'}</Bouton>}
    {ext === 'pdf' && <Bouton genre="nu" title="Un PDF ne se modifie pas de façon fiable dans un navigateur" onClick={() => ouvrirPoste(chemin, source, true)}>LibreOffice Draw</Bouton>}{BUREAU.has(ext) && <Bouton genre="nu" onClick={() => ouvrirPoste(chemin, source, true)}>LibreOffice</Bouton>}
    <Bouton genre="nu" onClick={ouvrir}>Ouvrir</Bouton><Telecharger chemin={chemin} source={source} />{source !== 'poste' && <BoutonSupprimer chemin={chemin} source={source} cadre={cadre} />}
    {page || texte ? lu.donnee?.tronque ? <span className="text-xs text-encre-2">Trop long pour être modifié ici</span> : <Bouton data-modifier onClick={() => setEdite('texte')}><Pencil />{page ? 'Modifier le code' : 'Modifier'}</Bouton> : PARAGRAPHES.has(ext) && <Bouton data-modifier onClick={() => setEdite('paragraphes')}><Pencil />Modifier le texte</Bouton>}</>
  const media = 'mx-auto max-h-full max-w-full object-contain'
  return <Page cadre={cadre} tete={<><Fil niveau={niveau} /><div className="flex items-center gap-1"><MarquePage chemin={chemin} source={source} nom={nom} className="-ml-1.5" /><h1 className="min-w-0 truncate text-[21px] font-semibold leading-8 tracking-tight" title={chemin}>{nom}</h1></div></>} actions={actions}>
    {edite === 'texte' ? <Edition cle={cle} porte={porteTexte(chemin, source)} ext={ext} plie={PLIES.has(ext)} nom={'Contenu de ' + nom} fermer={fermer} /> : edite === 'paragraphes' ? <Paragraphes chemin={chemin} source={source} fermer={fermer} />
      : <div className="min-h-0 flex-1 overflow-auto">{illisible ? <Vide>Ce fichier ne peut pas être affiché ici : utilisez « Ouvrir ».</Vide>
        : page ? <iframe key={String(actifs) + version} sandbox={actifs ? 'allow-scripts' : ''} title={nom} className="h-full w-full bg-white" src={etat?.distant.a_distance ? url : `/api/page-web/${actifs ? 'active' : 'fixe'}/${encodeURIComponent(source)}/${enc(chemin)}`} />
        : IMAGES.has(ext) ? <div className="h-full p-4"><img src={url} alt={nom} onError={() => setIllisible(true)} className={media} /></div> : SONS.has(ext) ? <div className="p-6"><audio src={url} controls onError={() => setIllisible(true)} className="w-full" /></div> : VIDEOS.has(ext) ? <video src={url} controls onError={() => setIllisible(true)} className={media} />
        : ext === 'pdf' ? <Pdf adresse={url} nom={nom} attente="Chargement…" /> : BUREAU.has(ext) ? <Pdf key={version} adresse={'/api/apercu' + p} nom={nom} attente="Conversion en cours, quelques secondes la première fois…" />
        : ext === 'url' && lu.donnee ? <Vide>{lu.donnee.lien ? <a href={lu.donnee.lien} target="_blank" rel="noopener noreferrer" className="inline-flex max-w-full items-center gap-2 break-all text-action underline"><Globe className="size-4 shrink-0" />{lu.donnee.lien}</a> : 'Ce lien ne contient pas d’adresse de site : utilisez « Modifier ».'}</Vide>
        : texte ? lu.donnee ? <div className="px-5 py-4">{lu.donnee.tronque && <p role="note" className="mb-3 rounded-md bg-or-doux px-3 py-2 text-or-encre">Fichier tronqué : seul le début est affiché.</p>}{ext === 'md' ? <Md texte={lu.donnee.texte} long /> : <pre className={cn('font-mono text-xs leading-relaxed', PLIES.has(ext) && 'whitespace-pre-wrap break-words')}>{lu.donnee.texte}</pre>}</div> : lu.erreur ? <Echec message={lu.erreur} reessayer={() => relire('/texte' + p)} /> : <Attente />
        : <Vide>Pas d’aperçu pour ce type de fichier : utilisez « Ouvrir » ou « Télécharger ».</Vide>}</div>}</Page>
}
