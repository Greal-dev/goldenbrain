// Rôle : causes des échecs et arrêts (INV-INCIDENT-1) — panneau « Incidents » du bandeau (jauge par compte, liste
// datée : moteur, cause lisible, action de GoldenBrain, geste proposé) et bandeau de la conversation d'une tâche.
// Frontières : lit GET /api/incidents et GET /api/economie ; aucun geste automatique.
import { h, $, heure } from './dom.js';
import { on, erreur } from './store.js';
import { api } from './api.js';
import { t, LOCALE } from './langues.js';
import { charger } from './paresseux.js';
import { deroulant } from './deroulant.js';

let der = null;
export const quand = (iso) => { const d = new Date(iso); return `${d.toLocaleDateString(LOCALE)} ${heure(iso)}`; };

// Bandeau de la conversation : dernier incident encore ouvert de la tâche (levé au prochain tour abouti).
export function bandeauIncident(inc) {
  if (!inc) return null;
  return h('div', { class: 'incident', role: 'status', 'data-id': 'incident', title: inc.motif },
    h('b', null, inc.libelle), ' ' + (inc.role && inc.role !== 'tache' ? t('incidents.suite_role', { assistant: inc.harnais, role: inc.role, date: quand(inc.date) }) : t('incidents.suite', { assistant: inc.harnais, date: quand(inc.date) })),
    h('div', null, t('incidents.action', { action: inc.action })), h('div', { class: 'note' }, t('incidents.geste_propose', { geste: inc.geste })));
}

async function compter() {
  try {
    const d = await api('/incidents?limite=50');
    const n = d.incidents.filter((i) => !i.clos).length + Object.keys(d.epuises || {}).length;
    $('#n-incidents').textContent = String(n);
    $('#btn-incidents').classList.toggle('alerte', n > 0);
  } catch { /* le compteur attendra le prochain incident */ }
}

export function initIncidents() {
  der = deroulant({ bouton: $('#btn-incidents'), panneau: $('#panneau-incidents'), titre: t('index.incidents'), 
    remplir: (c) => charger('incident-panel').then((m) => m.fillIncidents(c, der)).catch((e) => erreur(e.message)) }); // INV-DEROULANT-1
  on('incident', () => { compter(); der.redessiner(); });
  compter();
}
