// Rôle : choix « Prudence des agents » (Libre / Limité au dossier du projet), dans Réglages → Agents et aux premiers pas,
//        avec, par assistant, ce que « limité » fait réellement (limité, commandes en bac à sable ou refusées,
//        incapable de se limiter, arguments personnalisés).
// Frontières : GET/PUT /api/prudence (poste seulement) ; le serveur calcule les arguments effectifs, rien n'est déduit ici.
// Invariant : INV-PRUDENCE-1 (le réglage s'applique au prochain tour ; des arguments posés à la main priment).
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur, emit } from './store.js';
import { t } from './langues.js';

const NOMS = { claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode', copilot: 'Copilot', agy: 'Antigravity' };

function etatHarnais(x, niveau) {
  const nom = NOMS[x.nom] || x.nom;
  if (x.personnalise) return t('prudence.harnais_perso', { nom });
  if (niveau === 'libre') return t('prudence.harnais_libre', { nom });
  if (!x.limitable) return t('prudence.harnais_incapable', { nom });
  if (x.nom === 'opencode') return t('prudence.harnais_limite_opencode', { nom });
  if (x.bac === true) return t('prudence.harnais_limite_bac', { nom });
  return t(x.bac === false ? 'prudence.harnais_limite_sans_bac' : 'prudence.harnais_limite', { nom });
}

export function sectionPrudence() {
  const zone = h('div', { class: 'rg-prudence', 'data-id': 'prudence' });
  const dessiner = (r) => {
    emit('resume', ['prudence', t(`prudence.resume_${r.niveau}`)]);
    const bouton = (v) => h('button', { class: 'btn', type: 'button', 'data-id': `prudence-${v}`, 'aria-pressed': String(v === r.niveau),
      onclick: async () => { if (v !== r.niveau) try { dessiner(await api('/prudence', { methode: 'PUT', corps: { niveau: v } })); } catch (e) { erreur(e.message); } } }, t(`prudence.${v}`));
    remplacer(zone,
      h('div', { class: 'rg-mode', role: 'group', 'aria-label': t('prudence.titre') }, r.niveaux.map(bouton)),
      h('p', { class: 'note', 'data-id': 'prudence-explication' }, t(`prudence.${r.niveau}_aide`)),
      h('ul', { class: 'rg-liste', 'data-id': 'prudence-harnais' }, r.harnais.map((x) => h('li', { 'data-harnais': x.nom }, etatHarnais(x, r.niveau)))),
      h('p', { class: 'note' }, t('prudence.ecrit')));
  };
  api('/prudence').then(dessiner).catch((e) => erreur(e.message));
  return zone;
}
