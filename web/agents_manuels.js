// Rôle : section « Lancés à la main » de l'écran « En cours » — sessions Claude Code, Codex, Antigravity, OpenCode ouvertes
// dans un terminal hors GoldenBrain (harnais, dossier, état, mémoire, depuis) — et rappel, dans une tâche, des sessions qui
// lui sont rattachées. INV-MANUELS-1, INV-MANUELS-3.
// Frontières : GET /api/agents-manuels, POST /api/agents-manuels/{pid}/rattacher ; module chargé à la demande (hors premier
// affichage) ; aucun geste sur le processus : l'arrêter se fait dans son terminal.
import { t, tn, LOCALE } from './langues.js';
import { h, remplacer, depuis } from './dom.js';
import { api, post } from './api.js';
import { S, parcourir, titreTache, ouvrir, erreur } from './store.js';
import { formulaire } from './dialogue.js';

const GO = 1024 ** 3;
const go = (o) => (o / GO).toLocaleString(LOCALE, { maximumFractionDigits: 1 });
const NOMS = { claude: 'Claude Code', codex: 'Codex', agy: 'Antigravity', opencode: 'OpenCode' };
const FERMES = new Set(['fait', 'cloture', 'abandonne']);

async function rattacher(s, apres) {
  const taches = [...parcourir(S.arbre || [])].filter((n) => n.type === 'tache' && !FERMES.has(n.statut))
    .map((n) => ({ valeur: n.id, libelle: n.titre || n.id }));
  if (!taches.length) { erreur(t('manuels.aucune_tache')); return; }
  const r = await formulaire({ titre: t('manuels.rattacher_titre'), texte: t('manuels.rattacher_texte', { dossier: s.dossier || '—' }),
    champs: [{ nom: 'tache', label: t('manuels.tache'), type: 'select', options: taches, valeur: s.tache || taches[0].valeur }], valider: t('manuels.rattacher') });
  if (!r?.tache) return;
  try { await post(`/agents-manuels/${s.pid}/rattacher`, { tache: r.tache }); await apres(); } catch (e) { erreur(e.message); }
}

function ligne(s, apres) {
  return h('li', { class: 'am-ligne', 'data-id': 'am-session', 'data-pid': s.pid },
    h('span', { class: `am-etat e-${s.etat}`, 'data-id': 'am-etat' }, t(`manuels.etat_${s.etat}`)),
    h('b', { class: 'am-harnais' }, NOMS[s.harnais] || s.harnais),
    h('span', { class: 'am-dossier', title: s.dossier }, s.dossier || '—'),
    h('span', { class: 'tr-raison' }, t('manuels.memoire', { go: go(s.rss_o) })),
    h('span', { class: 'tr-raison', title: s.depuis }, t('encours.depuis', { duree: depuis(s.depuis) })),
    s.tache ? h('button', { class: 'btn petit', type: 'button', 'data-id': 'am-tache', onclick: () => ouvrir(s.tache) }, titreTache(s.tache)) : h('span', { class: 'tr-raison' }, t('manuels.non_rattachee')),
    h('button', { class: 'btn petit', type: 'button', 'data-id': 'am-rattacher', onclick: () => rattacher(s, apres) }, t('manuels.rattacher')));
}

/** Remplit `zone` ; sans session (ou sous Windows), la section n'apparaît pas. */
export async function dessinerManuels(zone) {
  let d;
  try { d = await api('/agents-manuels'); } catch (e) { erreur(e.message); return; }
  const ss = d.sessions || [];
  if (!zone.isConnected) return;
  if (!ss.length) { remplacer(zone); return; }
  const total = ss.reduce((a, s) => a + (s.rss_o || 0), 0);
  remplacer(zone, h('section', { class: 'au-groupe tr-manuels', 'data-id': 'tr-manuels', 'aria-label': t('manuels.titre') },
    h('h3', null, t('manuels.titre'), ' ', h('span', { class: 'n' }, ss.length)),
    // INV-SIMULT-1 inchangé : la mémoire de ces sessions explique l'occupation sans entrer dans la régulation.
    h('p', { class: 'au-date', 'data-id': 'am-memoire' }, tn('manuels.resume', ss.length, { go: go(total) })),
    h('ul', { class: 'au-liste' }, ss.map((s) => ligne(s, () => dessinerManuels(zone))))));
}

/** Dans une tâche : rappel des sessions manuelles qui lui sont rattachées, juste après l'encart. */
export async function dansTache(ancre, tache) {
  let d;
  try { d = await api('/agents-manuels'); } catch { return; }
  ancre.parentNode?.querySelector('[data-id=am-dans-tache]')?.remove();
  const ss = (d.sessions || []).filter((s) => s.tache === tache);
  if (!ss.length || !ancre.isConnected) return;
  ancre.after(h('p', { class: 'note', 'data-id': 'am-dans-tache' }, t('manuels.dans_tache'), ' ',
    ss.map((s) => `${NOMS[s.harnais] || s.harnais} (${t(`manuels.etat_${s.etat}`)}, ${s.dossier || '—'})`).join(' · ')));
}
