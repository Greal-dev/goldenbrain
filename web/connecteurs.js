// Rôle : écran « Connecteurs » (#connecteurs) — pour chaque assistant IA du poste, ce qu'une tâche reçoit, les connecteurs
//        qu'il déclare (source, mode d'accès, état, poids) et un essai de joignabilité. Libellés partagés avec la fiche de tâche.
// Frontières : GET /api/connecteurs et POST /api/connecteurs/tester (poste seulement) ; ne modifie aucun réglage d'assistant.
//        Le choix par tâche est à connecteurs-tache.js.
// INV-CONN-4 : l'écran dit quels connecteurs agissent sans la demande d'accord (ceux que l'assistant déclare lui-même) et que
//        Codex et OpenCode ne reçoivent pas l'écriture.
// INV-CONN-1 : rien d'autre n'est montré que ce que l'inventaire renvoie (nom, programme ou adresse, nombre de variables).
//        Les connecteurs déclarés dans GoldenBrain (secrets au coffre) s'ajoutent et se retirent dans connecteurs-declarer.js (INV-CONN-2).
// INV-WEB-1 : tout passe par h().
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';
import { sectionDeclares } from './connecteurs-declarer.js';

export const inventaire = () => api('/connecteurs');
export const NOMS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode', copilot: 'Copilot', agy: 'Antigravity' };
export const nomAssistant = (nom) => NOMS[nom] || nom;
const SOURCES = { utilisateur: 'connecteurs.source_utilisateur', plugin: 'connecteurs.source_plugin', editeur: 'connecteurs.source_editeur', goldenbrain: 'connecteurs.source_goldenbrain' };
const ACCES = { stdio: 'connecteurs.acces_programme', http: 'connecteurs.acces_adresse' };
const ETATS = { pret: 'connecteurs.etat_pret', secret_manquant: 'connecteurs.etat_secret_manquant', desactive: 'connecteurs.etat_desactive', absent: 'connecteurs.etat_absent' };
export const libelleSource = (s) => (SOURCES[s] ? t(SOURCES[s]) : '—');
export const pastillePoids = () => h('span', { class: 'cx-poids', 'data-id': 'cx-lourd', title: t('connecteurs.lourd_titre') }, t('connecteurs.lourd'));

async function essayer(assistant, nom, sortie, bouton) {
  bouton.disabled = true;
  remplacer(sortie, t('connecteurs.essai_en_cours'));
  try {
    const r = await post('/connecteurs/tester', { harnais: assistant, nom });
    sortie.className = r.ok ? 'cx-essai ok' : 'cx-essai ko';
    remplacer(sortie, `${r.ok ? '✓' : '✗'} ${r.detail}`);
  } catch (e) { remplacer(sortie); erreur(e.message); } finally { bouton.disabled = false; }
}

function ligne(assistant, c) {
  const v = c.par_harnais[assistant];
  const sortie = h('span', { class: 'cx-essai', 'data-id': 'cx-essai', role: 'status' });
  const bouton = h('button', { class: 'btn petit', type: 'button', 'data-id': 'cx-tester', title: t('connecteurs.tester_titre'),
    onclick: () => essayer(assistant, c.nom, sortie, bouton) }, t('connecteurs.tester'));
  return h('tr', { 'data-id': 'cx-ligne', 'data-nom': c.nom },
    h('th', { scope: 'row' }, c.nom, v.lourd ? [' ', pastillePoids()] : null,
      v.cible ? h('div', { class: 'note cx-cible' }, v.cible) : null,
      v.nb_variables ? h('div', { class: 'note' }, t('connecteurs.variables', { n: v.nb_variables })) : null),
    h('td', null, libelleSource(v.source)),
    h('td', null, ACCES[v.transport] ? t(ACCES[v.transport]) : '—'),
    h('td', null, t(ETATS[v.etat] || ETATS.absent),
      v.choisissable ? null : h('div', { class: 'note', 'data-id': 'cx-fixe' }, t('connecteurs.non_reglable'))),
    h('td', null, bouton, ' ', sortie));
}

