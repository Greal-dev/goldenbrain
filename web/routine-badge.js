// Rôle : repère d'une routine dans l'arbre (pastille d'horloge, libellé court, date lisible) — la part de routines.js que montre le premier affichage.
// Frontières : lit le repère `routine` des nœuds (INV-ROUTINE-5) ; aucune échéance calculée ici, le serveur la fournit (INV-ROUTINE-2).
// Création et bloc du détail restent dans routines.js, chargé au premier geste (INV-REACTIVITE-1).
import { t, LOCALE } from './langues.js';
import { h } from './dom.js';

export const ISSUES = { reussie: t('routines.issue_reussie'), echouee: t('routines.issue_echouee'), en_cours: t('routines.issue_en_cours'), sautee: t('routines.issue_sautee') };

// « aujourd’hui 08:00 », « demain 08:00 », sinon « lun. 23/11 08:00 ».
export function quand(iso) {
  if (!iso) return '';
  const d = new Date(iso), j = new Date();
  const hm = d.toLocaleTimeString(LOCALE, { hour: '2-digit', minute: '2-digit' });
  const ecart = Math.round((new Date(d.toDateString()) - new Date(j.toDateString())) / 864e5);
  if (ecart === 0) return t('routines.aujourdhui', { heure: hm });
  if (ecart === 1) return t('routines.demain', { heure: hm });
  return t('routines.date_heure', { date: d.toLocaleDateString(LOCALE, { weekday: 'short', day: '2-digit', month: '2-digit' }), heure: hm });
}

export function libelleRoutine(n) {
  const r = n.routine;
  if (r.etat === 'en-pause') return t('routines.en_pause');
  if (r.erreur) return t('routines.illisible');
  return r.prochaine ? `⏰ ${quand(r.prochaine)}` : t('routines.sans_echeance');
}

// Pastille de l'arbre : état de la routine à la place du statut, point de la dernière issue.
export function badgeRoutine(n) {
  const r = n.routine, d = r.derniere;
  const titre = [t('routines.titre_programme', { programme: r.programme }), r.etat === 'en-pause' ? t('routines.titre_pause') : t('routines.titre_prochaine', { quand: quand(r.prochaine) || '—' }),
    r.erreur ? t('routines.titre_illisible', { erreur: r.erreur }) : '', d ? t('routines.titre_derniere', { quand: quand(d.a), issue: ISSUES[d.issue] || d.issue }) : t('routines.jamais')].filter(Boolean).join('\n');
  return h('span', { class: `badge-st bs-routine${r.etat === 'en-pause' ? ' pause' : ''}`, 'data-statut': 'routine', title: titre },
    d ? h('span', { class: `issue i-${d.issue}`, 'aria-label': t('routines.aria_derniere', { issue: ISSUES[d.issue] || d.issue }) }) : null,
    libelleRoutine(n));
}
