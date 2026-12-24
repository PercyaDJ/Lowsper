// Playwright vient de tools/ : une seule version de l'outil dans le dépôt. Rien de tout cela n'est livré.
import { createRequire } from 'node:module';

const playwright = createRequire(new URL('../../tools/package.json', import.meta.url))('playwright-core');

export const NAVIGATEUR = process.env.NAVIGATEUR || 'chromium';
export const lancer = (options = {}) =>
  playwright[NAVIGATEUR].launch({ executablePath: process.env.CHROMIUM_PATH || undefined, ...options });
