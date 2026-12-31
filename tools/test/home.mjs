// Accueil (lot R4, decision.md §27), dans la vraie page ouverte en file://, sur une copie du
// dossier Lowsper : un modèle est déclaré installé pour que l'accueil s'affiche, sans moteur.
//
// 1. Écran : un titre, « Nom », « Enregistrer la note dans », « Démarrer », le lien d'import ;
//    plus de bandeau jaune ni de « Comment ça marche », plus de champ « Personnes ».
// 2. Menu « Enregistrer la note dans » (composant commun) : coche, dossier en sous-titre,
//    « Nouvel emplacement… », clavier (flèches, Entrée, Échap), choix gardé après rechargement.
// 3. « Démarrer » : fenêtre « Avant de commencer » (trois étapes), Annuler, Continuer, et
//    « Ne plus afficher » ; Entrée dans le nom suit le même chemin.
// 4. « Nombre de personnes » dans les paramètres : gardé, vide par défaut (automatique).
// 5. Navigateur sans accès au dossier Lowsper : « Choisir le dossier Lowsper » proposé (§52).
// 6. Réunion interrompue rouverte sur l'écran de fin ; compte rendu relu sur place et copié (§69).
// Aucune erreur de page, aucune requête réseau.
//
// Usage : node test/home.mjs   (CHROMIUM_PATH si besoin ; aucun modèle requis)
import { chromium } from 'playwright-core';
import fs from 'node:fs';
import { cp, mkdir, rm } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import assert from 'node:assert/strict';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..');
const site = join(here, 'output', 'home-site');
await rm(site, { recursive: true, force: true });
await mkdir(join(site, 'app', 'models'), { recursive: true });
await cp(join(root, 'Lowsper.html'), join(site, 'Lowsper.html'));
for (const d of ['css', 'js']) await cp(join(root, 'app', d), join(site, 'app', d), { recursive: true });
await cp(join(root, 'app', 'manifest.js'), join(site, 'app', 'manifest.js'));
const url = pathToFileURL(join(site, 'Lowsper.html')).href;

let failed = 0;
async function test(name, fn) {
  try {
    await fn();
    console.log('OK    ' + name);
  } catch (e) {
    failed++;
    console.log('ÉCHEC ' + name + '\n      ' + e.message);
  }
}

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
// Un seul contexte : le stockage (profils, choix) survit aux rechargements, comme chez l'utilisateur
const context = await browser.newContext({ locale: 'fr-FR', viewport: { width: 900, height: 900 } });
const page = await context.newPage();
const errors = [];
const requests = [];
page.on('pageerror', (e) => errors.push(e.message));
page.on('request', (r) => {
  if (!/^(file|data|blob):/.test(r.url())) requests.push(r.url());
});
// Modèle déclaré installé : l'accueil s'affiche (le moteur, absent, ne démarre pas)
await page.addInitScript(() => (window.LOWSPER_INSTALLED = [{ id: 'whisper-small', label: 'Whisper small' }]));
// Démarrage simulé : on relève les demandes de partage d'écran sans en ouvrir
await page.addInitScript(() => {
  window.__shares = 0;
  navigator.mediaDevices.getDisplayMedia = async () => {
    window.__shares++;
    throw Object.assign(new Error('refus simulé'), { name: 'NotAllowedError' });
  };
  navigator.mediaDevices.getUserMedia = async () => {
    throw Object.assign(new Error('refus simulé'), { name: 'NotAllowedError' });
  };
});

async function load() {
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 120000 });
  await page.waitForSelector('#view-idle:not([hidden])');
  // Moteur absent : on le déclare prêt pour que « Démarrer » aille jusqu'au partage d'écran
  await page.waitForFunction(() => window.LowsperApp && window.LowsperApp.engineError);
  await page.evaluate(() => {
    window.LowsperApp.engineError = null;
    window.LowsperApp.engineReady = true;
    // Copie des réglages dans le dossier (à la fermeture des paramètres) : hors sujet ici, et elle
    // ouvrirait la fenêtre de choix du dossier
    window.Lowsper.Settings.save = async () => 'unchanged';
  });
}
await load();

