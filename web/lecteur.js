// Rôle : lecteur de fichiers intégré (INV-LECTEUR-1) — un clic sur un lien vers un fichier ouvre, pour les formats lisibles, un volet
// de lecture (Markdown rendu, texte, tableaux, données indentées, HTML/SVG/images/PDF en cadre isolé) ; les autres formats sont confiés
// par le serveur à l'application du poste. Adresse partageable `#f=<chemin>` ; Échap ferme ; plein écran ; feuille au téléphone.
// Frontières : API /lecteur seule ; le serveur décide du mode, des racines autorisées et de l'isolement ; aucun HTML de fichier n'est
// jamais injecté ici (le Markdown passe par md.js, qui échappe tout ; le HTML vit dans un <iframe sandbox> sans script).
import { h, remplacer } from './dom.js';
import { api, post, put } from './api.js';
import { erreur, ouvrirNote } from './store.js';
import { vueMd } from './md-vue.js';
import { creerBarreIA } from './lecteur_ia.js';
import { t } from './langues.js';

const enc = encodeURIComponent;
const brut = (chemin, externe) => `/api/lecteur/brut?chemin=${enc(chemin)}${externe ? '&externe=true' : ''}`;
const lang = () => document.documentElement.lang || undefined;
const taille = (o) => {
  const [v, unite] = o >= 1048576 ? [o / 1048576, 'megabyte'] : o >= 1024 ? [o / 1024, 'kilobyte'] : [o, 'byte'];
  return new Intl.NumberFormat(lang(), { style: 'unit', unit: unite, unitDisplay: 'short', maximumFractionDigits: 1 }).format(v);
};
let ouvert = null, avant = '';

/** Clic sur un lien de fichier : le serveur dit « lecteur » ou « application » ; rien n'est deviné ici. `repli` : ce qui remplace
 *  l'ouverture par l'application du poste quand le format n'est pas lisible (ex. la route des documents liés). */
export async function ouvrirFichier(chemin, signaler = false, repli = null) {
  let i;
  try { i = await api(`/lecteur/info?chemin=${enc(chemin)}`); } catch (e) { if (signaler) erreur(e.message); return false; } // hors racines ou absent : l'appelant a son repli
  if (i.mode === 'dossier') await ouvrirDossier(i);
  else if (i.mode === 'application') await (repli ? repli() : ouvrirApplication(i));
  else await volet(i);
  return true;
}

async function ouvrirApplication(i) {
  if (!i.application) { erreur(t('lecteur.poste_seul'), 'info'); return; }
  try { erreur((await post('/lecteur/ouvrir', { chemin: i.chemin })).message, 'info'); } catch (e) { erreur(e.message); }
}

async function ouvrirDossier(i) {
  if (!i.application) { erreur(t('lecteur.poste_seul'), 'info'); return; }
  try { erreur((await post('/lecteur/dossier', { chemin: i.chemin })).message, 'info'); } catch (e) { erreur(e.message); }
}

// --- formats ---
export function lignesCsv(texte) {
  const sep = texte.split('\n', 1)[0].split('\t').length > texte.split('\n', 1)[0].split(',').length ? '\t' : texte.split('\n', 1)[0].split(';').length > texte.split('\n', 1)[0].split(',').length ? ';' : ',';
  const rows = [];
  let ligne = [], cur = '', guil = false;
  for (let k = 0; k < texte.length; k++) {
    const c = texte[k];
    if (guil) { if (c === '"') { if (texte[k + 1] === '"') { cur += '"'; k++; } else guil = false; } else cur += c; }
    else if (c === '"') guil = true;
    else if (c === sep) { ligne.push(cur); cur = ''; }
    else if (c === '\n' || c === '\r') { if (c === '\r' && texte[k + 1] === '\n') k++; ligne.push(cur); rows.push(ligne); ligne = []; cur = ''; }
    else cur += c;
  }
  if (cur || ligne.length) { ligne.push(cur); rows.push(ligne); }
  return rows;
}
const tableauCsv = (rows, avecTete = true) => h('div', { class: 'tbl-wrap' }, h('table', { class: 'tbl-note' },
  avecTete && rows.length ? h('thead', null, h('tr', null, rows[0].map((c) => h('th', null, c)))) : null,
  h('tbody', null, rows.slice(avecTete ? 1 : 0).map((r) => h('tr', null, r.map((c) => h('td', null, c)))))));

