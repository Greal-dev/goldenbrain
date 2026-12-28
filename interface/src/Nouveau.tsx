// Créer une tâche, une note, un lien, une routine ou un projet.
import { useRef, useState } from 'react'
import { X } from 'lucide-react'
import { aller, api, rafraichir, route, routeDoc, store, tenter, useEtat } from './donnees'
import { Bouton, Champ, Fenetre, champ, cn } from './composants'
import { OptionsNiveaux, aEcrire, creation, type Genre } from './creation'

const GENRES: Record<Genre, { nom: string; titre: string; bouton: string; champ: string; invite: string }> = {
  tache: { nom: 'Tâche', titre: 'Nouvelle tâche', bouton: 'Créer la tâche', champ: 'Titre', invite: 'Que faut-il faire ?' }, note: { nom: 'Note', titre: 'Nouvelle note', bouton: 'Créer la note', champ: 'Titre', invite: 'De quoi parle cette note ?' }, lien: { nom: 'Lien', titre: 'Nouveau lien', bouton: 'Créer le lien', champ: 'Nom', invite: 'Nom du site' },
  routine: { nom: 'Routine', titre: 'Nouvelle routine', bouton: 'Créer la routine', champ: 'Titre', invite: 'Qu’est-ce qui revient ?' }, projet: { nom: 'Projet', titre: 'Nouveau projet', bouton: 'Créer le projet', champ: 'Nom', invite: 'Nom du projet' } }