function colonnes() {
  return h('tr', null, ['connecteurs.col_nom', 'connecteurs.col_source', 'connecteurs.col_acces', 'connecteurs.col_etat', 'connecteurs.col_essai']
    .map((cle) => h('th', { scope: 'col' }, t(cle))));
}

// Ce que reçoit une tâche dont la fiche ne coche rien : la différence entre les assistants tient là.
function parDefaut(a) {
  if (a.isolation !== 'par_tache' || a.nom === 'copilot') return t('connecteurs.defaut_fixe'); // INV-CONN-1 : Copilot non réglé au lot 1
  if (a.defaut === 'aucun') return t('connecteurs.defaut_aucun');
  return t('connecteurs.defaut_tout');
}

// INV-CONN-4 : ce que la demande d'accord ne couvre pas, dit là où l'on lit ce que l'assistant reçoit.
function limitesAccord(a, siens) {
  const sans = siens.filter((c) => { const v = c.par_harnais[a.nom]; return v.sans_accord && v.etat === 'pret'; }).map((c) => c.nom);
  const assistant = nomAssistant(a.nom);
  return [
    sans.length ? h('p', { class: 'note', 'data-id': 'cx-sans-accord' }, t('connecteurs.sans_accord', { assistant, noms: sans.join(', ') })) : null,
    a.isolation === 'par_tache' && !a.accord ? h('p', { class: 'note', 'data-id': 'cx-ecriture-non-proposee' }, t('connecteurs.ecriture_non_proposee', { assistant })) : null,
  ];
}

function bloc(a, connecteurs) {
  const siens = connecteurs.filter((c) => c.par_harnais[a.nom]?.present);
  // Un connecteur lourd accordé d'office pèse sur chaque séance : le dire là où l'on lit ce réglage par défaut.
  const pese = a.defaut === 'heritage' && siens.some((c) => c.par_harnais[a.nom].lourd);
  return h('section', { class: 'cx-assistant', 'data-id': 'cx-assistant', 'data-nom': a.nom },
    h('h3', null, nomAssistant(a.nom), ' ',
      h('span', { class: `cx-poids ${a.disponible ? 'cx-present' : ''}`, 'data-id': 'cx-installe' }, t(a.disponible ? 'connecteurs.installe' : 'connecteurs.absent'))),
    h('p', { class: 'note', 'data-id': 'cx-defaut' }, parDefaut(a), pese ? [' ', pastillePoids()] : null),
    limitesAccord(a, siens),
    h('p', { class: 'note' }, t('connecteurs.config', { chemin: a.config })),
    siens.length ? h('div', { class: 'cx-defile' }, h('table', { class: 'cx-table' }, h('thead', null, colonnes()),
      h('tbody', null, siens.map((c) => ligne(a.nom, c))))) : h('p', { class: 'note' }, t('connecteurs.aucun')));
}

export async function dessinerConnecteurs(zone) {
  const corps = h('div', null, h('p', { class: 'note' }, t('connecteurs.lecture')));
  const racine = h('div', { class: 'connecteurs', 'data-id': 'connecteurs' },
    h('div', { class: 'eq-tete' }, h('h2', null, t('connecteurs.titre'))),
    h('p', null, t('connecteurs.intro')), sectionDeclares(() => dessinerConnecteurs(zone)), corps);
  remplacer(zone, racine);
  try {
    const d = await inventaire();
    // Les assistants installés ou qui déclarent quelque chose ; les autres n'apprennent rien.
    const utiles = d.harnais.filter((a) => a.disponible || d.connecteurs.some((c) => c.par_harnais[a.nom]?.present));
    remplacer(corps, utiles.map((a) => bloc(a, d.connecteurs)));
  } catch (e) { remplacer(corps, h('p', { class: 'avertissement', 'data-id': 'cx-refus' }, e.message)); }
}
