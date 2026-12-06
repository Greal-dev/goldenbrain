// Rôle : section « Déclarés dans GoldenBrain » de l'écran Connecteurs — voir, ajouter, modifier, retirer un connecteur du
//        registre (programme sur cet ordinateur ou service en ligne). Ses secrets se saisissent ici, une fois, et ne se réaffichent jamais.
// Frontières : /api/connecteurs/declares, /api/connecteurs/apercu et la sonde des outils (poste seulement) ; ne choisit rien par tâche (connecteurs-tache.js).
//        Aucune valeur de secret dans le DOM (INV-CONN-2) : un champ de saisie ne garde que ce que la personne y tape, il part
//        avec l'enregistrement puis disparaît avec le formulaire.
// INV-CONN-2 : rien ne s'enregistre sans l'aperçu intégral de la commande ou de l'adresse, relu et confirmé. INV-WEB-1 : tout passe par h().
// INV-CONN-3 : les noms d'outils que le serveur déclare sont des données non fiables : ils ne s'affichent que comme texte (jamais
//        en HTML), et le résultat reste dans la mémoire de l'écran (rien n'est écrit, rien ne repart vers un agent).
import { h, remplacer } from './dom.js';
import { api, post } from './api.js';
import { erreur } from './store.js';
import { t } from './langues.js';

const ACCES = { stdio: 'connecteurs.acces_programme', http: 'connecteurs.acces_adresse' };
const champ = (cle, saisie, aide) => h('label', { class: 'cx-champ' }, h('span', null, t(cle)), saisie, aide ? h('span', { class: 'note' }, t(aide)) : null);
const texte = (id, valeur, attrs) => h('input', { type: 'text', 'data-id': id, value: valeur || '', autocomplete: 'off', spellcheck: 'false', ...attrs });

function ligneSecret(s, retirer) {
  const cle = texte('cx-f-cle', s?.cle, { placeholder: 'API_TOKEN', maxlength: 40, 'aria-label': t('connecteurs.decl_cle') });
  // Saisie masquée ; la valeur déjà au coffre n'est jamais relue, laisser vide la garde.
  const valeur = h('input', { type: 'password', 'data-id': 'cx-f-valeur', autocomplete: 'new-password', 'aria-label': t('connecteurs.decl_valeur'),
    placeholder: s?.secret_present ? t('connecteurs.decl_garder') : t('connecteurs.decl_valeur') });
  const ligne = h('div', { class: 'cx-secret', 'data-id': 'cx-f-secret' }, cle, valeur,
    h('button', { class: 'btn petit', type: 'button', 'data-id': 'cx-f-oter', onclick: () => retirer(ligne) }, t('connecteurs.decl_oter')));
  return Object.assign(ligne, { lire: () => ({ cle: cle.value.trim(), valeur: valeur.value }) });
}

