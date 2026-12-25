// Captures de la documentation, sur la démonstration fictive : node scripts/captures.mjs
// Écrit docs/images/hub/. Rien n'est capturé à la main, aucune donnée réelle.
import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { aller, navigateur, page, premierCompte, serveur } from '../tests/e2e/outils.mjs';

const VOIX = `---
titre: "Point vitrine (fictif)"
---

# Point vitrine (fictif)

**[00:00:01] Intervenant 1 :** On garde la vitrine d'hiver jusqu'à fin janvier, c'est décidé.

**[00:00:08] Intervenant 2 :** Je m'occupe du devis de l'éclairage pour vendredi.

**[00:00:15] Intervenant 1 :** Est-ce qu'on prévoit une affiche pour les vélos cargo ?
`;
const CIBLE = fileURLToPath(new URL('../../docs/images/hub/', import.meta.url));
mkdirSync(CIBLE, { recursive: true });
const s = await serveur();
const nav = await navigateur();
const commun = { locale: 'fr-FR', deviceScaleFactor: 2, colorScheme: 'light', reducedMotion: 'reduce' };
const photo = async (p, nom) => {
  await p.waitForTimeout(300);
  await p.screenshot({ path: `${CIBLE}${nom}.png` });
  console.log(`${nom}.png`);
};
try {
  const bureau = await page(nav, { ...commun, viewport: { width: 1280, height: 800 } });
  await premierCompte(bureau, s.jeton);
  await bureau.getByRole('heading', { name: 'Créer un espace' }).waitFor();
  await s.demo();
  await bureau.reload();
  await aller(bureau, '');
  await photo(bureau, 'accueil');
  await bureau.getByRole('link', { name: /Comité mensuel/ }).click();
  await bureau.getByRole('region', { name: 'Peut-être oublié' }).waitFor();
  await photo(bureau, 'relecture');
  await aller(bureau, 'preparer');
  await bureau.getByRole('heading', { name: /Promis, en retard/ }).waitFor();
  await photo(bureau, 'preparer');
  await aller(bureau, 'valider');
  await photo(bureau, 'a-valider');
  await aller(bureau, 'savoir');
  await bureau.getByRole('searchbox').fill('Combien coûte la garantie par vélo ?');
  await bureau.getByRole('button', { name: 'Chercher' }).click();
  await bureau.locator('#vue ul.liste a').first().waitFor();
  await photo(bureau, 'question');
  await aller(bureau, 'suivi');
  await photo(bureau, 'suivi');
  await aller(bureau, 'admin/indicateurs');
  await photo(bureau, 'indicateurs');

  // Une réunion dont les voix ne sont pas encore nommées
  await aller(bureau, '');
  await bureau.locator('#fichier').setInputFiles({ name: '2026-10-20 vitrine.md', mimeType: 'text/markdown', buffer: Buffer.from(VOIX) }); // prettier-ignore
  await bureau.getByRole('link', { name: /Point vitrine/ }).click();
  await bureau.locator('span', { hasText: 'Reçu par le serveur' }).waitFor({ state: 'hidden' });
  await bureau.getByRole('region', { name: 'Qui parle ?' }).screenshot({ path: `${CIBLE}qui-parle.png` });
  console.log('qui-parle.png');

  // Le même compte au téléphone
  const session = await bureau.context().storageState();
  const mobile = {
    ...commun,
    storageState: session,
    viewport: { width: 390, height: 780 },
    isMobile: true,
    hasTouch: true,
  };
  const tel = await page(nav, mobile);
  await tel.goto(bureau.url().split('#')[0]);
  await aller(tel, 'valider');
  await photo(tel, 'telephone-a-valider');
  await aller(tel, 'enregistrer');
  await photo(tel, 'telephone-enregistrer');
  const nuit = await page(nav, { ...mobile, colorScheme: 'dark', locale: 'en-GB' });
  await nuit.goto(bureau.url().split('#')[0]);
  await aller(nuit, 'valider');
  await photo(nuit, 'telephone-sombre-anglais');
} finally {
  await nav.close();
  s.fermer();
}
