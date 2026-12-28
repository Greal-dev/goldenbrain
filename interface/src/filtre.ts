// Filtre écrit de l'Atelier : mots libres et qualificatifs, « - » pour exclure.
import type { Etat, Tache } from './donnees'
import { aMoi, isoDay } from './taches'

export const plat = (s: string) => s.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
const ESTS: Record<string, (t: Tache, e: Etat | null) => boolean> = {
  ouvert: (t) => t.groupe !== 'clos' && !t.reportee, reporte: (t) => !!t.reportee, clos: (t) => t.groupe === 'clos', amoi: (t, e) => aMoi(e, t), question: (t, e) => t.statut === e?.roles.attente_utilisateur, valider: (t, e) => aMoi(e, t) && t.statut === e?.roles.termine, retard: (t) => t.groupe !== 'clos' && !!t.echeance && t.echeance < isoDay(),
  important: (t) => t.importante, actif: (t) => t.active, routine: (t) => t.routine_active, mere: (t) => !t.parent,
}
export const AIDES: [string, string][] = [['est:ouvert', 'non terminées'], ['est:amoi', 'attendent votre réponse ou validation'], ['est:question', 'un agent attend votre réponse'], ['est:valider', 'terminées, à valider'], ['est:retard', 'échéance passée'], ['est:important', 'avec une étoile'], ['est:actif', 'agent au travail'], ['est:routine', 'récurrentes'], ['est:reporte', 'mises de côté jusqu’à une date'], ['est:clos', 'terminées, validées ou annulées'],
  ['prio:haute', 'priorité haute'], ['statut:', 'début du libellé, ex. statut:en'], ['projet:', 'nom contenu, ex. projet:maison'], ['-mot', 'exclut un mot ou un qualificatif']]
/** Un mot inconnu cherche dans le titre et le projet ; un qualificatif inconnu est signalé. */
export function compiler(filtre: string, etat: Etat | null): { garde: (t: Tache) => boolean; inconnus: string[] } {
  const inconnus: string[] = [], tests: ((t: Tache) => boolean)[] = []
  for (const brut of filtre.match(/-?[\p{L}]+:"[^"]*"|\S+/gu) ?? []) {
    const non = brut.length > 1 && brut[0] === '-', mot = plat(non ? brut.slice(1) : brut), m = /^(est|statut|projet|prio):"?([^"]*)"?$/.exec(mot)
    let f: ((t: Tache) => boolean) | undefined
    if (!m) f = (t) => plat(t.titre + ' ' + t.niveau).includes(mot)
    else if (!m[2]) continue
    else if (m[1] === 'est') { const e = ESTS[m[2]]; if (e) f = (t) => e(t, etat); else { if (!Object.keys(ESTS).some((k) => k.startsWith(m[2]))) inconnus.push(brut); continue } }
    else if (m[1] === 'statut') f = (t) => plat(t.libelle).startsWith(m[2]) || t.statut.startsWith(m[2])
    else if (m[1] === 'projet') f = (t) => plat(t.niveau).includes(m[2])
    else f = (t) => (t.priorite || 'aucune').startsWith(m[2])
    const g = f; tests.push(non ? (t) => !g(t) : g)
  }
  return { garde: (t) => tests.every((x) => x(t)), inconnus }
}
