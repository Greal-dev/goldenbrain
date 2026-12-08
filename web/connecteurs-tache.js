// Rôle : choix des connecteurs d'une tâche, sur la ligne des réglages de sa fiche — repli portant le nombre accordé, cases à
//        cocher, avertissement quand l'assistant de la tâche n'en fournit pas un, repère du poids en mémoire, alerte quand le choix
//        réunit contenu venu de l'extérieur, accès libre aux données et envoi possible (confirmation avant d'activer).
// Frontières : GET /api/connecteurs (lu à part, après la fiche), POST …/connecteurs/alerte (ne rend que des noms) et
//        PUT /api/taches/<id>/connecteurs ; poste seulement :
//        depuis un appareil distant, rien ne s'affiche. Une tâche confiée à la personne (« Moi ») n'a pas de réglage.
// INV-CONN-1, INV-CONN-5, INV-WEB-1.
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur, ouvrirVue } from './store.js';
import { t, tn } from './langues.js';
import { humain } from './executant.js';
import { inventaire, nomAssistant, pastillePoids } from './connecteurs.js';

const POSTE = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
let lu = null; // dernier inventaire demandé : la fiche se redessine souvent, les réglages d'assistant changent rarement
let ouvertPour = ''; // tâche dont le repli est ouvert, pour le garder ouvert d'un dessin à l'autre

function charger(frais) {
  if (frais || !lu) lu = inventaire().catch((e) => { lu = null; throw e; });
  return lu;
}

// Ce que la fiche et l'assistant de la tâche donnent ensemble : c'est tout ce que l'affichage a besoin de savoir.
function situation(tk, d) {
  const assistant = tk.harnais || d.assistant_defaut;
  const infos = d.harnais.find((a) => a.nom === assistant);
  const vue = (nom) => d.connecteurs.find((c) => c.nom === nom)?.par_harnais[assistant];
  const choisis = tk.connecteurs || [];
  const impose = tk.frontmatter?.mcp === 'heritage';
  const tout = impose || (!choisis.length && infos?.defaut === 'heritage');
  const possibles = d.connecteurs.filter((c) => c.par_harnais[assistant]?.choisissable).map((c) => c.nom);
  return { assistant, nom: nomAssistant(assistant), choisis, impose, tout, vue,
    manquants: choisis.filter((n) => !vue(n)?.choisissable),
    liste: [...possibles, ...choisis.filter((n) => !possibles.includes(n))],
    lourd: choisis.some((n) => vue(n)?.lourd) || (tout && d.connecteurs.some((c) => c.par_harnais[assistant]?.lourd)) };
}

function resumer(resume, s) {
  remplacer(resume, h('span', { 'data-id': 'cx-nombre' }, s.tout ? t('connecteurs.tous') : tn('connecteurs.nombre', s.choisis.length)),
    s.manquants.length ? h('span', { class: 'cx-poids cx-alerte', 'data-id': 'cx-manque', title: t('connecteurs.manquants', { assistant: s.nom, noms: s.manquants.join(', ') }) }, t('connecteurs.manque')) : null,
    s.lourd ? pastillePoids() : null);
}

function explication(s) {
  if (s.impose) return t('connecteurs.tache_imposee');
  if (s.choisis.length) return t('connecteurs.tache_choisie');
  return s.tout ? t('connecteurs.tache_tout', { assistant: s.nom }) : t('connecteurs.tache_aucun');
}

// Ce que le choix ne sait pas couper : à dire sur la tâche même, avant qu'on s'y fie.
function limites(s, d, tk) {
  if (s.tout || s.assistant === 'claude' || !d.harnais.some((a) => a.nom === s.assistant && a.isolation === 'par_tache')) return [];
  const innommables = s.assistant !== 'codex' ? [] : d.connecteurs.filter((c) => {
    const v = c.par_harnais.codex;
    return v?.source === 'utilisateur' && v.etat === 'pret' && !v.choisissable;
  }).map((c) => c.nom);
  return [
    s.assistant === 'codex' && s.choisis.some((n) => s.vue(n)?.source === 'editeur') ? t('connecteurs.limite_apps', { assistant: s.nom }) : null,
    innommables.length ? t('connecteurs.limite_nom', { assistant: s.nom, noms: innommables.join(', ') }) : null,
    // Épinglée ailleurs que sur ce poste ; le placement automatique, lui, ne se connaît qu'au lancement.
    (tk.frontmatter?.executeur && tk.frontmatter.executeur !== 'chef') || tk.frontmatter?.ou === 'codespace' ? t('connecteurs.limite_distant', { assistant: s.nom }) : null,
  ].filter(Boolean);
}

