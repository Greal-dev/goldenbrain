// Rôle : écoute vocale et insertion du texte reconnu dans la zone de saisie (INV-DICTEE-1).
// Frontières : chargé à la demande par `dictee.js` ; écrit seulement dans la zone de saisie (événement `input`, donc
// brouillon INV-BROUILLON-1) ; n'envoie rien. Le texte provisoire occupe la même plage que le texte final qui le remplace.
import { LANGUE } from './langues.js';

const LOCALES = { fr: 'fr-FR', en: 'en-US', de: 'de-DE', es: 'es-ES' };
const ERREURS = { 'not-allowed': 'dictee.refus', 'service-not-allowed': 'dictee.refus', network: 'dictee.reseau' };
const IGNOREES = ['no-speech', 'aborted'];

export function ecouteur(ta, etat, erreur) {
  const Reco = window.SpeechRecognition || window.webkitSpeechRecognition;
  let reco = null, debut = 0, longueur = 0, pose = false;
  // Une frappe pendant l'écoute : la suite s'insère à la nouvelle position du curseur, sans écraser ce qui a été écrit.
  const reancrer = () => { if (pose) { pose = false; return; } debut = ta.selectionStart; longueur = 0; };
  const poser = (texte) => {
    const avant = ta.value.slice(0, debut);
    const insere = (texte && avant && !/\s$/.test(avant) ? ' ' : '') + texte;
    ta.setRangeText(insere, debut, debut + longueur, 'end');
    longueur = insere.length;
    pose = true;
    ta.dispatchEvent(new Event('input', { bubbles: true }));
  };
  function demarrer() {
    reco = new Reco();
    reco.lang = LOCALES[LANGUE] || 'en-US';
    reco.continuous = true;
    reco.interimResults = true;
    debut = ta.selectionStart; longueur = 0;
    reco.onresult = (e) => poser(Array.from(e.results, (r) => r[0].transcript.trim()).join(' ').trim());
    reco.onerror = (e) => { if (!IGNOREES.includes(e.error)) erreur(ERREURS[e.error] || 'dictee.erreur'); };
    reco.onend = () => { etat(''); ta.removeEventListener('input', reancrer); reco = null; };
    ta.addEventListener('input', reancrer);
    try { reco.start(); etat('ecoute'); } catch { reco.onend(); erreur('dictee.erreur'); }
  }
  return { basculer: () => (reco ? reco.stop() : demarrer()) };
}