function indenterXml(x) {
  let niveau = 0;
  return x.replace(/>\s*</g, '><').replace(/<[^>]+>|[^<]+/g, (m) => {
    if (m.startsWith('</')) niveau = Math.max(0, niveau - 1);
    const sortie = '  '.repeat(niveau) + m + '\n';
    if (/^<[^!?/][^>]*[^/]>$/.test(m) && !m.startsWith('</')) niveau++;
    return sortie;
  }).trim();
}
export function mettreEnForme(ext, texte) {
  try {
    if (ext === 'json') return JSON.stringify(JSON.parse(texte), null, 2);
    if (ext === 'xml') return indenterXml(texte);
  } catch { /* illisible : tel quel */ }
  return texte;
}

// --- volet ---
async function volet(i) {
  fermer();
  const dlg = h('dialog', { class: 'lecteur', 'data-id': 'lecteur', 'aria-label': t('lecteur.titre', { nom: i.nom }) });
  const corps = h('div', { class: 'lec-corps', 'data-id': 'lecteur-corps', 'data-genre': i.genre });
  const bouton = (cle, f, attrs = {}) => h('button', { class: 'btn petit', type: 'button', onclick: f, ...attrs }, t(cle));
  const etat = { pleine: false };
  const bPlein = bouton('lecteur.plein_ecran', () => { etat.pleine = !etat.pleine; dlg.classList.toggle('plein', etat.pleine); bPlein.setAttribute('aria-pressed', String(etat.pleine)); }, { 'data-id': 'lecteur-plein', 'aria-pressed': 'false' });
  const tete = h('header', { class: 'lec-tete' },
    h('div', { class: 'lec-id' }, h('b', { class: 'lec-nom' }, i.nom),
      h('span', { class: 'lec-meta', title: i.chemin }, `${i.chemin} · ${taille(i.taille)} · ${new Date(i.date).toLocaleString(lang(), { dateStyle: 'medium', timeStyle: 'short' })}`)),
    h('div', { class: 'lec-actions' },
      i.application ? bouton('lecteur.ouvrir_application', () => ouvrirApplication(i), { 'data-id': 'lecteur-appli' }) : null,
      i.application ? bouton('lecteur.afficher_dossier', async () => { try { erreur((await post('/lecteur/dossier', { chemin: i.chemin })).message, 'info'); } catch (e) { erreur(e.message); } }) : null,
      bouton('lecteur.copier_chemin', async () => { try { await navigator.clipboard.writeText(i.chemin); erreur(t('lecteur.chemin_copie'), 'info'); } catch { erreur(i.chemin, 'info'); } }),
      i.vault && i.genre === 'md' ? bouton('lecteur.modifier_notes', () => { if (sansSaisieNonEcrite()) { fermer(); ouvrirNote(i.vault); } }, { 'data-id': 'lecteur-notes' }) : null, // INV-NOTE-1 : l'édition reste dans Notes
      i.application && i.editable ? bouton('lecteur.editer', () => editer(i, corps), { 'data-id': 'lecteur-editer' }) : null, // INV-NOTE-2 : jugé par le serveur, poste seul
      bPlein,
      h('button', { class: 'btn petit lec-fermer', type: 'button', 'aria-label': t('lecteur.fermer'), title: t('lecteur.fermer'), onclick: fermerVolontaire }, '×')));
  // INV-LECTEUR-IA-1 : la proposition s'applique par fusion, sans bloquer la saisie.
  const ia = i.application && i.editable
    ? creerBarreIA(i, { appliquer: (base, proposition) => appliquerIA(i, corps, base, proposition), erreur })
    : null;
  dlg.append(tete, corps, ...(ia ? [ia] : []));
  dlg.addEventListener('click', (e) => { if (e.target === dlg || e.target.closest('a.wl')) { if (!sansSaisieNonEcrite()) { e.preventDefault(); return; } fermer(); } }); // fond ou lien interne : on referme
  dlg.addEventListener('cancel', (e) => { e.preventDefault(); fermerVolontaire(); }); // Échap
  document.body.append(dlg);
  avant = location.hash;
  history.replaceState(null, '', `#f=${enc(i.chemin)}`);
  ouvert = dlg;
  dlg.showModal();
  if (['html', 'image', 'pdf'].includes(i.genre)) corps.append(...cadre(i));
  else {
    if (i.editable) demarrerSuivi(i, dlg); // INV-COEDIT-1 : avant la lecture, pour que le texte lu serve de base
    await texte(i, corps);
  }
}