function formulaire(existant, fini) {
  const modif = Boolean(existant);
  const nom = texte('cx-f-nom', existant?.nom, { maxlength: 32, disabled: modif ? true : null });
  const transport = h('select', { 'data-id': 'cx-f-transport', disabled: modif ? true : null },
    h('option', { value: 'stdio' }, t(ACCES.stdio)), h('option', { value: 'http' }, t(ACCES.http)));
  transport.value = existant?.transport || 'stdio';
  const commande = texte('cx-f-commande', existant?.commande);
  const args = h('textarea', { 'data-id': 'cx-f-arguments', rows: 3, spellcheck: 'false' }, (existant?.arguments || []).join('\n'));
  const url = texte('cx-f-url', existant?.url, { placeholder: 'https://' });
  const programme = h('div', null, champ('connecteurs.decl_commande', commande), champ('connecteurs.decl_arguments', args, 'connecteurs.decl_arguments_aide'));
  const service = h('div', null, champ('connecteurs.decl_adresse', url));
  const secrets = h('div', { 'data-id': 'cx-f-secrets' });
  const lignes = [];
  const ajouterSecret = (s) => { const l = ligneSecret(s, (x) => { lignes.splice(lignes.indexOf(x), 1); x.remove(); afficher(); invalider(); }); lignes.push(l); secrets.append(l); };
  (existant?.secrets || []).forEach(ajouterSecret);

  const apercu = h('div', { 'data-id': 'cx-apercu-zone' });
  const alerte = h('p', { class: 'avertissement', role: 'alert', 'data-id': 'cx-f-erreur', hidden: true });
  let confirmation = '';
  const corps = () => ({ nom: nom.value.trim(), transport: transport.value,
    commande: transport.value === 'stdio' ? commande.value.trim() : '',
    arguments: transport.value === 'stdio' ? args.value.split('\n').map((l) => l.replace(/\r$/, '')).filter((l) => l !== '') : [],
    url: transport.value === 'http' ? url.value.trim() : '', secrets: lignes.map((l) => l.lire()).filter((s) => s.cle) });
  const dire = (message) => { alerte.hidden = !message; alerte.textContent = message || ''; };
  function invalider() { confirmation = ''; remplacer(apercu); dire(''); } // toute retouche annule l'aperçu relu : il faut le relire

  const afficher = () => {
    const enHttp = transport.value === 'http';
    programme.hidden = enHttp; service.hidden = !enHttp;
    ajout.hidden = enHttp && lignes.length >= 1; // un service en ligne ne reçoit qu'un jeton
  };
  async function voir() {
    dire('');
    try {
      const { apercu: texteApercu } = await post('/connecteurs/apercu', { ...corps(), secrets: corps().secrets.map(({ cle }) => ({ cle })), confirmation: '' }); // l'aperçu n'a pas besoin des valeurs : elles ne partent pas
      const case_ = h('input', { type: 'checkbox', 'data-id': 'cx-f-confirmer' });
      const enregistrer = h('button', { class: 'btn primaire', type: 'button', 'data-id': 'cx-f-enregistrer', disabled: true, onclick: () => sauver(texteApercu) }, t('connecteurs.decl_enregistrer'));
      case_.addEventListener('change', () => { enregistrer.disabled = !case_.checked; });
      remplacer(apercu, h('p', { class: 'note' }, t('connecteurs.decl_apercu_titre')), h('pre', { class: 'cx-apercu', 'data-id': 'cx-apercu' }, texteApercu),
        h('label', null, case_, ' ', t(transport.value === 'http' ? 'connecteurs.decl_confirmer_adresse' : 'connecteurs.decl_confirmer_commande')), ' ', enregistrer);
    } catch (e) { invalider(); dire(e.message); }
  }
  async function sauver(texteApercu) {
    confirmation = texteApercu;
    try {
      await api(modif ? `/connecteurs/declares/${encodeURIComponent(existant.nom)}` : '/connecteurs/declares',
        { methode: modif ? 'PUT' : 'POST', corps: { ...corps(), confirmation } });
      fini(true);
    } catch (e) { dire(e.message); }
  }
  const ajout = h('button', { class: 'btn petit', type: 'button', 'data-id': 'cx-f-ajouter-cle', onclick: () => { ajouterSecret(); afficher(); invalider(); } }, t('connecteurs.decl_ajouter_cle'));
  transport.addEventListener('change', afficher);
  const forme = h('form', { class: 'cx-form', 'data-id': 'cx-form', onsubmit: (e) => e.preventDefault(),
    oninput: (e) => { if (e.target.dataset.id !== 'cx-f-confirmer') invalider(); } },
  champ('connecteurs.decl_nom', nom, 'connecteurs.decl_nom_aide'), champ('connecteurs.decl_acces', transport), programme, service,
  h('div', { class: 'cx-champ' }, h('span', null, t('connecteurs.decl_secrets')), h('span', { class: 'note' }, t('connecteurs.decl_secrets_aide')),
    modif ? h('span', { class: 'note', 'data-id': 'cx-f-ressaisir' }, t('connecteurs.decl_ressaisir_aide')) : null, secrets, ajout),
  h('div', { class: 'cx-actions' }, h('button', { class: 'btn', type: 'button', 'data-id': 'cx-f-voir', onclick: voir }, t('connecteurs.decl_voir')), ' ',
    h('button', { class: 'btn', type: 'button', 'data-id': 'cx-f-annuler', onclick: () => fini(false) }, t('connecteurs.decl_annuler'))),
  apercu, alerte);
  afficher();
  return forme;
}

// Résultat de la dernière sonde, par connecteur ET par commande : une commande modifiée n'hérite pas d'une liste d'avant.
const sondes = new Map();
const cleSonde = (c) => `${c.nom}\n${c.apercu}`;

// Classement d'un outil : la personne seule le pose (INV-CONN-3) ; le serveur répond le classement qui s'applique.
const CLASSES = ['lecture', 'ecriture'];
function classeOutil(c, nom, classes) {
  const alerte = h('span', { class: 'avertissement', role: 'alert' });
  const sel = h('select', { 'data-id': 'cx-outil-classe', 'aria-label': t('connecteurs.classe_titre'), onchange: async () => {
    const avant = classes[nom];
    sel.disabled = true; alerte.textContent = '';
    try {
      await api(`/connecteurs/declares/${encodeURIComponent(c.nom)}/classement`, { methode: 'PUT', corps: { outil: nom, classe: sel.value } });
      classes[nom] = sel.value;
    } catch (e) { sel.value = avant; alerte.textContent = e.message; }
    sel.disabled = false;
  } }, ...CLASSES.map((k) => h('option', { value: k, selected: classes[nom] === k ? true : null }, t(`connecteurs.classe_${k}`))));
  return h('span', { class: 'cx-outil-classe' }, sel, alerte);
}

