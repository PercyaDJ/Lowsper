// Micro : le son est rangé dans le stockage local toutes les cinq secondes, puis envoyé à la fin.
import { Erreur } from './api.js';
import * as envois from './envois.js';

const FORMATS = [['audio/webm;codecs=opus', 'webm'], ['audio/mp4', 'm4a'], ['audio/ogg;codecs=opus', 'ogg']]; // prettier-ignore

const SOURD = 0.005; // crête sous laquelle le micro n'entend presque rien
const PATIENCE_S = 10;

export const courant = { actif: false, entree: null, debut: 0, cumul: 0, pause: false, niveau: 0, sourd: false };
let enregistreur, flux, verrou, contexte, suite, garde;

export const possible = () => !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder);

async function garderEcran() {
  try {
    verrou = await navigator.wakeLock?.request('screen');
  } catch {
    // Refusé (batterie faible) ou absent : l'avertissement affiché avant de commencer reste vrai
  }
}

const signaler = () => dispatchEvent(new CustomEvent('hub:micro'));

/** limite : durée au-delà de laquelle le serveur refuserait le son, en secondes. */
export async function demarrer(options, titre, limite) {
  const f = FORMATS.find(([m]) => MediaRecorder.isTypeSupported(m));
  if (!f) throw new Erreur('micro_format');
  try {
    flux = await navigator.mediaDevices.getUserMedia({
      // Bruit réduit à la source : mesuré, decision.md §72. Pas d'anti-écho : tout le monde est dans la pièce
      audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true },
    });
  } catch (e) {
    throw new Erreur(e.name === 'NotAllowedError' ? 'micro_refuse' : 'micro_absent');
  }
  let entree;
  try {
    entree = await envois.creer(`${titre}.${f[1]}`, 'audio', options, true);
  } catch (e) {
    for (const p of flux.getTracks()) p.stop();
    throw e;
  }
  enregistreur = new MediaRecorder(flux, { mimeType: f[0], audioBitsPerSecond: 48000 });
  suite = Promise.resolve();
  enregistreur.ondataavailable = (e) => {
    if (!e.data.size) return;
    // L'ordre des morceaux compte : chacun attend que le précédent soit écrit
    suite = suite.then(() => envois.ajouter(entree, e.data)).catch((x) => {
      courant.erreur = x.code;
      signaler();
    }); // prettier-ignore
  };
  // Micro débranché, ou coupé par le téléphone : on garde ce qui est capté et on le dit
  flux.getAudioTracks()[0].addEventListener('ended', () => {
    courant.coupe = true;
    signaler();
  });
  enregistreur.start(5000);
  Object.assign(courant, {
    actif: true,
    entree,
    debut: Date.now(),
    cumul: 0,
    pause: false,
    erreur: null,
    coupe: false,
    sourd: false,
  });
  // Ici et non dans l'écran d'enregistrement : la limite vaut aussi quand on regarde autre chose
  garde = setInterval(() => {
    if (ecoule() < limite) return;
    clearInterval(garde);
    void arreter(true).then(() => dispatchEvent(new CustomEvent('hub:limite')));
  }, 1000);
  mesurer();
  await garderEcran();
  signaler();
}

function mesurer() {
  contexte = new AudioContext();
  const a = contexte.createAnalyser();
  a.fftSize = 512;
  contexte.createMediaStreamSource(flux).connect(a);
  const d = new Float32Array(a.fftSize);
  const ici = contexte;
  let entendu = Date.now();
  const lire = () => {
    if (!courant.actif || contexte !== ici) return;
    a.getFloatTimeDomainData(d);
    const crete = d.reduce((m, x) => Math.max(m, Math.abs(x)), 0);
    // En décibels, de -60 à 0 : une voix lointaine fait bouger la jauge
    courant.niveau = Math.min(1, Math.max(0, 1 + Math.log10(crete || 1e-9) / 3));
    // Mesure suspendue par le navigateur : elle vaut zéro sans que le micro soit en cause
    if (crete > SOURD || courant.pause || ici.state !== 'running') entendu = Date.now();
    courant.sourd = Date.now() - entendu > PATIENCE_S * 1000;
    setTimeout(lire, 200);
  };
  lire();
}

/** Moment à retrouver : gardé avec l'enregistrement, écrit au morceau suivant. Rend le nombre de moments. */
export function marquer() {
  const { options } = courant.entree;
  options.marques = [...(options.marques || []), Math.floor(ecoule())].slice(-200);
  return options.marques.length;
}

export const ecoule = () => (courant.cumul + (courant.pause ? 0 : Date.now() - courant.debut)) / 1000;

export function basculerPause() {
  if (courant.pause) {
    enregistreur.resume();
    courant.debut = Date.now();
  } else {
    enregistreur.pause();
    courant.cumul += Date.now() - courant.debut;
  }
  courant.pause = !courant.pause;
  signaler();
}

export async function arreter(garder, options) {
  clearInterval(garde);
  const fini = new Promise((ok) => enregistreur.addEventListener('stop', ok, { once: true }));
  if (enregistreur.state !== 'inactive') {
    enregistreur.stop();
    await fini;
  }
  await suite;
  for (const p of flux.getTracks()) p.stop();
  await verrou?.release().catch(() => {});
  await contexte?.close().catch(() => {});
  const { entree } = courant;
  Object.assign(courant, { actif: false, entree: null, pause: false, niveau: 0, sourd: false });
  if (garder) await envois.terminer(entree, options);
  else await envois.supprimer(entree);
  signaler();
}

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible' && courant.actif) void garderEcran();
});
addEventListener('beforeunload', (e) => {
  if (courant.actif) e.preventDefault();
});
