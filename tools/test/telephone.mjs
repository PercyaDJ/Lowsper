// Page téléphone (telephone/), servie en HTTP local comme le fera l'hébergement (decision.md §78).
//
// Sans modèle (CI) :
//   - politique de sécurité : Hugging Face seulement ; code réseau : sw.js, pour les fichiers de la page ;
//   - liste des fichiers gardés sur le téléphone à jour, textes identiques au catalogue ;
//   - préparation : empreinte fausse refusée, rien de gardé ; page relancée sans réseau ; anglais.
// Avec --e2e (modèle tinyasr-fr dans .cache) :
//   - préparation, puis réunion au micro simulé, coupure, panne du moteur, compte rendu, partage ;
//   - réunion retrouvée après une fermeture ; enregistrement importé ; annulation ;
//   - aucune requête vers un autre site après la préparation, et tout marche serveur éteint.
// Usage : node test/telephone.mjs [--e2e] [--captures]   (CHROMIUM_PATH si besoin)
import { chromium, devices } from 'playwright-core';
import { createHash } from 'node:crypto';
import http from 'node:http';
import { mkdir, readFile } from 'node:fs/promises';
import { dirname, extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import { precache } from '../telephone.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const out = join(here, 'output');
await mkdir(out, { recursive: true });
const e2e = process.argv.includes('--e2e');
const captures = process.argv.includes('--captures');

let failed = 0;
async function test(name, fn) {
  if (failed && e2e) return console.log('       ' + name + ' : non lancé'); // chaque étape suit la précédente
  try {
    await fn();
    console.log('OK    ' + name);
  } catch (e) {
    failed++;
    console.log('ÉCHEC ' + name + '\n      ' + (e.stack || e.message));
  }
}

const read = (f) => readFile(join(root, f), 'utf8');
const html = await read('telephone/index.html');
const code = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:\\])\/\/.*$/gm, '$1');

