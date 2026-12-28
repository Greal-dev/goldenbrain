import { useEffect, useRef } from 'react'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { appareils } from '../../gb/web/appareils.js'
import { remember } from '../../gb/web/core.js'
import { NOUVELLE, api, ceder, rafraichir, tenter, useEtat } from './donnees'
import { Bouton, BoutonGeste, Fenetre, cn } from './composants'
import { basculerRoutines } from './Exploration'
import { COQUES, choisirCoque, coque, type Coque, type Theme } from './socle'
import { fmtTime } from './taches'

const Appareils = () => { const z = useRef<HTMLDivElement>(null); useEffect(() => { appareils(z.current) }, []); return <div ref={z} className="zone-appareils set-devices" /> }
const Titre = ({ children }: { children: string }) => <h2 className="mb-1.5 text-[15px] font-semibold">{children}</h2>
function Choix<T extends string>({ nom, valeurs, valeur, changer }: { nom: string; valeurs: [T, string][]; valeur: T; changer: (v: T) => void }) {
  return <div className="flex items-center gap-3 py-1"><span className="w-24 text-encre-2">{nom}</span><div role="radiogroup" aria-label={nom} className="flex rounded-md bg-fond-3 p-0.5">{valeurs.map(([v, n]) => <button key={v} type="button" role="radio" aria-checked={v === valeur} onClick={() => changer(v)} className={cn('h-7 rounded px-2.5 text-[13px] text-encre-2', v === valeur && 'bg-fond font-medium text-encre shadow-sm')}>{n}</button>)}</div></div>
}
export const ancienne = () => { remember(NOUVELLE, 'ancienne'); ceder() }
export default function Parametres({ ouvert, fermer, theme, setTheme, trois, setTrois }: { ouvert: boolean; fermer: () => void; theme: Theme; setTheme: (t: Theme) => void; trois?: boolean; setTrois?: (t: boolean) => void }) {
  const etat = useEtat(), actuelle = coque.use()
  if (!etat) return null
  const profils = new Map(etat.profils.map((p) => [p.id, p])), ordre = [...etat.ordre.filter((x) => profils.has(x)), ...etat.profils.map((p) => p.id).filter((x) => !etat.ordre.includes(x))]
  const envoyer = (corps: Record<string, unknown>) => tenter(async () => { await api('POST', '/profils', corps); await rafraichir() })
  const bouger = (i: number, d: number) => { const n = [...ordre];[n[i], n[i + d]] = [n[i + d], n[i]]; return envoyer({ ordre: n }) }, t = etat.telegram
  return <Fenetre cote ouvert={ouvert} fermer={fermer} titre="Paramètres"><div className="space-y-7">
    <section><Titre>Interface</Titre><div role="radiogroup" aria-label="Interface" className="mb-3 grid gap-1.5">{COQUES.map(({ id, nom, dit }) => <button key={id} type="button" role="radio" data-coque-choix={id} aria-checked={id === actuelle} onClick={() => (id === 'ancienne' ? ancienne() : choisirCoque(id as Coque))}
      className={cn('rounded-lg border border-trait px-3 py-2 text-left hover:bg-fond-2', id === actuelle && 'border-action bg-action-doux hover:bg-action-doux')}><span className="block font-medium">{nom}</span><span className="block text-[13px] text-encre-2">{dit}</span></button>)}</div>
      {setTrois && <Choix nom="Disposition" valeurs={[['2', 'Deux volets'], ['3', 'Trois volets']]} valeur={trois ? '3' : '2'} changer={(v) => setTrois(v === '3')} />}<Choix nom="Thème" valeurs={[['auto', 'Système'], ['clair', 'Clair'], ['sombre', 'Sombre']]} valeur={theme} changer={setTheme} /></section>
    <section><Titre>Harnais</Titre><p className="mb-2 text-[13px] text-encre-2">Quand un profil atteint sa limite, le suivant dans l’ordre de repli prend le relais.</p><ol className="divide-y divide-trait">{ordre.map((id, i) => { const p = profils.get(id)!
      return <li key={id} className="flex items-start gap-2 py-2"><span className="w-5 text-encre-2">{i + 1}</span><div className="min-w-0 flex-1"><p className="font-medium">{p.libelle}{p.defaut && <span className="ml-2 rounded-full bg-action-doux px-2 py-0.5 text-xs text-action">Par défaut</span>}</p>
        <p className="text-xs text-encre-2">{[p.harnais, p.installe ? 'installé' : 'non installé', p.verifie === false && 'non vérifié'].filter(Boolean).join(', ')}</p>{p.epuise_jusqua && <p className="text-xs text-or-encre">Épuisé jusqu’à {fmtTime(p.epuise_jusqua) || p.epuise_jusqua}</p>}
        <span className="mt-1 flex gap-1">{!p.defaut && <BoutonGeste className="h-7" disabled={!p.installe} geste={() => envoyer({ defaut: id })}>Choisir par défaut</BoutonGeste>}{p.epuise_jusqua && <BoutonGeste className="h-7" geste={() => envoyer({ reactiver: id })}>Réactiver</BoutonGeste>}</span></div>
        <BoutonGeste genre="nu" taille="icone" aria-label={'Monter ' + p.libelle} disabled={!i} geste={() => bouger(i, -1)}><ArrowUp /></BoutonGeste><BoutonGeste genre="nu" taille="icone" aria-label={'Descendre ' + p.libelle} disabled={i === ordre.length - 1} geste={() => bouger(i, 1)}><ArrowDown /></BoutonGeste></li> })}</ol></section>
    <section><Titre>Routines</Titre><p className={cn('mb-2', etat.routines_en_pause && 'font-medium text-or-encre')}>{etat.routines_en_pause ? 'En pause : aucun déclenchement' : 'Actives'}</p><Bouton onClick={() => basculerRoutines(etat.routines_en_pause)}>{etat.routines_en_pause ? 'Reprendre' : 'Mettre en pause'}</Bouton></section>
    {!etat.distant.a_distance && <section><Appareils /></section>}
    <section><Titre>Telegram</Titre><p className={cn(t?.erreur && 'text-danger')}>{!t ? 'État inconnu' : t.erreur ? 'En erreur : ' + t.erreur : t.actif ? 'Actif' : t.configure ? 'Configuré, inactif' : 'Non configuré'}</p><p className="text-xs text-encre-2">Le bot se configure dans le fichier de configuration.</p></section>
  </div></Fenetre>
}
