// Outils communs aux parcours : serveur jetable, navigateur, contrôles de chaque écran.
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { lancer, NAVIGATEUR } from '../../scripts/navigateur.mjs';
import { FR } from '../../web/js/textes.js';

export { NAVIGATEUR };
export const MOT = 'un mot de passe fictif';
const ICI = dirname(fileURLToPath(import.meta.url));
// Port libre, sauf si le serveur est lancé à part
const PORT =
  Number(process.env.HUB_PORT_ESSAI) ||
  (await new Promise((ok) => {
    const s = createServer().listen(0, '127.0.0.1', () => {
      const { port } = s.address();
      s.close(() => ok(port));
    });
  }));
export const BASE = `https://localhost:${PORT}`;

// Une clé affichée telle quelle est un texte oublié dans le catalogue
const CLES = Object.keys(FR).filter((k) => k.includes('.'));
let reussis = 0;
const echecs = [];
export function verifier(nom, vrai, detail = '') {
  if (vrai) reussis++;
  else echecs.push(`${nom}${detail ? ` : ${detail}` : ''}`);
  console.log(`${vrai ? '  ok   ' : '  ÉCHEC'} ${nom}${vrai || !detail ? '' : ` : ${detail}`}`);
}
export function bilan(titre) {
  for (const e of echecs) console.log(`ÉCHEC ${e}`);
  console.log(`RÉSUMÉ ${titre} : ${reussis} vérifications, ${echecs.length} échec(s)`);
  return echecs.length ? 1 : 0;
}

/** Vraie API, vrai travailleur, fausse transcription (voir serveur.py). HUB_JETON : serveur déjà lancé à part. */
export async function serveur() {
  if (process.env.HUB_JETON) return { jeton: process.env.HUB_JETON, fermer() {} };
  const dossier = mkdtempSync(join(tmpdir(), 'hub-e2e-'));
  const python = process.env.HUB_PYTHON || join(ICI, '../../.venv/bin/python');
  const p = spawn(python, [join(ICI, 'serveur.py'), dossier, String(PORT)], { stdio: ['pipe', 'pipe', 'inherit'] });
  const jeton = await new Promise((ok, non) => {
    let recu = '';
    const delai = setTimeout(() => {
      p.kill();
      non(new Error(`serveur muet après une minute, reçu : ${JSON.stringify(recu)}`));
    }, 60000);
    p.stdout.on('data', (d) => {
      const m = /prêt (\S+)\n/.exec((recu += d));
      if (!m) return;
      clearTimeout(delai);
      ok(m[1]);
    });
    p.on('exit', (c) => non(new Error(`serveur arrêté, code ${c}`)));
  });
  return {
    jeton,
    demo: () =>
      new Promise((ok) => {
        p.stdout.on('data', (d) => String(d).includes('chargée') && ok());
        p.stdin.write('demo\n');
      }),
    /** Serveur muet : les connexions sont acceptées, rien ne répond. */
    figer: () => p.kill('SIGSTOP'),
    reprendre: () => p.kill('SIGCONT'),
    fermer() {
      p.kill('SIGCONT');
      p.kill();
      rmSync(dossier, { recursive: true, force: true });
    },
  };
}

