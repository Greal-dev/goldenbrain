// Rôle : AudioWorklet de la dictée locale (INV-DICTEE-1) : renvoie au module `dictee-locale.js` chaque bloc audio du micro.
// Frontières : exécuté dans le fil audio, chargé par `audioWorklet.addModule` ; aucun accès au DOM ni à l'API.
registerProcessor('capture-dictee', class extends AudioWorkletProcessor {
  process(entrees) {
    if (entrees[0][0]) this.port.postMessage(entrees[0][0].slice());
    return true;
  }
});