await test('écran : titre, deux lignes, Démarrer, lien d’import ; bandeau et mode d’emploi retirés', async () => {
  assert.equal(await page.textContent('#view-idle h1'), 'Enregistrer une réunion');
  assert.equal(await page.getAttribute('#title', 'placeholder'), 'Facultatif');
  assert.equal(await page.textContent('#place-current'), 'Par défaut');
  assert.match(await page.textContent('#start'), /Démarrer/);
  assert.match(await page.textContent('#import-pick'), /Transcrire un fichier audio/);
  for (const sel of ['#consent', '#howto-idle', '#view-idle #people', '#profile'])
    assert.equal(await page.$(sel), null, sel + ' devrait avoir disparu');
  assert.equal((await page.textContent('#privacy-pill')).trim(), 'Reste sur ce PC');
});

await test('menu « Enregistrer la note dans » : coche, dossier, clavier, choix gardé', async () => {
  // Deux profils, dont un avec dossier (créés comme le ferait l'utilisateur dans les paramètres)
  await page.evaluate(() => {
    const N = window.Lowsper.Notes;
    const p = Object.assign(N.newProfile('Travail', N.list()), { folderName: 'Coffre-notes' });
    N.saveAll([...N.list(), p]);
  });
  await load();
  await page.focus('#place-btn');
  await page.keyboard.press('ArrowDown');
  assert.equal(await page.getAttribute('#place-btn', 'aria-expanded'), 'true');
  const items = await page.$$eval('#place-list [role="menuitemradio"]', (b) =>
    b.map((x) => ({ text: x.textContent, checked: x.getAttribute('aria-checked') }))
  );
  assert.deepEqual(items, [
    { text: '✓Par défautVos Téléchargements', checked: 'true' },
    { text: '✓TravailDossier « Coffre-notes »', checked: 'false' },
  ]);
  assert.equal(await page.textContent('#place-list [role="menuitem"]'), 'Nouvel emplacement…');
  // Le focus est sur le choix actuel ; flèche bas puis Entrée choisit « Travail »
  assert.equal(await page.evaluate(() => document.activeElement.textContent), '✓Par défautVos Téléchargements');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  assert.equal(await page.isHidden('#place-list'), true);
  assert.equal(await page.textContent('#place-current'), 'Travail');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'place-btn');
  // Échap referme sans changer
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Escape');
  assert.equal(await page.isHidden('#place-list'), true);
  // Gardé après rechargement
  await load();
  assert.equal(await page.textContent('#place-current'), 'Travail');
});