// --- co-édition (INV-COEDIT-1) : pendant l'ouverture d'un fichier modifiable, le disque est scruté toutes les 3 s. Sans modification
//     locale, le texte du disque remplace l'affiché (curseur et défilement gardés). Avec modifications locales, la fusion à trois
//     voies se fait sur le serveur (base = dernière version lue) ; un conflit affiche un bandeau de choix, rien n'est écrasé.
const PERIODE_SUIVI = 3000;
let suivi = null;

async function lireDisque(chemin) {
  let tout = '', debut = 0, suite = true;
  while (suite) {
    const r = await api(`/lecteur/page?chemin=${enc(chemin)}&debut=${debut}`);
    tout += r.texte; debut = r.fin; suite = r.suite;
  }
  return tout;
}

function demarrerSuivi(i, dlg) {
  suivi = { chemin: i.chemin, dlg, base: null, mtime: null, attente: null, zone: null, recharger: null, occupe: false };
  suivi.minuterie = setInterval(() => verifier(suivi), PERIODE_SUIVI);
}

async function verifier(s) {
  if (s !== suivi || s.occupe || !s.dlg.isConnected) return;
  s.occupe = true;
  try {
    const v = await api(`/lecteur/version?chemin=${enc(s.chemin)}`);
    const mtime = String(v.mtime_ns);
    if (s.base === null || s.mtime === null) { // premier relevé : le texte affiché et son empreinte servent de base
      if (s.base === null) s.base = await lireDisque(s.chemin);
      s.mtime = mtime;
      return;
    }
    if (mtime === s.mtime || mtime === s.attente) return;
    const local = s.zone ? s.zone.value : s.base;
    if (local === s.base) { // rien de local : on suit le disque
      const texte = await lireDisque(s.chemin);
      s.base = texte; s.mtime = mtime;
      appliquer(s, texte);
      return;
    }
    const r = await post('/lecteur/fusion', { chemin: s.chemin, base: s.base, local });
    if (r.statut === 'fusion') { s.base = r.courante.contenu; s.mtime = String(r.courante.mtime_ns); appliquer(s, r.texte); }
    else { s.attente = String(r.courante.mtime_ns); bandeauConflit(s, r.courante); }
  } catch { /* hors racine, trop grand, réseau : la scrutation reprend au tour suivant */ }
  finally { s.occupe = false; }
}

function appliquer(s, texte) {
  if (s.zone) {
    const z = s.zone, [a, b, d] = [z.selectionStart, z.selectionEnd, z.scrollTop];
    z.value = texte;
    z.setSelectionRange(Math.min(a, texte.length), Math.min(b, texte.length));
    z.scrollTop = d;
  } else if (s.recharger) s.recharger(texte);
  erreur(t('lecteur.maj_disque'), 'info');
}

function bandeauConflit(s, c) {
  s.dlg.querySelector('[data-id="lecteur-conflit"]')?.remove();
  const retirer = () => { bandeau.remove(); };
  const garder = h('button', { class: 'btn petit', type: 'button', 'data-id': 'lecteur-garder', onclick: () => {
    s.attente = null; s.base = c.contenu; s.mtime = String(c.mtime_ns); retirer(); } }, t('lecteur.garder_mienne'));
  const disque = h('button', { class: 'btn petit', type: 'button', 'data-id': 'lecteur-disque', onclick: () => {
    s.attente = null; s.base = c.contenu; s.mtime = String(c.mtime_ns); if (s.zone) s.zone.value = c.contenu; retirer(); } }, t('lecteur.prendre_disque'));
  const bandeau = h('div', { class: 'lec-conflit', role: 'alert', 'data-id': 'lecteur-conflit' }, h('span', null, t('lecteur.conflit')), garder, disque);
  s.dlg.querySelector('.lec-tete').after(bandeau);
}