function rendreSonde(zone, r, c) {
  if (!r) return remplacer(zone);
  if (!r.ok) return remplacer(zone, h('p', { class: 'avertissement', role: 'alert', 'data-id': 'cx-outils-erreur' }, r.message));
  remplacer(zone,
    h('p', { class: 'note', 'data-id': 'cx-outils-titre' }, r.noms.length ? t('connecteurs.outils_titre', { n: r.noms.length }) : t('connecteurs.outils_aucun')),
    r.noms.length ? h('ul', { class: 'cx-outils-liste', 'data-id': 'cx-outils-liste' },
      r.noms.map((n) => h('li', { 'data-id': 'cx-outil' }, h('span', { 'data-id': 'cx-outil-nom' }, n), ' ', classeOutil(c, n, r.classes || {})))) : null,
    r.noms.length ? h('p', { class: 'note', 'data-id': 'cx-outils-classe-aide' }, t('connecteurs.classe_aide')) : null,
    r.ecartes ? h('p', { class: 'note', 'data-id': 'cx-outils-ecartes' }, t('connecteurs.outils_ecartes', { n: r.ecartes })) : null,
    r.tronque ? h('p', { class: 'note', 'data-id': 'cx-outils-partiel' }, t('connecteurs.outils_partiel', { n: r.noms.length })) : null);
}

function boutonSonde(c) {
  const zone = h('div', { 'data-id': 'cx-outils' });
  rendreSonde(zone, sondes.get(cleSonde(c)), c);
  const bouton = h('button', { class: 'btn petit', type: 'button', 'data-id': 'cx-outils-lister', onclick: async () => {
    bouton.disabled = true; remplacer(zone, h('p', { class: 'note' }, t('connecteurs.outils_en_cours')));
    let r;
    try { r = await post(`/connecteurs/declares/${encodeURIComponent(c.nom)}/outils`, {}); } catch (e) { r = { ok: false, message: e.message }; }
    sondes.set(cleSonde(c), r);
    bouton.disabled = false; rendreSonde(zone, r, c);
  } }, t('connecteurs.outils_lister'));
  return [bouton, zone];
}

function fiche(c, modifier, retirer) {
  const secrets = c.secrets.map((s) => h('li', { 'data-id': 'cx-secret' }, `${s.cle} : `, t(s.secret_present ? 'connecteurs.decl_au_coffre' : 'connecteurs.decl_a_saisir')));
  return h('li', { class: 'cx-declare', 'data-id': 'cx-declare', 'data-nom': c.nom },
    h('strong', null, c.nom), ' ', h('span', { class: 'cx-poids' }, t(ACCES[c.transport])), ' ',
    h('span', { class: `cx-poids ${c.pret ? 'cx-present' : 'cx-alerte'}`, 'data-id': 'cx-pret' }, t(c.pret ? 'connecteurs.etat_pret' : 'connecteurs.etat_secret_manquant')),
    h('pre', { class: 'cx-apercu' }, c.apercu),
    secrets.length ? h('ul', { class: 'cx-secrets' }, secrets) : null,
    h('button', { class: 'btn petit', type: 'button', 'data-id': 'cx-modifier', onclick: () => modifier(c) }, t('connecteurs.decl_modifier')), ' ',
    h('button', { class: 'btn petit', type: 'button', 'data-id': 'cx-retirer', onclick: () => retirer(c) }, t('connecteurs.decl_retirer')),
    c.transport === 'stdio' ? boutonSonde(c) : null);
}

// `apres()` : l'inventaire de l'écran se redessine quand le registre a changé.
export function sectionDeclares(apres) {
  const liste = h('ul', { class: 'cx-declares-liste', 'data-id': 'cx-liste' });
  const zone = h('div', { 'data-id': 'cx-zone' });
  const ouvrir = (existant) => remplacer(zone, formulaire(existant, (change) => { remplacer(zone); if (change) apres(); }));
  const bouton = h('button', { class: 'btn', type: 'button', 'data-id': 'cx-ajouter', onclick: () => ouvrir(null) }, t('connecteurs.decl_ajouter'));
  const retirer = async (c) => {
    if (!confirm(t('connecteurs.decl_retirer_confirmer', { nom: c.nom }))) return;
    try { await api(`/connecteurs/declares/${encodeURIComponent(c.nom)}`, { methode: 'DELETE' }); apres(); } catch (e) { erreur(e.message); }
  };
  lister().then(({ connecteurs }) => remplacer(liste, connecteurs.length ? connecteurs.map((c) => fiche(c, ouvrir, retirer)) : h('li', { class: 'note', 'data-id': 'cx-aucun' }, t('connecteurs.decl_aucun'))),
    (e) => remplacer(liste, h('li', { class: 'avertissement' }, e.message)));
  return h('section', { class: 'cx-assistant cx-declares', 'data-id': 'cx-declares' }, h('h3', null, t('connecteurs.decl_titre')),
    h('p', { class: 'note' }, t('connecteurs.decl_intro')),
    h('p', { class: 'note cx-sans-filtre', 'data-id': 'cx-sans-filtre' }, `⚠ ${t('connecteurs.decl_sans_filtre')}`),
    h('p', { class: 'note', 'data-id': 'cx-outils-aide' }, t('connecteurs.outils_aide')),
    liste, h('p', null, bouton), zone);
}

const lister = () => api('/connecteurs/declares');
