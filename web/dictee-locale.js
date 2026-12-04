// Rôle : voie locale de la dictée (INV-DICTEE-1) : enregistre le micro, encode un WAV PCM 16 kHz mono, le fait transcrire par
// le serveur (`POST /api/dictee`) et insère le texte à la position du curseur.
// Frontières : chargé à la demande par `dictee.js` ; aucune dépendance (Web Audio natif) ; n'envoie rien dans la conversation.
import { LANGUE } from './langues.js';

const HZ = 16000;

function wav(blocs, hzSource) {
  const n = blocs.reduce((s, b) => s + b.length, 0);
  const pas = hzSource / HZ;
  const sortie = Math.floor(n / pas);
  const plat = new Float32Array(n);
  let o = 0;
  for (const b of blocs) { plat.set(b, o); o += b.length; }
  const vue = new DataView(new ArrayBuffer(44 + sortie * 2));
  const ecrire = (i, s) => { for (let k = 0; k < s.length; k++) vue.setUint8(i + k, s.charCodeAt(k)); };
  ecrire(0, 'RIFF'); vue.setUint32(4, 36 + sortie * 2, true); ecrire(8, 'WAVEfmt ');
  vue.setUint32(16, 16, true); vue.setUint16(20, 1, true); vue.setUint16(22, 1, true);
  vue.setUint32(24, HZ, true); vue.setUint32(28, HZ * 2, true); vue.setUint16(32, 2, true); vue.setUint16(34, 16, true);
  ecrire(36, 'data'); vue.setUint32(40, sortie * 2, true);
  for (let i = 0; i < sortie; i++) { // moyenne de la fenêtre source : sous-échantillonnage sans repliement grossier
    const a = Math.floor(i * pas), z = Math.max(a + 1, Math.floor((i + 1) * pas));
    let s = 0; for (let k = a; k < z && k < n; k++) s += plat[k];
    const v = Math.max(-1, Math.min(1, s / (z - a)));
    vue.setInt16(44 + i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
  }
  return new Blob([vue], { type: 'audio/wav' });
}

export function enregistreur(ta, etat, erreur) {
  let flux = null, ctx = null, noeud = null, blocs = [];
  async function demarrer() {
    try { flux = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { return erreur('dictee.refus'); }
    try {
      ctx = new AudioContext();
      await ctx.resume();
      await ctx.audioWorklet.addModule('/dictee-capture.js');
      noeud = new AudioWorkletNode(ctx, 'capture-dictee');
      noeud.port.onmessage = (e) => blocs.push(e.data);
      ctx.createMediaStreamSource(flux).connect(noeud);
      noeud.connect(ctx.destination); // sortie muette : sans elle certains navigateurs ne tirent pas le noeud
      blocs = [];
      etat('ecoute');
    } catch { liberer(); erreur('dictee.micro'); }
  }
  function liberer() {
    flux?.getTracks().forEach((p) => p.stop());
    noeud?.disconnect();
    const c = ctx; flux = noeud = ctx = null;
    return c?.close().catch(() => {});
  }
  async function arreter() {
    const hz = ctx.sampleRate, audio = wav(blocs, hz);
    liberer();
    etat('attente');
    try {
      const r = await fetch(`/api/dictee?langue=${LANGUE}`, { method: 'POST', headers: { 'X-Orchestrateur': '1', 'Content-Type': 'audio/wav' }, body: audio });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) return erreur(typeof d.detail === 'string' ? d.detail : 'dictee.erreur', typeof d.detail === 'string');
      const texte = (d.texte || '').trim();
      if (!texte) return;
      const a = ta.selectionStart, avant = ta.value.slice(0, a);
      ta.setRangeText((avant && !/\s$/.test(avant) ? ' ' : '') + texte, a, ta.selectionEnd, 'end');
      ta.dispatchEvent(new Event('input', { bubbles: true })); // INV-BROUILLON-1 : comme une frappe
    } catch { erreur('dictee.reseau'); } finally { etat(''); }
  }
  return { basculer: () => (ctx ? arreter() : demarrer()) };
}
