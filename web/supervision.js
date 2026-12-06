// Rôle : encart « Rapport d'avancement du manager » des Réglages (groupe Connexions, près de Telegram) — fréquence
//        (quotidien, hebdomadaire, désactivé), heures (une échéance à chacune : ajouter, retirer), jour, prochaine échéance, dernier rapport, « Rapport maintenant ».
// Frontières : GET/PUT /api/manager/supervision, POST /api/manager/supervision/maintenant ; le serveur calcule
//        l'échéance et le relevé. Module chargé à la demande (hors budget du premier affichage). INV-SUPERVISION-3.
import { h, remplacer } from './dom.js';
import { api } from './api.js';
import { erreur, emit } from './store.js';
import { t, LOCALE } from './langues.js';

const FREQUENCES = ['quotidien', 'hebdo', 'desactive'];
const JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
const date = (d) => (d ? new Date(d).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' }) : '');

export function sectionSupervision() {
  const zone = h('div', { class: 'rg-supervision', 'data-id': 'supervision' }, h('p', { class: 'note' }, t('supervision.lecture')));
  const regler = async (r, champ, valeur) => {
    try { dessiner(await api('/manager/supervision', { methode: 'PUT', corps: { frequence: r.frequence, heures: r.heures, jour: r.jour, [champ]: valeur } })); } catch (e) { erreur(e.message); }
  };
  const dessiner = (r) => {
    emit('resume', ['supervision', t(`supervision.resume_${r.frequence}`)]);
    const actif = r.frequence !== 'desactive';
    remplacer(zone,
      h('div', { class: 'rg-mode', role: 'group', 'aria-label': t('supervision.titre') }, FREQUENCES.map((v) =>
        h('button', { class: 'btn', type: 'button', 'data-id': `supervision-${v}`, 'aria-pressed': String(v === r.frequence),
          onclick: () => { if (v !== r.frequence) regler(r, 'frequence', v); } }, t(`supervision.${v}`)))),
      actif ? h('p', { class: 'note' },
        t('supervision.heures'), ' ',
        r.heures.map((x, i) => h('span', { class: 'rg-heure' },
          h('input', { type: 'time', 'data-id': `supervision-heure-${i}`, 'aria-label': t('supervision.heure'), value: x,
            onchange: (e) => { if (e.target.value) regler(r, 'heures', r.heures.map((y, j) => (j === i ? e.target.value : y))); } }),
          r.heures.length > 1 ? h('button', { class: 'btn', type: 'button', 'data-id': `supervision-retirer-${i}`, 'aria-label': t('supervision.retirer_heure'),
            title: t('supervision.retirer_heure'), onclick: () => regler(r, 'heures', r.heures.filter((_, j) => j !== i)) }, '×') : null, ' ')),
        h('button', { class: 'btn', type: 'button', 'data-id': 'supervision-ajouter-heure',
          onclick: () => regler(r, 'heures', [...r.heures, r.heures.includes('20:00') ? '12:00' : '20:00']) }, t('supervision.ajouter_heure')),
        r.frequence === 'hebdo' ? h('label', null, ' ', t('supervision.jour'), ' ',
          h('select', { 'data-id': 'supervision-jour', onchange: (e) => regler(r, 'jour', e.target.value) },
            JOURS.map((j) => h('option', { value: j, selected: j === r.jour ? true : null }, t(`supervision.jour_${j}`))))) : null) : null,
      h('p', { class: 'note', 'data-id': 'supervision-etat' },
        [actif && r.prochaine ? t('supervision.prochaine', { date: date(r.prochaine) }) : '',
          r.dernier_rapport ? t('supervision.dernier', { date: date(r.dernier_rapport) }) : ''].filter(Boolean).join(' · ') || t('supervision.aucun')),
      h('button', { class: 'btn', type: 'button', 'data-id': 'supervision-maintenant', onclick: async () => {
        try { await api('/manager/supervision/maintenant', { methode: 'POST' }); erreur(t('supervision.lance'), 'info'); } catch (e) { erreur(e.message); }
      } }, t('supervision.maintenant')));
  };
  api('/manager/supervision').then(dessiner).catch((e) => erreur(e.message));
  return zone;
}
