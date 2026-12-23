// Captures de la documentation, sur la démonstration fictive : node scripts/captures.mjs
// Écrit docs/images/hub/. Rien n'est capturé à la main, aucune donnée réelle.
import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { aller, navigateur, page, premierCompte, serveur } from '../tests/e2e/outils.mjs';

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
  await aller(bureau, 'valider');
  await photo(bureau, 'a-valider');
  await aller(bureau, 'savoir');
  await bureau.getByRole('searchbox').fill('Combien coûte la garantie par vélo ?');
  await bureau.getByRole('button', { name: 'Poser la question' }).click();
  await bureau.locator('#vue ul.liste a').first().waitFor();
  await photo(bureau, 'question');
  await aller(bureau, 'suivi');
  await photo(bureau, 'suivi');
  await aller(bureau, 'admin/indicateurs');
  await photo(bureau, 'indicateurs');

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