await test('politique de sécurité : Hugging Face seulement, ni unsafe-inline ni unsafe-eval', () => {
  const csp = html.match(/Content-Security-Policy" content="([^"]+)"/)[1];
  const rules = new Map(csp.split(';').map((d) => [d.trim().split(/\s+/)[0], d.trim().split(/\s+/).slice(1)]));
  assert.deepEqual(rules.get('connect-src'), ['https://huggingface.co', 'https://*.huggingface.co', 'https://*.hf.co']);
  assert.deepEqual(rules.get('default-src'), ["'none'"]);
  for (const [name, values] of rules)
    for (const v of values) {
      assert.ok(name === 'connect-src' || !/^(https?:|wss?:|\*)/.test(v), `${name} autorise ${v}`);
      assert.ok(!["'unsafe-inline'", "'unsafe-eval'"].includes(v), `${name} autorise ${v}`);
    }
  assert.ok(html.indexOf('Content-Security-Policy') < html.indexOf('<script'));
});

await test('code réseau : aucun dans la page, fichiers de la page seulement dans sw.js', async () => {
  const NET = /\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|RTCPeerConnection|WebTransport)\s*\(/g;
  assert.deepEqual([...code(await read('telephone/telephone.js')).matchAll(NET)], []);
  const sw = code(await read('telephone/sw.js'));
  assert.deepEqual(
    [...sw.matchAll(NET)].map((m) => m[1]),
    ['fetch', 'fetch'] // les fichiers de la liste, et ce que la page demande à son propre site
  );
  assert.match(sw, /fetch\(path, \{ cache: 'reload' \}\)/);
  const { files } = JSON.parse((await read('telephone/fichiers.js')).replace(/^[^]*?= /, '').replace(/;\s*$/, ''));
  for (const f of Object.keys(files)) assert.match(f, /^(\.\/|\.\.\/app\/|[a-z])[\w./-]*$/);
  assert.match(sw, /url\.origin !== self\.location\.origin\) return;/);
  for (const f of ['telephone.js', 'sw.js', 'telephone.css'])
    assert.ok(!/['"`(]https?:/.test(code(await read('telephone/' + f))), f);
});

await test('liste des fichiers gardés sur le téléphone : à jour (npm run telephone)', async () => {
  assert.equal((await read('telephone/fichiers.js')).replace(/\r\n/g, '\n'), await precache());
});

await test('textes de la page : identiques au catalogue français', async () => {
  const box = { localStorage: { getItem: () => null } };
  box.window = box;
  vm.createContext(box);
  vm.runInContext(await read('app/js/i18n.js'), box);
  const found = [...html.matchAll(/data-i18n="([^"]+)"[^>]*>([^<]*)</g)];
  assert.ok(found.length > 25);
  for (const [, key, text] of found) assert.equal(text, box.Lowsper.i18n.t(key, null, 'fr'), key);
});

// Hébergement local : le dépôt, sous /Lowsper/, et un faux Hugging Face sur un autre port
const TYPES = {
  '.html': 'text/html',
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.png': 'image/png',
  '.webmanifest': 'application/manifest+json',
};
const listen = (handler) =>
  new Promise((resolve) => {
    const s = http.createServer((req, res) => handler(req, res).catch(() => res.writeHead(404).end()));
    s.listen(0, '127.0.0.1', () => resolve(s));
  });
let corrupt = false;
const hf = await listen(async (req, res) => {
  const cors = { 'access-control-allow-origin': '*', 'access-control-allow-private-network': 'true' };
  if (req.method === 'OPTIONS') return res.writeHead(204, cors).end();
  const size = 32274593;
  const body = corrupt
    ? Buffer.alloc(size)
    : await readFile(join(here, '..', '.cache', 'models', 'tinyasr-fr', 'models', 'fr-de.tzf.gz'));
  res.writeHead(200, { ...cors, 'content-length': body.length }).end(body);
});
const hfBase = `http://127.0.0.1:${hf.address().port}`;
let up = true;
let stale = ''; // fichier servi dans une autre version que celle de la liste
const sha256 = (b) => createHash('sha256').update(b).digest('hex');
const adapt = (page) => String(page).replace('connect-src ', `connect-src ${hfBase} `);
const site = await listen(async (req, res) => {
  if (!up) return req.socket.destroy();
  let path = normalize(decodeURIComponent(new URL(req.url, 'http://x').pathname)).replace(/^\/Lowsper\//, '/');
  if (path.endsWith('/')) path += 'index.html';
  let body = await readFile(join(root, path));
  if (path === '/telephone/index.html') body = adapt(body);
  if (path === '/telephone/fichiers.js')
    body = String(body).replace(/"\.\/": "\w+"/, `"./": "${sha256(adapt(html.replace(/\r\n/g, '\n')))}"`);
  if (path === stale) body = body + '\n';
  res.writeHead(200, { 'content-type': TYPES[extname(path)] || 'application/octet-stream' }).end(body);
});
const url = `http://127.0.0.1:${site.address().port}/Lowsper/telephone/`;

const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH || undefined,
  args: [
    '--use-fake-ui-for-media-stream',
    '--use-fake-device-for-media-stream',
    `--use-file-for-fake-audio-capture=${join(here, 'corpus', 'meeting-fr.wav')}%noloop`,
    '--autoplay-policy=no-user-gesture-required',
  ],
});

async function open(locale = 'fr-FR') {
  const pixel = { ...devices['Pixel 7'] };
  delete pixel.defaultBrowserType;
  const context = await browser.newContext({ ...pixel, locale, acceptDownloads: true, permissions: ['microphone'] });
  await context.addInitScript((base) => {
    window.Lowsper = Object.assign(window.Lowsper || {}, { hfBase: base });
    // Écran gardé allumé : absent du navigateur sans affichage, on compte les demandes
    window.__wake = 0;
    Object.defineProperty(navigator, 'wakeLock', {
      value: {
        request: async () => {
          window.__wake++;
          return (window.__lock = { released: false, release: async () => {} });
        },
      },
    });
    navigator.canShare = (d) => !d.files || d.files.every((f) => f.type === 'text/plain');
    navigator.share = async (d) => {
      window.__shared = { name: d.files[0].name, text: await d.files[0].text() };
    };
  }, hfBase);
  const page = await context.newPage();
  const errors = [];
  const foreign = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('dialog', (d) => d.accept());
  context.on('request', (r) => {
    if (!/^(blob|data):/.test(r.url()) && !r.url().startsWith(url.replace('telephone/', ''))) foreign.push(r.url());
  });
  await page.goto(url);
  return { context, page, errors, foreign };
}
const state = (page) => page.evaluate(() => window.LowsperTel.state);
const shot = (page, name) => captures && page.screenshot({ path: join(root, 'docs', 'images', name + '.png') });
const noOverflow = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);

await test('préparation : modèle altéré refusé, rien de gardé, nouvel essai possible', async () => {
  corrupt = true;
  const { context, page, errors } = await open();
  await page.waitForSelector('#view-setup:not([hidden])');
  assert.match(await page.textContent('#setup'), /^Préparer Lowsper \(environ \d\d Mo\)$/);
  await shot(page, 'telephone-preparation');
  await page.click('#setup');
  await page.waitForSelector('#notice:not([hidden])', { timeout: 120000 });
  assert.match(await page.textContent('#notice'), /pas abouti/);
  assert.equal(await state(page), 'setup');
  assert.equal(await page.isEnabled('#setup'), true);
  assert.equal(await page.evaluate(async () => (await (await caches.open('lowsper-modele')).keys()).length), 0);
  const pages = () => page.evaluate(async () => (await caches.keys()).filter((k) => k.startsWith('lowsper-page-')));
  assert.equal((await pages()).length, 1);
  // La page, elle, est déjà gardée : elle s'ouvre serveur éteint
  up = false;
  await page.reload();
  await page.waitForSelector('#view-setup:not([hidden])');
  assert.ok(await noOverflow(page));
  up = true;
  assert.deepEqual(errors, []);
  corrupt = false;
  await context.close();
});

await test('fichier de la page d’une autre version : jamais gardé, puis rattrapé', async () => {
  corrupt = true;
  stale = '/telephone/telephone.css';
  const { context, page } = await open();
  const pages = () => page.evaluate(async () => (await caches.keys()).filter((k) => k.startsWith('lowsper-page-')));
  await page.click('#setup');
  await page.waitForSelector('#notice:not([hidden])', { timeout: 120000 });
  assert.deepEqual(await pages(), []);
  stale = '';
  await page.click('#setup');
  await page.waitForFunction(() => document.getElementById('setup').disabled);
  await page.waitForSelector('#setup:enabled', { timeout: 120000 });
  assert.equal((await pages()).length, 1);
  corrupt = false;
  await context.close();
});

await test('iPhone : page ouverte dans Safari, l’écran d’accueil d’abord', async () => {
  const { context, page } = await open();
  await page.waitForSelector('#view-setup:not([hidden])');
  assert.equal(await page.isHidden('#ios-first'), true); // Android
  await context.addInitScript(() => Object.defineProperty(navigator, 'standalone', { value: false }));
  await page.reload();
  await page.waitForSelector('#ios-first:not([hidden])');
  await context.close();
});

await test('navigateur en anglais : aucun texte français', async () => {
  const { context, page, errors } = await open('en-US');
  await page.waitForSelector('#view-setup:not([hidden])');
  assert.match(await page.textContent('#setup'), /^Set up Lowsper/);
  const left = await page.evaluate(() => {
    const t = window.Lowsper.i18n.t;
    return [...document.querySelectorAll('[data-i18n]')]
      .filter((e) => e.textContent !== t(e.dataset.i18n, null, 'en'))
      .map((e) => e.dataset.i18n);
  });
  assert.deepEqual(left, []);
  assert.deepEqual(errors, []);
  await context.close();
});

if (e2e) {
  const { context, page, errors, foreign } = await open();
  await test('préparation complète, vitesse mesurée', async () => {
    await page.click('#setup');
    await page.waitForSelector('#engine[data-state="ready"]', { timeout: 120000 });
    await page.waitForFunction(() => /transcrite en \d+ s/.test(document.getElementById('speed').textContent));
    console.log('      ' + (await page.textContent('#speed')));
    assert.equal(await page.isHidden('#notice'), true);
    assert.ok(foreign.length >= 1 && foreign.every((u) => u.startsWith(hfBase)), foreign.join());
  });
  foreign.length = 0;
  up = false; // tout le reste se passe sans réseau
  hf.close();
  await page.reload();
  await page.waitForSelector('#engine[data-state="ready"]', { timeout: 60000 });
  await page.waitForSelector('#start:enabled');
  await shot(page, 'telephone-accueil');

  await test('réunion au micro : texte en direct, panne du moteur et coupure sans perte', async () => {
    await page.fill('#title', 'Point sécurité');
    await page.click('#options summary');
    await page.fill(
      '#glossary',
      'RSSI, DSI, COMEX, KPI, RGPD, PCA, SLA, ETP, MCO, POC, ROI, NIS 2, PSSI, SOC, EDR, VPN'
    );
    await page.click('#start');
    await page.waitForSelector('#view-rec:not([hidden])');
    await page.waitForFunction(() => window.__wake === 1);
    await page.evaluate(() => {
      const w = window.LowsperTel.worker;
      w.transcribe = () => Promise.reject(new Error('panne simulée'));
    });
    await page.waitForFunction(() => document.querySelectorAll('#live p b').length > 0, null, { timeout: 40000 });
    await page.waitForTimeout(18000);
    assert.ok(await noOverflow(page));
    await shot(page, 'telephone-reunion');
    const cuts = () =>
      page.evaluate(() => (window.LowsperTel.transcript.meta.cuts || []).map((c) => Math.round(c.seconds)));
    // Son arrêté par le téléphone, page toujours à l'écran : reprise sans aucun geste
    await page.evaluate(() => window.LowsperTel.capture.ctx.suspend());
    await page.waitForFunction(() => window.LowsperTel.capture.ctx.state === 'running', null, { timeout: 8000 });
    await page.waitForTimeout(3000);
    // Micro fermé par le téléphone : rouvert, et le temps perdu est compté
    await page.evaluate(() => {
      window.LowsperTel.resumedAt = Date.now() + 2000;
      window.LowsperTel.mic.getTracks().forEach((t) => t.stop());
    });
    await page.waitForFunction(() => window.LowsperTel.mic.getAudioTracks()[0].readyState === 'live', null, {
      timeout: 12000,
    });
    await page.waitForTimeout(1500);
    const closed = await cuts();
    assert.ok(closed.length === 1 || closed.length === 2, 'coupures : ' + closed); // l'arrêt du son, s'il a duré 2 s, et le micro
    const last = closed[closed.length - 1];
    assert.ok(last >= 3 && last <= 8, 'coupures : ' + closed);
    assert.match(await page.textContent('#notice'), /Le micro a été coupé environ \d s/);
    // Micro rendu muet par un appel
    await page.evaluate(() => {
      const t = window.LowsperTel.mic.getAudioTracks()[0];
      Object.defineProperty(t, 'muted', { value: true, configurable: true });
      t.dispatchEvent(new Event('mute'));
    });
    await page.waitForTimeout(4000);
    assert.match(await page.textContent('#rec-state'), /^Micro coupé/);
    await page.evaluate(() => delete window.LowsperTel.mic.getAudioTracks()[0].muted);
    await page.waitForTimeout(500);
    assert.match(await page.textContent('#rec-state'), /^Enregistrement en cours/);
    assert.equal((await cuts()).length, closed.length + 1);
    await page.click('#pause');
    await page.waitForTimeout(1500);
    await page.click('#pause');
    await page.waitForTimeout(12000);
    const kept = await page.evaluate(() => window.LowsperTel.capture.recorders.others.parts.length);
    assert.ok(kept < 120, `son gardé en mémoire : ${kept} morceaux`);
    await page.click('#stop');
    await page.waitForSelector('#view-done:not([hidden])', { timeout: 60000 });
    const t = await page.evaluate(() => ({
      md: window.LowsperTel.transcript.toMarkdown(),
      gaps: window.LowsperTel.transcript.meta.gaps || [],
    }));
    assert.deepEqual(t.gaps, [], 'passage perdu après la panne');
    assert.match(t.md, /conformité/);
    assert.match(t.md, /SLA/);
    assert.match(t.md, /\*\*Coupure\*\* : micro coupé \d s/);
    assert.match(t.md, /Enregistrement en pause/);
    assert.match(t.md, /micro du téléphone/);
    assert.ok(!/« Vous »|vous compris/.test(t.md), 'pas de « Vous » : un seul micro pour tous');
    assert.match(t.md, /\*\*Langue\*\* : français/);
  });

  await test('fin : voix nommée, compte rendu, partage ; note gardée tant qu’elle n’est pas sortie', async () => {
    await page.fill('#voices input', 'Camille');
    await page.press('#voices input', 'Tab');
    assert.match(await page.textContent('#done-lines'), /Camille/);
    assert.ok((await page.$$('#summary p b')).length > 0, 'compte rendu vide');
    assert.ok(await noOverflow(page));
    await shot(page, 'telephone-fin');
    // Fermeture avant le partage : la réunion est proposée au retour
    await page.reload();
    await page.waitForSelector('#recover:not([hidden])');
    assert.match(await page.textContent('#recover-text'), /Point sécurité/);
    await page.click('#recover-open');
    assert.match(await page.textContent('#done-lines'), /Camille/);
    // Téléchargée seulement : le navigateur ne dit pas si le fichier est arrivé, la réunion reste proposée
    await Promise.all([page.waitForEvent('download'), page.click('#download')]);
    assert.match(await page.textContent('#done-status'), /vérifiez/);
    await page.reload();
    await page.waitForSelector('#recover:not([hidden])');
    await page.click('#recover-open');
    await page.click('#share');
    await page.waitForFunction(() => window.__shared);
    const shared = await page.evaluate(() => window.__shared);
    assert.match(shared.name, /^reunion_.*point-securite\.txt$/);
    assert.match(shared.text, /Camille/);
    const [d] = await Promise.all([page.waitForEvent('download'), page.click('#download')]);
    assert.match(d.suggestedFilename(), /\.md$/);
    await page.click('#again');
    await page.reload();
    await page.waitForSelector('#start:enabled', { timeout: 60000 });
    assert.equal(await page.isHidden('#recover'), true);
  });

  await test('moteur en panne : son gardé et rattrapé à la fin ; écran rallumé ; « Arrêter là »', async () => {
    const begin = async () => {
      await page.click('#start');
      await page.waitForSelector('#view-rec:not([hidden])');
    };
    const broken = () =>
      page.evaluate(() => {
        window.__create = window.__create || window.Lowsper.createTranscriber;
        const bad = { ready: Promise.resolve(), transcribe: () => Promise.reject(new Error('panne')), dispose() {} };
        window.Lowsper.createTranscriber = () => bad;
        window.LowsperTel.worker = bad;
      });
    const repaired = () =>
      page.evaluate(() => {
        window.Lowsper.createTranscriber = window.__create;
        window.LowsperTel.worker = window.__create(window.LowsperTel.assets);
      });
    const gaps = () => page.evaluate(() => (window.LowsperTel.transcript.meta.gaps || []).length);
    await begin();
    await broken();
    await page.waitForFunction(() => window.LowsperTel.failed.length > 0, null, { timeout: 40000 });
    assert.match(await page.textContent('#notice'), /Son gardé/);
    await repaired();
    // Fin de réunion : l'écran, éteint puis rallumé, est de nouveau gardé allumé
    await page.evaluate(() => {
      window.__asked = window.__wake;
      const w = window.LowsperTel.worker;
      const run = w.transcribe.bind(w);
      w.transcribe = async (...a) => (await new Promise((ok) => setTimeout(ok, 3000)), run(...a));
    });
    await page.click('#stop');
    await page.waitForSelector('#view-work:not([hidden])');
    await page.evaluate(() => {
      window.__lock.released = true;
      document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.waitForFunction(() => window.__wake > window.__asked);
    await page.waitForFunction(() => /de parole à transcrire/.test(document.getElementById('work-text').textContent));
    await page.waitForSelector('#view-done:not([hidden])', { timeout: 60000 });
    assert.equal(await gaps(), 0);
    assert.ok(await page.evaluate(() => window.LowsperTel.transcript.lines.length > 0));
    await page.click('#again');

    // Téléphone trop lent : le texte obtenu est gardé, le reste est signalé manquant
    await begin();
    await page.evaluate(() => {
      const w = window.LowsperTel.worker;
      window.__run = w.transcribe;
      w.transcribe = () => new Promise((ok) => (window.__free = () => ok({ chunks: [], text: '', language: 'fr' })));
    });
    await page.waitForFunction(() => window.LowsperTel.queue.length > 0, null, { timeout: 50000 });
    await page.click('#stop');
    await page.click('#work-cancel:visible');
    await page.evaluate(() => {
      window.LowsperTel.worker.transcribe = window.__run;
      window.__free();
    });
    await page.waitForSelector('#view-done:not([hidden])', { timeout: 10000 });
    assert.ok((await gaps()) > 0);
    assert.match(await page.textContent('#done-info'), /n'ont pas été transcrites/);
    await page.click('#again');
  });

  await test('enregistrement du dictaphone : transcrit, voix distinguées', async () => {
    await page.setInputFiles('#file', join(here, 'fixtures', 'import', 'extrait.webm'));
    await page.waitForSelector('#view-done:not([hidden])', { timeout: 120000 });
    const md = await page.evaluate(() => window.LowsperTel.transcript.toMarkdown());
    assert.match(md, /fichier « extrait\.webm »/);
    assert.match(md, /centre de service/i);
    assert.match(md, /toute la parole détectée a été transcrite/);
    await page.click('#again');
  });

  await test('fichier illisible : message clair ; annulation : retour à l’accueil', async () => {
    await page.setInputFiles('#file', { name: 'faux.mp3', mimeType: 'audio/mpeg', buffer: Buffer.alloc(5000, 65) });
    await page.waitForSelector('#notice:not([hidden])');
    assert.match(await page.textContent('#notice'), /faux\.mp3/);
    await page.setInputFiles('#file', join(here, 'corpus', 'hebdo-others.wav'));
    await page.waitForSelector('#work-cancel:visible');
    await page.waitForTimeout(3000);
    await page.click('#work-cancel');
    await page.waitForSelector('#view-idle:not([hidden])');
    await page.waitForFunction(() => !window.LowsperTel.busy && !window.LowsperTel.queue.length, null, {
      timeout: 60000,
    });
    await page.reload(); // le passage en cours au moment d'annuler n'a rien écrit
    await page.waitForSelector('#start:enabled', { timeout: 60000 });
    assert.equal(await page.isHidden('#recover'), true);
  });

  await test('stockage du navigateur plein : dit à l’écran', async () => {
    await page.evaluate(() => {
      Storage.prototype.setItem = () => {
        throw new DOMException('plein', 'QuotaExceededError');
      };
    });
    await page.setInputFiles('#file', join(here, 'fixtures', 'import', 'extrait.webm'));
    await page.waitForSelector('#view-done:not([hidden])', { timeout: 120000 });
    assert.match(await page.textContent('#notice'), /Mémoire du navigateur pleine/);
  });

  await test('modèle plus récent, sans réseau : l’ancien sert encore', async () => {
    await page.evaluate(async () => {
      const cache = await caches.open('lowsper-modele');
      const [key] = await cache.keys();
      await cache.put(key.url.replace(/[0-9a-f]{40}/, 'ancienne'), await cache.match(key));
      await cache.delete(key);
    });
    await page.reload();
    await page.waitForSelector('#view-setup:not([hidden])');
    await page.click('#setup-later');
    await page.waitForSelector('#start:enabled', { timeout: 60000 });
  });

  await test('aucune requête vers un autre site, aucune erreur de page', () => {
    assert.deepEqual(foreign, []);
    assert.deepEqual(errors, []);
  });
  await context.close();
}

await browser.close();
hf.close();
site.close();
site.closeAllConnections();
if (failed) {
  console.log(`\n${failed} test(s) en échec`);
  process.exit(1);
}
console.log('\nPage téléphone conforme.');