await test('réunion interrompue : rouverte sur l’écran de fin, compte rendu relu puis copié', async () => {
  await page.evaluate(() => {
    const L = window.Lowsper;
    const t = new L.Transcript({
      title: 'Point fictif',
      sources: ['me', 'others'],
      startedAt: Date.UTC(2026, 9, 5, 9),
    });
    t.addSegment(
      'others',
      { start: 5, end: 12, speech: 7 },
      {
        chunks: [{ from: 0, to: 7, text: 'Bon, on garde le tarif actuel. Prévoyez une bâche pour samedi.' }],
      }
    );
    t.addSegment(
      'me',
      { start: 20, end: 24, speech: 4 },
      {
        chunks: [{ from: 0, to: 4, text: 'Je relance le sponsor par écrit cette semaine.' }],
      }
    );
    // Parole simultanée au premier passage, restée en version rapide
    t.addSegment(
      'me',
      { start: 4, end: 13, speech: 9 },
      { chunks: [{ from: 0, to: 9, text: 'Oui, tout à fait.' }] },
      null,
      { draft: true }
    );
    t.save();
  });
  await load();
  const file = page.waitForEvent('download');
  await page.click('#recover-open');
  await page.waitForSelector('#view-done:not([hidden])');
  await file;
  const items = () => page.$$eval('#done-cr-list .cr-see', (b) => b.map((x) => x.firstChild.textContent));
  assert.deepEqual(await items(), ['Bon, on garde le tarif actuel.', 'Je relance le sponsor par écrit cette semaine.']);
  // Voir le passage, retirer, ajouter une phrase que les règles ont manquée
  await page.click('#done-cr-list li .cr-see');
  assert.match(await page.textContent('.done-line.cited'), /tarif actuel/);
  await page.click('#done-cr-list li:first-child .linkish');
  assert.deepEqual(await items(), ['Je relance le sponsor par écrit cette semaine.']);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'done-cr-title');
  // Un retrait par erreur se défait d'un clic
  await page.click('#cr-undo');
  assert.equal((await items()).length, 2);
  assert.equal(await page.isVisible('#cr-undo'), false);
  await page.click('#done-cr-list li:first-child .linkish');
  // Passage resté en version rapide : dit à l'écran et dans la note
  assert.match(await page.textContent('#drafts'), /1 passage est resté en version rapide/);
  assert.match(await page.evaluate(() => window.LowsperApp.finalMarkdown), /\*\*Version rapide\*\* : 1 passage/);
  await page.click('.done-line:has-text("tarif") .cr-add');
  await page.check('#cr-sentences label:nth-child(2) input');
  await page.click('#cr-form button[type="submit"]');
  assert.deepEqual(await items(), [
    'Prévoyez une bâche pour samedi.',
    'Je relance le sponsor par écrit cette semaine.',
  ]);
  // Copié sans Markdown ; la note porte la même relecture
  await page.evaluate(() => (navigator.clipboard.writeText = async (x) => void (window.__copied = x)));
  await page.click('#copy-cr');
  assert.equal(
    await page.evaluate(() => window.__copied),
    'Compte rendu : Point fictif, 5 octobre 2026\n\nActions\n- Participants : « Prévoyez une bâche pour samedi. »\n- Vous : « Je relance le sponsor par écrit cette semaine. »\n'
  );
  const note = await page.evaluate(() => window.LowsperApp.finalMarkdown);
  assert.match(note, /### Actions\n\n- \*\*\[00:00:05\] Participants :\*\* « Prévoyez une bâche/);
  assert.doesNotMatch(note, /### Décisions/);
  // Le fichier téléchargé n'a pas ces retouches : l'écran le dit, puis en propose une copie
  assert.equal(await page.textContent('#saved-title'), 'Retouches pas encore enregistrées');
  assert.match(await page.textContent('#export-info'), /ne contient pas vos dernières retouches/);
  const again = page.waitForEvent('download');
  await page.click('#export-copy');
  assert.match(fs.readFileSync(await (await again).path(), 'utf8'), /Prévoyez une bâche/);
  await page.waitForSelector('#export-copy', { state: 'hidden' });
  assert.equal(await page.textContent('#saved-title'), 'Note enregistrée');
  // Rechargée depuis l'écran de fin, sans passer par « Nouvelle réunion »
  await load();
  assert.equal(await page.isHidden('#recover'), true, 'déjà enregistrée : plus proposée');
});

// Une réunion courte, telle que la laisse le navigateur (meta : ce qui change d'un cas à l'autre)
const leave = (meta) =>
  page.evaluate((extra) => {
    const L = window.Lowsper;
    const startedAt = Date.UTC(2026, 9, 6, 9);
    const t = new L.Transcript({ title: 'Point fictif', sources: ['me', 'others'], startedAt, ...extra });
    const say = (source, start, text) =>
      t.addSegment(source, { start, end: start + 5, speech: 5 }, { chunks: [{ from: 0, to: 5, text }] });
    say('others', 5, 'Bon, on garde le tarif actuel.');
    for (const l of t.lines) l.voice = 1;
    say('me', 3000, 'Je relance le sponsor par écrit cette semaine.');
    t.save();
  }, meta);

await test('navigateur fermé pendant la finalisation : la réunion est proposée, l’écran dit que la fin manque', async () => {
  await leave({ endedAt: Date.UTC(2026, 9, 6, 10) });
  await load();
  assert.equal(await page.isHidden('#recover'), true, 'réunion terminée d’une ancienne version : déjà enregistrée');
  await leave({ endedAt: Date.UTC(2026, 9, 6, 10), unsaved: true });
  await load();
  const file = page.waitForEvent('download');
  await page.click('#recover-open');
  await file;
  await page.waitForSelector('#view-done:not([hidden])');
  assert.match(await page.textContent('#done-info'), /60 min de réunion.*la fin peut manquer/);
  assert.match(await page.textContent('#done-sub'), /60 minutes · 2 personnes/);
  await page.waitForFunction(() => !window.LowsperApp.transcript.meta.unsaved);
  await load();
  assert.equal(await page.isHidden('#recover'), true);
});

await test('import interrompu : durée réelle et conseil de relancer le fichier', async () => {
  await leave({ file: { name: 'dictaphone.mp3', size: 1, duration: 0 }, sources: ['others'] });
  await load();
  const file = page.waitForEvent('download');
  await page.click('#recover-open');
  const note = fs.readFileSync(await (await file).path(), 'utf8');
  assert.match(note, /Durée\*\* : 50 min/);
  assert.match(await page.textContent('#done-info'), /Import interrompu à 00:50:05 : relancez/);
});

await test('dossier de notes : retouche refusée signalée, jamais annoncée comme enregistrée', async () => {
  await page.evaluate(() => {
    const N = window.Lowsper.Notes;
    window.__access = N.access;
    N.access = async () => ({ state: 'accorde', kind: 'dossier', dir: {} });
    window.__written = [];
    N.writeNote = async (dir, name, content) => {
      if (window.__refuse) throw new Error('disque plein');
      window.__written.push(content);
      return name;
    };
    Object.assign(window.LowsperApp.transcript.export, { where: 'dossier', folder: 'Notes', stale: false });
  });
  const leaving = () =>
    page.evaluate(() => {
      const e = new Event('beforeunload', { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    });
  assert.equal(await leaving(), false);
  await page.click('#done-cr-list li:first-child .linkish');
  assert.equal(await leaving(), true, 'écriture encore en attente');
  await page.waitForFunction(() => window.__written.length === 1);
  await page.waitForFunction(() => !window.LowsperApp.transcript.export.stale);
  assert.equal(await page.textContent('#saved-title'), 'Note enregistrée');
  await page.evaluate(() => (window.__refuse = true));
  await page.click('#cr-undo');
  await page.waitForFunction(() => /disque plein/.test(document.getElementById('export-info').textContent));
  assert.equal(await page.textContent('#saved-title'), 'Retouches pas encore enregistrées');
  assert.doesNotMatch(await page.textContent('#export-info'), /Vos modifications y sont ajoutées/);
  assert.equal(await leaving(), true);
  // « Enregistrer une copie » : la version à jour, et plus rien à signaler
  const copy = page.waitForEvent('download');
  await page.click('#export-copy');
  await copy;
  await page.waitForFunction(() => document.getElementById('saved-title').textContent === 'Note enregistrée');
  await page.click('#done-cr-list li:first-child .linkish');
  assert.equal(await page.textContent('#saved-title'), 'Retouches pas encore enregistrées');
  const again = page.waitForEvent('download');
  await page.evaluate(() => document.getElementById('download').click());
  await again;
  assert.equal(await page.textContent('#saved-title'), 'Note enregistrée');
  assert.equal(await leaving(), false);
});

await test('nouvelle version sans modèle : la réunion interrompue se relit, puis retour à l’installation', async () => {
  await leave({});
  const bare = await context.newPage();
  bare.on('pageerror', (e) => errors.push(e.message));
  await bare.goto(url);
  await bare.waitForSelector('#view-install:not([hidden])');
  const file = bare.waitForEvent('download');
  await bare.click('#recover-open');
  await file;
  await bare.waitForSelector('#view-done:not([hidden])');
  await bare.click('#again');
  await bare.waitForSelector('#view-install:not([hidden])');
  assert.equal(await bare.isHidden('#view-idle'), true);
  await bare.close();
  await load();
});

await test('« Nouvel emplacement… » : un nouvel emplacement, sa page ouverte dans les paramètres', async () => {
  await page.click('#place-btn');
  await page.click('#place-list [role="menuitem"]');
  await page.waitForSelector('#settings[open]');
  assert.equal(await page.isVisible('#page-place'), true);
  assert.equal(await page.inputValue('#prof-name'), 'Nouvel emplacement');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'prof-name');
  assert.equal(await page.evaluate(() => window.Lowsper.Notes.list().length), 3);
  // Échap : retour à l'onglet « Notes et compte rendu », puis fermeture
  await page.keyboard.press('Escape');
  assert.equal(await page.isVisible('#tp-notes'), true);
  await page.click('#settings-close');
});

await test('« Démarrer » : fenêtre « Avant de commencer », Annuler puis Continuer', async () => {
  await page.click('#start');
  await page.waitForSelector('#before[open]');
  const steps = await page.$$eval('#before .steps strong', (s) => s.map((x) => x.textContent));
  assert.deepEqual(steps, [
    'Prévenez les autres participants',
    "Choisissez l'écran de la réunion",
    'Autorisez le micro',
  ]);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'before-continue');
  await page.click('#before-cancel');
  assert.equal(await page.isHidden('#before'), true);
  assert.equal(await page.evaluate(() => window.__shares), 0, 'Annuler ne démarre rien');
  // Entrée dans le nom : même chemin ; Échap ferme la fenêtre
  await page.focus('#title');
  await page.keyboard.press('Enter');
  await page.waitForSelector('#before[open]');
  await page.keyboard.press('Escape');
  assert.equal(await page.isHidden('#before'), true);
  // Continuer : le partage d'écran est demandé (refusé ici)
  await page.click('#start');
  await page.click('#before-continue');
  await page.waitForFunction(() => window.__shares === 1);
  assert.equal(await page.isHidden('#before'), true);
});

await test('« Ne plus afficher » : la fenêtre ne revient plus, sauf si on la remet', async () => {
  await page.click('#start');
  await page.check('#before-skip');
  await page.click('#before-continue');
  await page.waitForFunction(() => window.__shares === 2);
  assert.equal(await page.evaluate(() => localStorage.getItem('lowsper.opt.skipBefore')), '1');
  await page.click('#start');
  await page.waitForFunction(() => window.__shares === 3);
  assert.equal(await page.isHidden('#before'), true);
  // Paramètres : l'interrupteur la remet
  await page.click('#settings-open');
  assert.equal(await page.isChecked('#show-before'), false);
  await page.click('label:has(#show-before)');
  await page.click('#settings-close');
  await page.click('#start');
  await page.waitForSelector('#before[open]');
  await page.click('#before-cancel');
});

await test('« Nombre de personnes » dans les paramètres : automatique par défaut, gardé', async () => {
  await page.click('#settings-open');
  assert.equal(await page.textContent('#v-people'), 'Automatique');
  await page.click('[data-open="people"]');
  assert.equal(await page.inputValue('#people'), '');
  assert.equal(await page.getAttribute('#people', 'placeholder'), 'Automatique');
  assert.match(await page.textContent('#people-help'), /plafond/);
  await page.fill('#people', '6');
  await page.click('#page-people [data-back]');
  assert.equal(await page.textContent('#v-people'), '6');
  await page.click('#settings-close');
  await load();
  assert.equal(await page.inputValue('#people'), '6');
  assert.equal(await page.evaluate(() => localStorage.getItem('lowsper.opt.people')), '6');
});

await test('nouveau navigateur sans accès au dossier Lowsper : un clic proposé, une fois (§52)', async () => {
  // Emplacement « Par défaut » (dossier Lowsper/Notes/...), comme au premier lancement
  await page.evaluate(() => localStorage.removeItem('lowsper.profile'));
  await load();
  await page.waitForSelector('#profile-access:not([hidden])');
  assert.match(await page.textContent('#profile-access-text'), /pas encore accès au dossier Lowsper/);
  assert.equal(await page.textContent('#profile-allow'), 'Choisir le dossier Lowsper');
  assert.equal(await page.isVisible('#profile-allow'), true);
  // Navigateur qui ne sait pas écrire dans un dossier (Brave par défaut, Firefox) : le dire, sans bouton
  const other = await context.newPage();
  await other.addInitScript(() => {
    window.LOWSPER_INSTALLED = [{ id: 'whisper-small', label: 'Whisper small' }];
    delete window.showDirectoryPicker;
  });
  await other.goto(url);
  await other.waitForSelector('#profile-access:not([hidden])');
  assert.match(await other.textContent('#profile-access-text'), /Téléchargements/);
  assert.equal(await other.isVisible('#profile-allow'), false);
  await other.close();
});

await test('aucune erreur de page, aucune requête réseau', async () => {
  assert.deepEqual(errors, []);
  assert.deepEqual(requests, []);
});

await browser.close();
if (failed) {
  console.log(`\n${failed} test(s) en échec`);
  process.exit(1);
}
console.log('\nAccueil conforme.');
