// Rôle : bandeau haut — tours en cours, compteurs (dont « Aujourd'hui »), panneau de propositions, recherche, nouvelle tâche.
// Frontières : lit S ; les créations passent par l'API puis ouvrent la tâche.
import { t, tn } from './langues.js';
import { h, $, depuis, heure, remplacer } from './dom.js';
import { S, on, emit, ouvrir, ouvrirVue, erreur } from './store.js';
import { ouvert } from './interface.js';
import { post, api } from './api.js';
import { charger, onDemand } from './paresseux.js';
import { initRecherche } from './recherche.js';
import { dessinerAlertes } from './vigie.js';
import { deroulant } from './deroulant.js';
// INV-REACTIVITE-1 : formulaires et propositions ne servent qu'un clic, leurs modules arrivent avec lui.
export const nouvelleTache = onDemand('task-form', 'nouvelleTache');
const ouvrirNouvelle = (pre) => nouvelleTache(pre).catch((e) => erreur(e.message));

function pastilleTour(x) {
  // INV-VIGIE-1 : phrase d'activité et fraîcheur ; un silence prolongé se dit à la place.
  const s = x.signe;
  const dernier = s?.silencieux ? t('bandeau.silencieux', { duree: depuis(s.depuis) }) : s ? t('bandeau.signe', { phrase: s.phrase, duree: depuis(s.depuis) })
    : (x.dernier || '').split('\n').filter(Boolean).at(-1) || t('bandeau.demarrage');
  return h('button', {
    class: `tour${S.selection === x.tache ? ' sel' : ''}${s?.silencieux ? ' silence' : ''}`, type: 'button', role: 'listitem',
    title: `${x.titre}\n${dernier}`, onclick: () => ouvrir(x.tache),
  }, x.pause_ram || s?.pause_manuelle ? h('span', { class: 'etat pause-ram' }, '⏸') : h('span', { class: 'tourne' }),
  h('span', { class: 'tour-txt' }, h('b', null, x.titre), h('span', { class: 'tour-act' }, s?.pause_manuelle ? t('bandeau.pause_manuelle') : x.pause_ram ? t('bandeau.pause_ram') : dernier)),
  h('span', { class: 'tour-t' }, depuis(x.depuis)));
}

// INV-POSTE-1 : bandeau discret tant que le poste est réservé (une porte lourde tourne, les épreuves des autres attendent).
function dessinerPoste(p) {
  const zone = $('#poste-reserve');
  zone.hidden = !p;
  if (!p) return;
  remplacer(zone, h('span', { class: 'maj-t' }, h('b', null, t('bandeau.poste_reserve')),
    t(p.motif ? 'bandeau.poste_par_motif' : 'bandeau.poste_par', { tache: p.tache, motif: p.motif, heure: heure(p.depuis) })
    + (p.file?.length ? t('bandeau.poste_file', { liste: p.file.map((e, i) => `${i + 1}. ${e.tache}`).join(', ') }) : '')),
  h('button', { type: 'button', class: 'btn petit', title: t('bandeau.liberer_titre'),
    onclick: () => post('/poste/liberer', {}).catch((x) => erreur(x.message)) }, t('bandeau.liberer')));
}

// INV-RESEAU-1 : bandeau tant qu'un fournisseur est injoignable (réseau perdu, ou un seul fournisseur en panne).
function dessinerReseau(r) {
  const zone = $('#reseau-perdu');
  const hors = Object.entries(r?.hors || {});
  zone.hidden = !hors.length;
  if (zone.hidden) return;
  const ags = tn('bandeau.agents_attente', r.en_attente || 0);
  remplacer(zone, h('span', { class: 'maj-t' }, r.perdu_depuis
    ? [h('b', null, t('bandeau.reseau_perdu', { heure: heure(r.perdu_depuis) })), t('bandeau.reseau_suite', { agents: ags })]
    : [h('b', null, t('bandeau.fournisseur', { noms: hors.map(([k]) => k).join(', ') })), t('bandeau.fournisseur_suite', { heure: heure(hors[0][1]), agents: ags })]));
}

export function dessinerBandeau() {
  const e = S.etat;
  $('#n-tours').textContent = e.tours.length;
  for (const [cle, n] of [['avalider', e.moi_valider], ['questions', e.moi_questions], ['afaire', e.moi_faire]]) { // INV-MAIN-4 : trois pastilles
    $(`#n-${cle}`).textContent = n || 0;
    $(`#btn-${cle}`).classList.toggle('alerte', n > 0);
  }
  const moi = (e.moi_valider || 0) + (e.moi_questions || 0) + (e.moi_faire || 0); // repère d'attention : les trois « À moi » vivent dans « Menu » (INV-BARRE-1)
  $('#n-menu').textContent = moi;
  $('#n-menu').hidden = !moi;
  $('#btn-menu').classList.toggle('alerte', moi > 0);
  $('#n-recent').textContent = e.recent || 0;
  $('#btn-recent').setAttribute('aria-pressed', String(!S.selection && S.vue === 'etiquette' && S.portee === 'recent'));
  $('#n-retard').textContent = e.en_retard || 0;
  $('#btn-aujourdhui').setAttribute('aria-pressed', String(!S.selection && S.vue === 'aujourdhui'));
  $('#btn-aujourdhui').classList.toggle('alerte', (e.en_retard || 0) > 0);
  $('#n-props').textContent = e.propositions;
  $('#n-decisions').textContent = e.decisions || 0;
  $('#btn-decisions').setAttribute('aria-pressed', String(!S.selection && S.vue === 'decisions'));
  $('#btn-decisions').classList.toggle('alerte', (e.decisions || 0) > 0);
  $('#btn-equipe').setAttribute('aria-pressed', String(!S.selection && S.vue === 'equipe'));
  $('#btn-workflow').setAttribute('aria-pressed', String(!S.selection && S.vue === 'workflow'));
  $('#btn-guide').setAttribute('aria-pressed', String(!S.selection && S.vue === 'guide'));
  $('#btn-props').classList.toggle('alerte', e.propositions > 0);
  dessinerPoste(e.poste);
  dessinerAlertes($('#vigie-alertes'), e.alertes_vigie);
  dessinerReseau(e.reseau);
  const cont = $('#tours');
  remplacer(cont, e.tours.length ? e.tours.map(pastilleTour) : h('span', { class: 'aucun' }, t('bandeau.aucun_actif')));
  dessinerFile(e.file || []);
  props?.redessiner();
}