// INV-NOTE-2 : le texte saisi n'est jamais écrasé. Un fichier modifié ailleurs refuse l'écriture (409) et garde le texte saisi.
async function editer(i, corps) {
  let doc;
  try { doc = await api(`/lecteur/edition?chemin=${enc(i.chemin)}`); } catch (e) { erreur(e.message); return; }
  const zone = h('textarea', { class: 'lec-edition', 'data-id': 'lecteur-edition', spellcheck: 'false' });
  zone.value = doc.contenu;
  // INV-NOTE-2 : l'état d'enregistrement reste visible ; un échec (409, réseau) se dit et se réessaie, il n'est plus avalé.
  const etat = h('span', { class: 'lec-etat', role: 'status', 'data-id': 'lecteur-etat' });
  const reessayer = h('button', { class: 'btn petit', type: 'button', 'data-id': 'lecteur-reessayer', onclick: () => { if (suivi?.zone === zone) sauvegarder(suivi); } }, t('lecteur.reessayer'));
  reessayer.hidden = true;
  if (suivi && suivi.chemin === i.chemin) { // le texte de l'éditeur devient la base de la co-édition
    Object.assign(suivi, { zone, base: doc.contenu, mtime: String(doc.mtime_ns), attente: null, recharger: null, etat, reessayer, echec: false });
    zone.addEventListener('input', () => planSauvegarde(suivi));
  }
  const enregistrer = h('button', { class: 'btn', type: 'button', 'data-id': 'lecteur-enregistrer', onclick: () => { if (suivi?.zone === zone) sauvegarder(suivi); } }, t('lecteur.enregistrer'));
  corps.replaceChildren(h('div', { class: 'lec-edition-corps' }, zone, h('div', { class: 'lec-actions' }, etat, reessayer, enregistrer)));
}

// --- proposition IA (INV-LECTEUR-IA-1, INV-COEDIT-1) : la proposition repose sur `base` (le texte lu au moment de la demande) ;
//     elle est rebasée sur le texte courant de l'éditeur (fusion à trois voies, serveur, sans écriture). Sans passage en conflit,
//     elle s'applique aussitôt ; un passage en conflit attend le choix de l'utilisateur, passage par passage (rien n'est imposé).
async function appliquerIA(i, corps, base, proposition) {
  if (!suivi || suivi.chemin !== i.chemin) throw new Error(t('lecteur.poste_seul'));
  if (!suivi.zone) await editer(i, corps); // la proposition s'applique dans l'éditeur, ouvert au besoin
  const r = await post('/lecteur/rebase', { base, local: suivi.zone.value, proposition });
  if (r.statut === 'fusion') { poser(suivi, r.texte); return true; }
  return bandeauPassages(suivi, r.segments);
}

// Remplace le texte de l'éditeur en gardant curseur et défilement, puis demande la sauvegarde automatique.
function poser(s, texte) {
  const z = s.zone, [a, b, d] = [z.selectionStart, z.selectionEnd, z.scrollTop];
  if (z.value === texte) return;
  z.value = texte;
  z.setSelectionRange(Math.min(a, texte.length), Math.min(b, texte.length));
  z.scrollTop = d;
  planSauvegarde(s);
}