export function navigateur() {
  if (NAVIGATEUR === 'chromium')
    // L'option de certificat est nécessaire au service worker : le certificat du test est auto-signé
    return lancer({
      args: ['--ignore-certificate-errors', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
    });
  if (NAVIGATEUR === 'firefox')
    return lancer({
      firefoxUserPrefs: { 'media.navigator.streams.fake': true, 'media.navigator.permission.disabled': true },
    });
  return lancer();
}

/** Ce que l'on voyait au moment d'un échec : sans cela, un échec rare reste inexpliqué. */
export async function texteAffiche(nav) {
  const vues = [];
  for (const p of nav.contexts().flatMap((x) => x.pages()))
    vues.push(
      `${p.url()} : ${(await p.innerText('body', { timeout: 2000 }).catch(String)).replace(/\s+/g, ' ').slice(0, 500)}`
    );
  return vues.join('\n');
}

/** Page surveillée : toute erreur de la console, toute adresse extérieure et tout refus de la CSP sont relevés. */
export async function page(nav, options) {
  const cx = await nav.newContext({ ignoreHTTPSErrors: true, ...options });
  cx.setDefaultTimeout(20000);
  const p = await cx.newPage();
  p.releve = { erreurs: [], dehors: [], horsLigne: false };
  // WebKit annonce ainsi une requête annulée par un rechargement. Vers le même site, ce motif ne peut pas être un refus
  const annulee = (m) => /due to access control checks/.test(m) && m.replace('https: /', 'https://').includes(BASE);
  p.on('pageerror', (e) => annulee(String(e)) || p.releve.erreurs.push(String(e.stack || e)));
  p.on('console', (m) => {
    // Le navigateur consigne lui-même les réponses 4xx et les coupures provoquées par le test
    if (
      m.type() === 'error' &&
      !annulee(m.text()) &&
      !/Failed to load resource|status of 4|certificate|Service-?Worker/i.test(m.text())
    )
      p.releve.erreurs.push(m.text());
  });
  cx.on('request', (r) => {
    if (!/^(blob|data):/.test(r.url()) && new URL(r.url()).origin !== BASE) p.releve.dehors.push(r.url());
  });
  return p;
}

export async function premierCompte(p, jeton, anglais = false) {
  await p.goto(`${BASE}/#/premier?jeton=${jeton}`);
  // Le formulaire est redessiné avec le jeton du lien : le remplir avant ferait perdre la saisie du test
  await p.waitForFunction((j) => document.querySelector('input[name=jeton]')?.value === j, jeton);
  await p.getByLabel(anglais ? 'Your name' : 'Votre nom').fill('Camille Fictif');
  await p.getByLabel(anglais ? 'Username' : 'Identifiant').fill('camille');
  await p.getByLabel(anglais ? 'Password' : 'Mot de passe').fill(MOT);
  await p.getByRole('button', { name: anglais ? 'Create the account' : 'Créer le compte' }).click();
}

export async function aller(p, route) {
  await p.goto(`${BASE}/#/${route}`);
  await p.waitForFunction(() => !document.querySelector('.chargement') && document.querySelector('#vue h1'));
}

/** Contrôles d'accessibilité et de mise en page communs à tous les écrans. */
export async function ecran(p, nom) {
  const defauts = await p.evaluate((cles) => {
    for (const a of document.getAnimations()) if (a.effect.getComputedTiming().iterations !== Infinity) a.finish();
    const d = [];
    const visible = (e) => e.checkVisibility({ visibilityProperty: true }) && !e.closest('.invisible, .evitement');
    if (document.documentElement.scrollWidth > innerWidth)
      d.push(`déborde : ${document.documentElement.scrollWidth} px`);
    if (document.querySelectorAll('h1').length !== 1) d.push(`${document.querySelectorAll('h1').length} titres h1`);
    const brut = cles.filter((k) => document.body.innerText.includes(k));
    if (brut.length) d.push(`clé non traduite : ${brut}`);
    for (const e of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, summary')) {
      if (!visible(e)) continue;
      const nomme = e.getAttribute('aria-label') || e.labels?.[0]?.innerText || e.innerText || e.title;
      if (!nomme?.trim()) d.push(`sans nom : ${e.outerHTML.slice(0, 90)}`);
      // Un lien dans une phrase n'est pas une cible isolée (WCAG 2.5.8)
      if (e.matches('p a, li a:not(.carte), .texte a, .lien')) continue;
      const boite = (e.matches('[type=radio], [type=checkbox]') ? e.closest('label') : e).getBoundingClientRect();
      if (boite.height < 43.5) d.push(`cible de ${Math.round(boite.height)} px : ${(nomme || '').trim().slice(0, 40)}`);
    }
    // Contraste AA : couleur du texte contre le premier fond opaque
    const toile = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
    const rvb = (c) => {
      toile.clearRect(0, 0, 1, 1);
      toile.fillStyle = c;
      toile.fillRect(0, 0, 1, 1);
      return [...toile.getImageData(0, 0, 1, 1).data];
    };
    const lum = (c) => c.slice(0, 3).map((x) => ((x /= 255) <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4)).reduce((s, x, i) => s + x * [0.2126, 0.7152, 0.0722][i], 0); // prettier-ignore
    const vus = new Set();
    const marche = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (marche.nextNode()) {
      const e = marche.currentNode.parentElement;
      if (!marche.currentNode.data.trim() || !visible(e) || e.closest('[disabled], script, style, option')) continue;
      const s = getComputedStyle(e);
      let f = e;
      let fond = [0, 0, 0, 0];
      while (f && fond[3] < 255) {
        fond = rvb(getComputedStyle(f).backgroundColor);
        f = f.parentElement;
      }
      if (fond[3] < 255) fond = rvb(getComputedStyle(document.documentElement).backgroundColor);
      const [a, b] = [lum(rvb(s.color)), lum(fond)].sort((x, y) => y - x);
      const r = (a + 0.05) / (b + 0.05);
      const grand = parseFloat(s.fontSize) >= 24 || (parseFloat(s.fontSize) >= 18.66 && s.fontWeight >= 700);
      if (r < (grand ? 3 : 4.5)) vus.add(`contraste ${r.toFixed(2)} : ${marche.currentNode.data.trim().slice(0, 40)}`);
    }
    return [...d, ...vus];
  }, CLES);
  verifier(
    `écran ${nom} : tient en largeur, libellés, cibles de 44 px, contraste AA`,
    !defauts.length,
    defauts.slice(0, 6).join(' ; ')
  );
}

export const locaux = (p) =>
  p.evaluate(
    () =>
      new Promise((ok) => {
        const r = indexedDB.open('hub-envois', 1);
        r.onsuccess = () => {
          const tr = r.result.transaction(['envois', 'morceaux']);
          const [a, b] = [tr.objectStore('envois').count(), tr.objectStore('morceaux').count()];
          tr.oncomplete = () => {
            r.result.close();
            ok(a.result + b.result);
          };
        };
      })
  );