// Liste éditable : Entrée ajoute ; une ligne saisie sans Entrée compte aussi.
function Lignes({ nom, invite, aide, valeurs, changer }: { nom: string; invite: string; aide?: string; valeurs: string[]; changer: (v: string[]) => void }) {
  const fin = useRef<HTMLInputElement>(null), l = [...valeurs.slice(0, -1), valeurs.at(-1) ?? '']
  return <fieldset><legend className="mb-1 text-[13px] font-medium">{nom}</legend>{aide && <p className="mb-1 text-xs text-encre-2">{aide}</p>}<div className="space-y-1">{l.map((v, i) => { const derniere = i === l.length - 1
    return <div key={i} className="flex gap-1"><input ref={derniere ? fin : null} value={v} maxLength={200} aria-label={derniere ? invite : nom} placeholder={derniere ? invite : ''} onChange={(e) => changer(l.map((x, k) => (k === i ? e.target.value : x)))}
      onKeyDown={(e) => { if (e.key === 'Enter' && !e.ctrlKey) { e.preventDefault(); if (derniere && v.trim()) changer([...l, '']); setTimeout(() => fin.current?.focus()) } }} className={cn(champ, 'h-8')} />{!derniere && <Bouton genre="nu" taille="icone" aria-label="Retirer" onClick={() => changer(l.filter((_, k) => k !== i))}><X /></Bouton>}</div> })}</div></fieldset>
}
const JOURS = [['lun', 'Lundi'], ['mar', 'Mardi'], ['mer', 'Mercredi'], ['jeu', 'Jeudi'], ['ven', 'Vendredi'], ['sam', 'Samedi'], ['dim', 'Dimanche']]
function Formulaire({ depart, fermer }: { depart: { genre: Genre; niveau: string }; fermer: () => void }) {
  const etat = useEtat(), [genre, setGenre] = useState(depart.genre), g = GENRES[genre], tache = genre === 'tache' || genre === 'routine', [occupe, setOccupe] = useState(false)
  const [f, setF] = useState({ titre: store.drafts.get('new-task') || '', niveau: depart.niveau || etat?.capture || '', parent: depart.niveau, texte: '', adresse: '', objectif: '', echeance: '', priorite: '', chaque: false, rythme: 'quotidien', jour: 'lun', date: '1', heure: '08:00', libre: '' })
  const [fini, setFini] = useState<string[]>([]), [etapes, setEtapes] = useState<string[]>([])
  const pose = (c: Partial<typeof f>) => { setF({ ...f, ...c }); if (c.titre !== undefined) store.drafts.set('new-task', c.titre) }
  const net = (l: string[]) => l.map((x) => x.trim()).filter(Boolean)
  const creer = async () => {
    const titre = f.titre.trim()
    if (!titre || occupe) return
    setOccupe(true)
    await tenter(async () => {
      let hash: string
      if (genre === 'note') { const contenu = f.texte.trim(), { chemin } = await api('POST', '/note', { dossier: f.parent, titre, contenu }); if (!contenu) aEcrire.poser(chemin); hash = route('note', chemin) }
      else if (genre === 'lien') { const { chemin } = await api('POST', '/site', { dossier: f.parent, titre, adresse: f.adresse.trim() }); hash = routeDoc({ chemin }) }
      else if (genre === 'projet') hash = route('niveau', (await api('POST', '/projet', { niveau: f.parent, nom: titre, objectif: f.objectif.trim() })).chemin)
      else {
        const [h, m] = f.heure.split(':').map(Number), corps: Record<string, unknown> = { niveau: f.niveau, titre }
        if (genre === 'routine') { corps.routine = { quotidien: `quotidien ${f.heure}`, ouvre: `${m} ${h} * * 1-5`, hebdo: `hebdo ${f.jour} ${f.heure}`, mensuel: `mensuel ${f.date} ${f.heure}`, autre: f.libre.trim() }[f.rythme]; if (f.chaque) corps.occurrence = 'tache' }
        else { if (f.echeance) corps.echeance = f.echeance; if (f.priorite) corps.priorite = f.priorite }
        if (net(fini).length) corps.fini = net(fini)
        if (net(etapes).length) corps.etapes = net(etapes)
        hash = route('tache', (await api('POST', '/tache', corps)).id)
      }
      store.drafts.delete('new-task'); await rafraichir(); fermer(); aller(hash)
    })
    setOccupe(false)
  }
  return <Fenetre ouvert fermer={fermer} titre={g.titre}><form className="space-y-4" onSubmit={(e) => { e.preventDefault(); creer() }}>
    <div role="radiogroup" aria-label="Que créer ?" className="flex w-fit rounded-md bg-fond-3 p-0.5">{(Object.keys(GENRES) as Genre[]).map((k, i, l) => <button key={k} type="button" role="radio" aria-checked={genre === k} tabIndex={genre === k ? 0 : -1} onClick={() => setGenre(k)}
      onKeyDown={(e) => { const p = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]; if (!p) return; e.preventDefault(); const n = (i + p + l.length) % l.length; setGenre(l[n]); (e.currentTarget.parentElement!.children[n] as HTMLElement).focus() }}
      className={cn('h-8 rounded px-3 text-encre-2', genre === k && 'bg-fond font-medium text-encre shadow-sm')}>{GENRES[k].nom}</button>)}</div>
    <Champ nom={g.champ}><input autoFocus required maxLength={200} autoComplete="off" placeholder={g.invite} value={f.titre} onChange={(e) => pose({ titre: e.target.value })} className={champ} /></Champ>
    {tache ? <Champ nom="Projet"><select value={f.niveau} onChange={(e) => pose({ niveau: e.target.value })} className={champ}><OptionsNiveaux choisi={f.niveau} /></select></Champ>
      : <Champ nom={genre === 'projet' ? 'Dans' : 'Projet'}><select value={f.parent} onChange={(e) => pose({ parent: e.target.value })} className={champ}><OptionsNiveaux racine choisi={f.parent} /></select></Champ>}
    {genre === 'projet' && <Champ nom="Objectif (facultatif)"><textarea rows={3} placeholder="Pourquoi ce projet, en une phrase ou deux" value={f.objectif} onChange={(e) => pose({ objectif: e.target.value })} className={cn(champ, 'h-auto py-2')} /></Champ>}
    {genre === 'lien' && <Champ nom="Adresse"><input type="url" required maxLength={2000} pattern="https?://.+" title="Une adresse commençant par https:// ou http://" placeholder="https://" autoComplete="off" value={f.adresse} onChange={(e) => pose({ adresse: e.target.value })} className={champ} /></Champ>}
    {genre === 'note' && <Champ nom="Contenu (facultatif)"><textarea rows={7} placeholder="Vide, la note s’ouvre prête à écrire" value={f.texte} onChange={(e) => pose({ texte: e.target.value })} className={cn(champ, 'h-auto py-2')} /></Champ>}
    {genre === 'routine' && <><div className="grid grid-cols-3 gap-3"><Champ nom="Fréquence"><select value={f.rythme} onChange={(e) => pose({ rythme: e.target.value })} className={champ}><option value="quotidien">Chaque jour</option><option value="ouvre">Du lundi au vendredi</option><option value="hebdo">Chaque semaine</option><option value="mensuel">Chaque mois</option><option value="autre">Autre rythme</option></select></Champ>
      {f.rythme === 'hebdo' && <Champ nom="Jour"><select value={f.jour} onChange={(e) => pose({ jour: e.target.value })} className={champ}>{JOURS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}</select></Champ>}{f.rythme === 'mensuel' && <Champ nom="Jour du mois"><input type="number" required min={1} max={28} value={f.date} onChange={(e) => pose({ date: e.target.value })} className={champ} /></Champ>}
      {f.rythme === 'autre' ? <Champ nom="Expression"><input required placeholder="0 8 1 2 *" title="minute, heure, jour, mois, jour de la semaine" value={f.libre} onChange={(e) => pose({ libre: e.target.value })} className={cn(champ, 'font-mono')} /></Champ> : <Champ nom="Heure"><input type="time" required value={f.heure} onChange={(e) => pose({ heure: e.target.value })} className={champ} /></Champ>}</div>
      <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={f.chaque} onChange={(e) => pose({ chaque: e.target.checked })} className="size-4 accent-(--action)" />Une sous-tâche par occurrence</label>{etat?.routines_en_pause && <p className="text-xs text-encre-2">Les routines sont en pause : celle-ci attendra leur reprise.</p>}</>}
    {tache && <><Lignes nom="Fini quand" invite="Ajouter un critère de fin" aide="Au moins une ligne conseillée." valeurs={fini} changer={setFini} /><Lignes nom="Déroulé" invite="Ajouter une étape" valeurs={etapes} changer={setEtapes} /></>}
    {genre === 'tache' && <div className="grid grid-cols-2 gap-3"><Champ nom="Échéance (facultative)"><input type="date" value={f.echeance} onChange={(e) => pose({ echeance: e.target.value })} className={champ} /></Champ><Champ nom="Priorité"><select value={f.priorite} onChange={(e) => pose({ priorite: e.target.value })} className={champ}><option value="">Aucune</option><option value="haute">Haute</option><option value="basse">Basse</option></select></Champ></div>}
    <div className="flex justify-end gap-2"><Bouton genre="nu" taille="m" onClick={fermer}>Annuler</Bouton><Bouton genre="plein" taille="m" type="submit" disabled={occupe}>{g.bouton}</Bouton></div></form></Fenetre>
}
export default function Nouveau() { const c = creation.use(); return c && <Formulaire key={c.genre + c.niveau} depart={c} fermer={() => creation.poser(null)} /> }