// INV-CONN-5 : l'alerte dit les noms en cause et si chaque envoi sera demandé ; elle informe, la garde reste l'accord INV-CONN-4.
const texteAlerte = (a) => [t('connecteurs.combinaison_note', { externe: a.externe.join(', '), sortant: a.sortant.join(', ') }),
  t(a.gardee ? 'connecteurs.combinaison_gardee' : 'connecteurs.combinaison_non_gardee')].join(' ');
const alerter = (tk, connecteurs) => api(`/taches/${encodeURIComponent(tk.id)}/connecteurs/alerte`, { methode: 'POST', corps: { connecteurs } });

function detailler(corps, s, notes, regler) {
  const cases = s.liste.map((nom) => {
    const v = s.vue(nom);
    return h('li', null, h('label', null,
      h('input', { type: 'checkbox', 'data-id': 'cx-case', 'data-nom': nom, checked: s.choisis.includes(nom) ? true : null,
        onchange: (e) => regler(nom, e.target.checked) }), ' ', nom), v?.lourd ? [' ', pastillePoids()] : null,
    v?.choisissable ? null : h('span', { class: 'note', 'data-id': v?.etat === 'secret_manquant' ? 'cx-secret-manquant' : null },
      ` ${v?.etat === 'secret_manquant' ? t('connecteurs.etat_secret_manquant') : t('connecteurs.non_fourni', { assistant: s.nom })}`));
  });
  remplacer(corps,
    h('p', { class: 'note', 'data-id': 'cx-explication' }, explication(s)),
    h('div', { 'data-id': 'cx-combinaison-zone' }),
    s.manquants.length ? h('p', { class: 'avertissement', role: 'alert', 'data-id': 'cx-avertissement' }, t('connecteurs.manquants', { assistant: s.nom, noms: s.manquants.join(', ') })) : null,
    cases.length ? h('ul', { class: 'cx-cases' }, cases) : h('p', { class: 'note', 'data-id': 'cx-rien' }, t('connecteurs.tache_rien', { assistant: s.nom })),
    notes.map((texte) => h('p', { class: 'note', 'data-id': 'cx-limite' }, `⚠ ${texte}`)),
    h('button', { class: 'b-lien', type: 'button', 'data-id': 'cx-voir', onclick: () => ouvrirVue('connecteurs') }, t('connecteurs.voir')));
}

export function choixConnecteurs(tk, surTache) {
  if (!POSTE || humain(tk)) return null;
  const resume = h('summary', { 'data-id': 'cx-resume', title: t('connecteurs.choix_titre') }, t('connecteurs.titre'));
  const corps = h('div', { class: 'cx-corps' });
  const boite = h('details', { class: 'cx-choix', 'data-id': 'cx-choix', open: ouvertPour === tk.id ? true : null,
    ontoggle: () => { if (boite.isConnected) ouvertPour = boite.open ? tk.id : ''; } }, resume, corps);

  const peindre = (d) => {
    const s = situation(tk, d);
    const regler = async (nom, coche) => {
      const voulu = coche ? [...s.choisis, nom] : s.choisis.filter((n) => n !== nom);
      let confirmee = false;
      // Une case à la fois : un second clic partirait de la liste d'avant et pourrait réaccorder ce qu'on vient d'ôter.
      corps.querySelectorAll('input').forEach((i) => { i.disabled = true; });
      try {
        // Retirer une case ne demande rien. Si l'alerte ne se lit pas, le serveur décide : il refuse sans confirmation.
        const a = coche ? await alerter(tk, voulu).catch(() => null) : null;
        if (a?.alerte && [...a.externe, ...a.sortant].includes(nom)) {
          if (!confirm(`${texteAlerte(a)}\n\n${t('connecteurs.combinaison_question')}`)) { peindre(d); return; }
          confirmee = true;
        }
        await surTache(await api(`/taches/${encodeURIComponent(tk.id)}/connecteurs`, { methode: 'PUT', corps: { connecteurs: voulu, confirmer_combinaison: confirmee } }));
      } catch (e) { peindre(d); erreur(e.message); } // la case revient à ce que la fiche porte
    };
    resumer(resume, s);
    detailler(corps, s, limites(s, d, tk), regler);
    // Ce que la tâche réunit déjà (choix d'avant, ou héritage de l'assistant) : dit sans qu'on ait rien à cocher.
    const zone = corps.querySelector('[data-id="cx-combinaison-zone"]');
    if (s.choisis.length || s.tout) alerter(tk, s.choisis).then((a) => {
      if (a.alerte && zone.isConnected) remplacer(zone, h('p', { class: 'avertissement', role: 'alert', 'data-id': 'cx-combinaison' }, `⚠ ${texteAlerte(a)}`));
    }, () => {});
  };
  const lire = (frais) => charger(frais).then(peindre, (e) => remplacer(corps, h('p', { class: 'avertissement' }, e.message)));
  resume.addEventListener('click', () => { if (!boite.open) lire(true); }); // à l'ouverture, relire les réglages du poste
  lire(false);
  return boite;
}