// Un passage en conflit : « ma version » ou « celle de l'IA ». Résolution : Promise<true> après « Appliquer les choix », <false> si refusé.
function bandeauPassages(s, segments) {
  return new Promise((resoudre) => {
    const choix = [];
    const conflits = segments.filter((x) => typeof x !== 'string');
    const blocs = conflits.map((c, k) => {
      choix[k] = 'local';
      const mien = h('button', { class: 'btn petit', type: 'button', 'aria-pressed': 'true', onclick: () => marquer(k, 'local') }, t('lecteur.garder_mienne'));
      const ia = h('button', { class: 'btn petit', type: 'button', 'aria-pressed': 'false', onclick: () => marquer(k, 'distant') }, t('lecteur.prendre_ia'));
      const marquer = (n, cle) => { choix[n] = cle; mien.setAttribute('aria-pressed', String(cle === 'local')); ia.setAttribute('aria-pressed', String(cle === 'distant')); };
      return h('div', { class: 'lec-passage' }, h('pre', { class: 'lec-pre' }, c.local), h('pre', { class: 'lec-pre' }, c.distant), h('div', { class: 'lec-actions' }, mien, ia));
    });
    const retirer = () => bandeau.remove();
    const appliquer = () => {
      let n = -1;
      const texte = segments.map((x) => (typeof x === 'string' ? x : (n++, choix[n] === 'distant' ? x.distant : x.local))).join('');
      poser(s, texte); retirer(); resoudre(true);
    };
    const refuser = () => { retirer(); resoudre(false); };
    const bandeau = h('div', { class: 'lec-conflit', role: 'alert', 'data-id': 'lecteur-ia-passages' },
      h('span', null, t('lecteur.ia_conflit')), ...blocs,
      h('div', { class: 'lec-actions' }, h('button', { class: 'btn petit', type: 'button', 'data-id': 'lecteur-ia-refuser', onclick: refuser }, t('notes_chat.refuser')),
        h('button', { class: 'btn primaire', type: 'button', 'data-id': 'lecteur-ia-choix', onclick: appliquer }, t('lecteur.appliquer_choix'))));
    s.dlg.querySelector('.lec-tete').after(bandeau);
  });
}

// --- sauvegarde automatique (INV-NOTE-2) : la saisie est écrite peu après la dernière frappe (PUT, mtime_ns). Un 409 n'écrit rien :
//     la scrutation fusionne au tour suivant.
const DELAI_SAUVEGARDE = 800;
function planSauvegarde(s) {
  clearTimeout(s.sauve);
  s.sauve = setTimeout(() => sauvegarder(s), DELAI_SAUVEGARDE);
}

async function sauvegarder(s) {
  if (s !== suivi || !s.zone || s.base === null) return;
  if (s.occupe) { s.sauve = setTimeout(() => sauvegarder(s), 500); return; } // une fusion en cours : on attend son résultat
  const contenu = s.zone.value;
  if (contenu === s.base) { if (s.echec) direEtat(s, 'ok'); return; }
  s.occupe = true;
  direEtat(s, 'envoi');
  try {
    const doc = await put('/lecteur/edition', { chemin: s.chemin, contenu, mtime_ns: s.mtime });
    s.base = contenu; s.mtime = String(doc.mtime_ns);
    direEtat(s, 'ok');
  } catch (e) {
    // 409 : le disque a changé (la scrutation fusionnera) ; réseau : rien n'est écrit. Dans les deux cas la saisie reste à l'écran.
    direEtat(s, 'echec', e.statut === 409 ? t('lecteur.edition_conflit') : (e.message || String(e.statut ?? '')));
  }
  finally { s.occupe = false; }
}

// Ce que l'utilisateur voit de sa saisie : en cours, écrite à l'heure dite, ou refusée avec son motif (et « Réessayer »).
function direEtat(s, etat, motif = '') {
  if (!s?.etat) return;
  s.echec = etat === 'echec';
  s.etat.dataset.etat = etat;
  if (etat === 'envoi') s.etat.textContent = t('lecteur.etat_enregistrement');
  else if (etat === 'ok') s.etat.textContent = t('lecteur.etat_enregistre', { heure: new Date().toLocaleTimeString(lang(), { hour: '2-digit', minute: '2-digit', second: '2-digit' }) });
  else s.etat.textContent = t('lecteur.etat_non_enregistre', { motif });
  s.reessayer.hidden = !s.echec;
}

