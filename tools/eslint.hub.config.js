// Lint du JavaScript de Lowsper Hub. Lancé par hub/scripts/verifier.sh, avec les outils de tools/.
import js from '@eslint/js';
import globals from 'globals';

export default [
  { ignores: ['hub/.venv/**', 'hub/tests/sortie/**'] },
  js.configs.recommended,
  {
    files: ['hub/web/**/*.js'],
    languageOptions: { ecmaVersion: 2024, sourceType: 'module', globals: { ...globals.browser } },
  },
  { files: ['hub/web/sw.js'], languageOptions: { sourceType: 'script', globals: { ...globals.serviceworker } } },
  {
    // Les parcours contiennent du code exécuté dans la page (page.evaluate)
    files: ['hub/scripts/*.mjs', 'hub/tests/**/*.mjs'],
    languageOptions: { ecmaVersion: 2024, sourceType: 'module', globals: { ...globals.node, ...globals.browser } },
  },
  { rules: { 'no-unused-vars': ['error', { args: 'none', caughtErrors: 'none' }] } },
];
