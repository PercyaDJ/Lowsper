// Parcours à l'ordinateur, en anglais, au clavier et en thème sombre : fichier, droits, lecture seule, piège HTML.
import {
  aller,
  BASE,
  bilan,
  ecran,
  locaux,
  MOT,
  navigateur,
  NAVIGATEUR,
  page,
  premierCompte,
  serveur,
  texteAffiche,
  verifier,
} from './outils.mjs';

const VOIX = `---
titre: "Point voix"
---

# Point voix

**[00:00:01] Intervenant 1 :** On valide la nouvelle vitrine, c'est décidé.

**[00:00:08] Intervenant 2 :** Je m'occupe du devis pour vendredi.

**[00:00:15] Intervenant 3 :** Très bien, on en reparle lundi matin.
`;
const NOTE = `# Budget review

- **Date** : 2026-10-05

## Transcript

**[00:00:05] Ana :** We decided to keep the current supplier for one more year.
**[00:00:15] Ben :** I will send the new budget to Ana by October 12.
**[00:00:25] Ana :** <img src=x onerror="document.title='pirate'"> The risk is that prices go up in January.
**[00:00:35] Ben :** Should we ask for a second quote?
`;

const s = await serveur();
const nav = await navigateur();
let code = 1;
try {
  const p = await page(nav, { locale: 'en-US', colorScheme: 'dark', viewport: { width: 1280, height: 800 } });
  await premierCompte(p, s.jeton, true);
  await p.getByRole('heading', { name: 'Create a space' }).waitFor();
  verifier('langue du navigateur suivie', (await p.locator('html').getAttribute('lang')) === 'en');
  for (const nom of ['Finance', 'Workshop']) {
    const avant = await p.getByText('1 person').count();
    await p.getByLabel('Name', { exact: true }).last().fill(nom);
    await p.getByLabel('Language of documents').last().selectOption('en');
    await p.getByRole('button', { name: 'Create', exact: true }).click();
    await p.waitForFunction((n) => (document.body.innerText.match(/1 person/g) || []).length > n, avant);
  }
  await ecran(p, 'espaces, sombre');

  // Une personne en lecture seule, invitée par un lien à usage unique
  await aller(p, 'admin/personnes');
  await p.getByLabel('Name', { exact: true }).fill('Lee Fictif');
  await p.getByLabel('Username').fill('lee');
  await p.getByRole('button', { name: 'Create and get the link' }).click();
  const lien = await p.getByRole('dialog').getByRole('textbox').inputValue();
  verifier("lien d'activation montré une fois", /activation\?jeton=/.test(lien), lien.replace(/jeton=.*/, 'jeton=…'));
  await p.getByRole('dialog').getByRole('button').last().click();
  const eid = await p.locator('select.espaces').evaluate((e) => [...e.options].find((o) => o.text === 'Finance').value);
  const donne = await p.evaluate(async (e) => {
    const x = await (await fetch('/api/session')).json();
    const m = await (await fetch(`/api/espaces/${e}/membres`)).json();
    const lee = m.annuaire.find((u) => u.nom === 'Lee Fictif');
    return (
      await fetch(`/api/espaces/${e}/membres/${lee.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'X-CSRF': x.csrf },
        body: '{"role":"lecteur"}',
      })
    ).status;
  }, eid);
  verifier('droit de lecture donné', donne < 300, String(donne));

  // Dépôt d'une note contenant du HTML piégé
  await p.locator('select.espaces').selectOption({ label: 'Finance' });
  // Changer d'espace ramène déjà à l'accueil : y retourner en même temps fait échouer WebKit
  await p.waitForFunction(() => location.hash === '#/' && document.querySelector('#fichier'));
  await p
    .locator('#fichier')
    .setInputFiles({ name: '2026-10-05 budget.md', mimeType: 'text/markdown', buffer: Buffer.from(NOTE) });
  await p.getByText(/to review$/).first().waitFor({ timeout: 40000 }); // prettier-ignore
  await ecran(p, 'accueil, sombre');
  verifier('fichier effacé du navigateur après envoi', (await locaux(p)) === 0);

  await p
    .locator('#fichier')
    .setInputFiles({ name: 'liste de courses.md', mimeType: 'text/markdown', buffer: Buffer.from('- pain\n- lait\n') });
  await p.getByText('No speech found in this note.').waitFor();
  verifier('note sans réplique : refus expliqué, fichier gardé', (await locaux(p)) === 2);
  await p.getByRole('button', { name: 'Discard' }).click();
  await p.getByRole('dialog').getByRole('button', { name: 'Discard' }).click();
  await p.getByText('No speech found in this note.').waitFor({ state: 'detached' });
  verifier('abandon confirmé : fichier effacé', (await locaux(p)) === 0);

  // Tout au clavier
  await aller(p, 'valider');
  await p.getByText('What was said').waitFor();
  verifier('liste et détail côte à côte', await p.locator('ol.file').isVisible());
  await ecran(p, 'à valider, sombre');
  await p.locator('ol.file button').first().focus();
  await p.keyboard.press('ArrowDown');
  await p.locator('ol.file button').first().press('Enter');
  await p.waitForFunction(() => document.activeElement?.classList.contains('detail'));
  const n = await p.locator('ol.file li').count();
  await p.keyboard.press('v');
  await p.waitForFunction((k) => document.querySelectorAll('ol.file li').length < k, n);
  verifier('touche V : validé', true);
  await p.keyboard.press('r');
  await p.getByRole('dialog').waitFor();
  await p.keyboard.press('Escape');
  await p.getByRole('dialog').waitFor({ state: 'hidden' });
  verifier('touche R puis Échap : rien de décidé', (await p.locator('ol.file li').count()) >= n - 1);
  await p.keyboard.press('m');
  await p.waitForFunction(() => /TEXTAREA|INPUT/.test(document.activeElement?.tagName));
  await p.keyboard.type('v');
  verifier(
    'une lettre tapée dans un champ ne décide rien',
    await p.getByRole('button', { name: 'Save and approve' }).isVisible()
  );
  await p.getByRole('button', { name: 'Cancel' }).click();

  // Réseau lent : M tapé avant l'arrivée de la proposition suivante n'ouvre pas un formulaire qu'elle effacerait
  await p.waitForFunction(() => document.activeElement?.classList.contains('detail'));
  await p.route(/\/api\/propositions\/[0-9a-f]+$/, async (r) => {
    await new Promise((ok) => setTimeout(ok, 1500));
    await r.continue();
  });
  await p.keyboard.press('ArrowRight');
  await p.keyboard.press('m');
  await p.waitForFunction(() => /TEXTAREA|INPUT/.test(document.activeElement?.tagName));
  await p.keyboard.type('zzz');
  await p.waitForTimeout(2500);
  verifier(
    'réseau lent : le texte en cours de frappe reste',
    await p.evaluate(() => /TEXTAREA|INPUT/.test(document.activeElement?.tagName) && document.activeElement.value.includes('zzz')) // prettier-ignore
  );
  await p.unroute(/\/api\/propositions\/[0-9a-f]+$/);
  await p.getByRole('button', { name: 'Cancel' }).click();

  await aller(p, '');
  await p.getByRole('link', { name: /Budget review/ }).click();
  await p.getByText(/<img src=x/).first().waitFor(); // prettier-ignore
  verifier(
    'HTML d’une note affiché comme du texte',
    (await p.locator('main img').count()) === 0 && (await p.title()) !== 'pirate'
  );
  await ecran(p, 'réunion, sombre');

  // Changer de langue et de thème garde la page
  await p.getByRole('button', { name: 'Passer en français' }).click();
  await p.getByText('Texte de la réunion').waitFor();
  verifier('bascule en français sur place', (await p.locator('html').getAttribute('lang')) === 'fr');
  await p.getByRole('button', { name: /thème/ }).click(); // prettier-ignore
  await ecran(p, 'réunion, clair');

  // Voix sans nom : les nommer depuis la réunion, deux numéros pour une même personne
  await aller(p, '');
  await p.locator('#fichier').setInputFiles({ name: 'voix.md', mimeType: 'text/markdown', buffer: Buffer.from(VOIX) });
  await p.getByRole('link', { name: /Point voix/ }).click(); // prettier-ignore
  const carte = p.getByRole('region', { name: 'Qui parle ?' });
  await carte.waitFor();
  await ecran(p, 'réunion, voix à nommer');
  verifier('voix à nommer : une ligne par voix, avec une phrase', (await carte.getByRole('listitem').count()) === 3);
  for (const n of [1, 3]) {
    await carte.getByRole('button', { name: `Nommer Intervenant ${n}` }).click();
    await p.getByRole('dialog').getByRole('textbox').fill('Soline');
    await p.keyboard.press('Enter');
    await carte.getByRole('button', { name: `Nommer Intervenant ${n}` }).waitFor({ state: 'detached' });
  }
  verifier(
    'deux voix réunies sous le même nom, la dernière reste à nommer',
    (await p.getByRole('button', { name: 'Soline', exact: true }).count()) >= 2 &&
      (await carte.getByRole('listitem').count()) === 1
  );

  // Autre personne : lecture seule, un seul espace
  const q = await page(nav, { locale: 'en-US', viewport: { width: 1280, height: 800 } });
  await q.goto(lien);
  await q.getByLabel('Password').fill(MOT);
  await q.getByRole('button', { name: /Activate|Create|Save|Set/ }).click(); // prettier-ignore
  await q.getByLabel('Username').fill('lee');
  await q.getByLabel('Password').fill(MOT);
  await q.getByRole('button', { name: /Sign in|Log in/ }).click(); // prettier-ignore
  await q.getByText('Budget review').waitFor();
  verifier(
    'lecture seule : un seul espace visible',
    (await q.locator('select.espaces option').allInnerTexts()).join() === 'Finance'
  );
  verifier(
    'lecture seule : ni enregistrement ni dépôt',
    (await q.getByRole('link', { name: 'Record' }).count()) + (await q.locator('#fichier').count()) === 0
  );
  await aller(q, 'valider');
  await q.getByText('What was said').waitFor();
  verifier(
    'lecture seule : aucune décision possible',
    (await q.getByRole('button', { name: 'Approve' }).count()) === 0
  );
  await ecran(q, 'à valider, lecture seule');
  await aller(q, 'admin');
  verifier(
    'lecture seule : ni personnes ni journal',
    (await q.getByRole('link', { name: /^(People|Log)$/ }).count()) === 0
  );
  const session = await q.context().cookies(BASE);
  verifier(
    'cookie de session protégé',
    session.every((c) => c.httpOnly && c.secure && c.sameSite === 'Strict') && session.length === 1
  );

  for (const x of [p, q]) {
    verifier(
      'aucune erreur, aucun refus de la CSP',
      !x.releve.erreurs.length,
      x.releve.erreurs.slice(0, 3).join(' ; ')
    );
    verifier('aucune adresse extérieure', !x.releve.dehors.length, x.releve.dehors.slice(0, 3).join(' '));
  }
} catch (e) {
  verifier('parcours mené au bout', false, `${String(e).slice(0, 700)}\n${await texteAffiche(nav)}`);
} finally {
  code = bilan(`ordinateur, ${NAVIGATEUR}`);
  await nav.close();
  s.fermer();
}
process.exit(code);