// Une saisie pas encore écrite (ou refusée) : la fermer ou quitter la page la ferait perdre sans un mot.
function saisieNonEcrite() {
  return !!suivi?.zone && (suivi.zone.value !== suivi.base || suivi.echec === true);
}
function sansSaisieNonEcrite() {
  return !saisieNonEcrite() || confirm(t('lecteur.fermer_non_enregistre'));
}
function fermerVolontaire() { if (sansSaisieNonEcrite()) fermer(); }
window.addEventListener('beforeunload', (e) => { if (saisieNonEcrite()) { e.preventDefault(); e.returnValue = ''; } });

function cadre(i) {
  if (i.genre === 'image') return [h('img', { class: 'lec-image', src: brut(i.chemin), alt: i.nom })];
  const f = h('iframe', { class: 'lec-cadre', title: i.nom, src: brut(i.chemin), 'data-id': 'lecteur-cadre' });
  if (i.genre === 'html') f.setAttribute('sandbox', ''); // INV-LECTEUR-1 : ni script, ni formulaire, ni origine de GoldenBrain
  if (i.genre === 'pdf') return [f];
  const ext = h('input', { type: 'checkbox', 'data-id': 'lecteur-externe', onchange: () => { f.src = brut(i.chemin, ext.checked); } });
  return [h('label', { class: 'case lec-externe' }, ext, ' ', t('lecteur.externe')), f];
}

async function texte(i, corps) {
  let tout = '', suite = true, debut = 0, occupe = false;
  const zone = h('div', { class: 'lec-texte' });
  const bSuite = h('button', { class: 'btn', type: 'button', 'data-id': 'lecteur-suite', hidden: true, onclick: () => page() }, t('lecteur.charger_suite'));
  corps.append(zone, bSuite);
  // Un .md : vue partagée Mise en forme / Source (INV-MDVUE-1), créée une fois puis redessinée à chaque page lue.
  const vue = i.genre === 'md' ? vueMd({ cle: 'lecteur', texte: () => tout, classe: 'note-corps lec-md',
    ctx: () => ({ depuis: i.vault ? i.vault.split('/').slice(0, -1).join('/') : undefined }) }) : null;
  const dessiner = () => {
    if (vue) { vue.maj(); if (!vue.el.isConnected) remplacer(zone, vue.el); }
    else if (i.genre === 'csv') remplacer(zone, tableauCsv(lignesCsv(tout)));
    else remplacer(zone, h('pre', { class: 'lec-pre' }, suite ? tout : mettreEnForme(i.ext, tout)));
    bSuite.hidden = !suite;
  };
  async function page() {
    if (occupe) return;
    occupe = true;
    try {
      const r = await api(`/lecteur/page?chemin=${enc(i.chemin)}&debut=${debut}`);
      tout += r.texte; debut = r.fin; suite = r.suite;
      dessiner();
    } catch (e) { erreur(e.message); } finally { occupe = false; }
  }
  await page();
  if (suivi && suivi.chemin === i.chemin && !suite && suivi.base === null) suivi.base = tout; // texte réellement affiché = base de la fusion
  if (suivi && suivi.chemin === i.chemin) suivi.recharger = (nouveau) => { tout = nouveau; suite = false; dessiner(); };
}

export function fermer() {
  if (!ouvert) return;
  const d = ouvert;
  ouvert = null;
  if (suivi) { clearInterval(suivi.minuterie); clearTimeout(suivi.sauve); suivi = null; }
  if (d.open) d.close();
  d.remove();
  if (location.hash.startsWith('#f=')) history.replaceState(null, '', avant || location.pathname + location.search);
}

/** Adresse d'arrivée `#f=…` (lien partagé) et saisie d'une telle adresse. */
export function initLecteur() {
  const depuisUrl = () => { const m = /^#f=(.+)$/.exec(location.hash); if (m) { let c = m[1]; try { c = decodeURIComponent(c); } catch { /* tel quel */ } ouvrirFichier(c); } else fermer(); };
  window.addEventListener('hashchange', depuisUrl);
  if (location.hash.startsWith('#f=')) depuisUrl();
}