// INV-ORDO-1, INV-ORDO-2 : rang et motif de chaque tour en file, ou les prérequis qu'il attend.
function dessinerFile(file) {
  $('#lib-file').hidden = !file.length;
  $('#n-file').textContent = file.length;
  remplacer($('#file'), file.map((f) => {
    const rang = f.rang ? (f.rang === 1 ? t('bandeau.rang1') : t('bandeau.rang', { n: f.rang })) : '';
    const act = f.attend.length ? t('bandeau.attend', { liste: f.attend.join(', ') })
      : `${rang ? t('bandeau.rang_motif', { rang, motif: f.motif }) : t('bandeau.en_file')}${f.raison ? ` · ${f.raison}` : ''}`; // INV-VIGIE-2
    return h('button', { class: `tour file-tour${S.selection === f.tache ? ' sel' : ''}`, type: 'button', role: 'listitem',
      'data-id': f.tache, title: `${f.titre}
${act}`, onclick: () => ouvrir(f.tache) },
    h('span', { class: 'tour-txt' }, h('b', null, f.titre), h('span', { class: 'tour-act' }, act)));
  }));
}

// INV-DEROULANT-1 : « Propositions (n) » déroule le panneau compact, rien de permanent à l'écran.
let props = null;
const dessinerPanneau = (corps) => charger('propositions').then(({ listePropositions, enAttente }) => {
  remplacer(corps, enAttente().length ? listePropositions(enAttente()) : h('p', { class: 'vide' }, t('bandeau.aucune_proposition')));
}).catch((e) => erreur(e.message));

const RYTHMES = { 'a-la-demande': t('bandeau.rythme_demande'), quotidien: t('bandeau.rythme_quotidien'), hebdomadaire: t('bandeau.rythme_hebdo') };
export async function chargerRevue() {
  if (!ouvert('jardinage')) return;
  try {
    const j = await api('/jardinage');
    const q = (iso) => (iso ? heure(iso) : t('bandeau.jamais'));
    $('#btn-revue').title = t('bandeau.revue_titre', { rythme: RYTHMES[j.rythme] || j.rythme, derniere: q(j.derniere), prochaine: j.prochaine ? heure(j.prochaine) : t('bandeau.aucune_planifiee') });
  } catch (e) { erreur(e.message); }
}
async function lancerRevue() {
  if (!confirm(t('bandeau.revue_confirmer'))) return; // lance un assistant IA : coût et quota dits avant (audit L3, A3)
  const b = $('#btn-revue');
  b.disabled = true;
  try {
    const { tache } = await post('/jardinage');
    emit('recharger');
    if (tache) ouvrir(tache);
  } catch (e) { erreur(e.message); }
  b.disabled = false;
  chargerRevue();
}

export function initBandeau() {
  $('#btn-revue').addEventListener('click', lancerRevue);
  chargerRevue();
  $('#marque').addEventListener('click', () => ouvrir(null));
  $('#btn-nouvelle').addEventListener('click', () => ouvrirNouvelle());
  on('nouvelle', ouvrirNouvelle);
  $('#btn-routine').addEventListener('click', () => charger('routines').then((m) => m.nouvelleRoutine()).catch((e) => erreur(e.message)));
  $('#btn-chaines').addEventListener('click', () => charger('chaines').then((m) => m.ouvrirChaines(), (e) => erreur(e.message)));
  $('#btn-recent').addEventListener('click', () => ouvrirVue('etiquette', 'recent'));
  $('#btn-equipe').addEventListener('click', () => ouvrirVue('equipe'));
  $('#btn-workflow').addEventListener('click', () => ouvrirVue('workflow'));
  $('#btn-reglages').addEventListener('click', () => ouvrirVue('reglages'));
  $('#btn-guide').addEventListener('click', () => charger('guide').then((m) => m.ouvrirGuide(), (e) => erreur(e.message)));
  $('#btn-mail').addEventListener('click', () => ouvrirVue('mail'));
  $('#btn-consignes').addEventListener('click', () => ouvrirVue('consignes'));
  $('#btn-connecteurs').addEventListener('click', () => ouvrirVue('connecteurs'));
  props = deroulant({ bouton: $('#btn-props'), panneau: $('#panneau-props'), titre: t('apercus.propositions'),
    toutVoir: { libelle: t('apercus.tout_voir'), agir: () => ouvrirVue('decisions') }, remplir: dessinerPanneau });
  const rech = $('#recherche');
  initRecherche();
  document.addEventListener('keydown', (e) => {
    if (e.key === '/' && !e.ctrlKey && !e.metaKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)) { e.preventDefault(); rech.focus(); rech.select(); }
  });
  on('etat', dessinerBandeau);
  on('filtre', dessinerBandeau);
  on('selection', dessinerBandeau);
  on('props', () => props.redessiner());
  setInterval(dessinerBandeau, 30000);
}
