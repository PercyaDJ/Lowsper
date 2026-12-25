// Juste après, puis dans la durée : trier d'un geste, corriger, ajouter un oubli, relier deux réunions, préparer la suite.
import {
  aller,
  bilan,
  ecran,
  navigateur,
  NAVIGATEUR,
  page,
  premierCompte,
  serveur,
  texteAffiche,
  verifier,
} from './outils.mjs';

const VTT = `WEBVTT

00:00:01.000 --> 00:00:04.000
<v Noé Fictif>On ouvre l'atelier le 9 novembre, c'est décidé.</v>

00:00:05.000 --> 00:00:08.000
<v Inès Fictive>Je m'occupe du devis de peinture pour vendredi.</v>

00:00:09.000 --> 00:00:12.000
<v Noé Fictif>Prévoyez aussi une bâche pour samedi.</v>
`;
const SUITE = `---
titre: "Suite"
date: "2026-10-19"
---

# Suite

**[00:00:01] Noé :** On décale l'ouverture de l'atelier au 23 novembre, c'est décidé.

**[00:00:09] Inès :** J'ai envoyé le devis de peinture lundi.
`;

const s = await serveur();
const nav = await navigateur();
let code = 1;
try {
  const p = await page(nav, { locale: 'fr-FR', viewport: { width: 1280, height: 800 } });
  await premierCompte(p, s.jeton);
  await p.getByLabel('Nom', { exact: true }).fill('Atelier');
  await p.getByRole('button', { name: 'Créer', exact: true }).click();
  await p.getByText('1 personne').waitFor();
  await aller(p, '');
  const deposer = (name, texte) =>
    p.locator('#fichier').setInputFiles({ name, mimeType: 'text/plain', buffer: Buffer.from(texte) });
  const projet = async () => {
    await p.getByRole('button', { name: 'Titre, date, projet' }).click();
    await p.getByRole('dialog').getByLabel('Projet').fill('Nord');
    await p.getByRole('dialog').getByRole('button', { name: 'Enregistrer' }).click();
    await p.getByText(/· Nord ·/).waitFor();
  };

  await deposer('2026-10-05 Point atelier.vtt', VTT);
  await p.getByRole('link', { name: /Point atelier.*à valider/ }).click(); // prettier-ignore
  const relire = p.getByRole('region', { name: 'Relire cette réunion' });
  await relire.waitFor();
  verifier("sous-titres d'une visio importés, noms compris", await p.getByRole('button', { name: 'Noé Fictif' }).first().isVisible()); // prettier-ignore
  await projet();

  // Ce que les règles n'ont pas retenu
  const oubli = p.getByRole('region', { name: 'Peut-être oublié' });
  await oubli.getByRole('button', { name: /^Retenir/ }).click();
  await p.getByRole('dialog').getByText('Action', { exact: true }).click();
  await ecran(p, 'retenir un oubli');
  await p.getByRole('dialog').getByRole('button', { name: 'Retenir' }).click();
  await relire.getByText('Prévoyez aussi une bâche').waitFor();
  verifier('oubli ajouté à la relecture', (await oubli.count()) === 0);
  const place = () => p.evaluate(() => document.activeElement.tagName);
  verifier('clavier : la place est gardée après un geste', (await place()) !== 'BODY', await place());

  // Le texte se corrige, la proposition suit, l'original reste
  await p.getByRole('button', { name: 'Corriger le texte à 00:05' }).click();
  await p.getByRole('dialog').getByLabel('Texte').fill("Je m'occupe du devis de peinture verte pour vendredi.");
  await p.getByRole('dialog').getByRole('button', { name: 'Enregistrer' }).click();
  await relire.getByText('peinture verte').waitFor();
  await p.getByText("Corrigé. Voir le texte d'origine").click();
  verifier("correction : l'original reste lisible", await p.getByText("Je m'occupe du devis de peinture pour vendredi.").isVisible()); // prettier-ignore

  // Un choix fait tient malgré les redessins, un seul geste décide de tout
  verifier('rien de validé avant le clic', (await p.getByRole('region', { name: 'Compte rendu' }).count()) === 0);
  await relire.getByLabel(/bâche/).selectOption('hors_sujet');
  await relire.getByLabel(/devis/).selectOption('valider');
  await relire.getByLabel(/ouvre/).selectOption('valider');
  await ecran(p, 'relecture');
  await relire.getByRole('button', { name: 'Garder 2 éléments, rejeter 1 élément' }).click();
  await relire.waitFor({ state: 'detached' });
  const cr = p.getByRole('region', { name: 'Compte rendu' });
  await cr.getByText(/peinture verte/).waitFor();
  verifier('compte rendu : ce qui est gardé, et rien de rejeté', !(await cr.innerText()).includes('bâche'));
  await ecran(p, 'compte rendu prêt');
  await cr.getByRole('button', { name: 'Copier le compte rendu' }).click();
  // Selon les droits du navigateur : copié, ou montré prêt à copier. Une bulle d'avant ne compte pas
  await p.locator('.bulle').getByText('Copié', { exact: true }).or(p.getByRole('dialog')).first().waitFor(); // prettier-ignore
  if (await p.getByRole('dialog').count()) await p.getByRole('button', { name: 'Fermer' }).click();
  await cr.getByRole('button', { name: 'Valider le compte rendu' }).click();
  await cr.getByRole('button', { name: 'Valider le compte rendu' }).waitFor({ state: 'detached' });
  verifier('compte rendu validé sans quitter la page', true);

  // Deux semaines plus tard
  await aller(p, '');
  await deposer('suite.md', SUITE);
  await p.getByRole('link', { name: /Suite.*à valider/ }).click(); // prettier-ignore
  await relire.waitFor();
  await projet();
  await relire.getByRole('combobox').first().selectOption('valider');
  await relire.getByRole('button', { name: /^Garder/ }).click();
  await relire.waitFor({ state: 'detached' });
  await p.getByText('validé, fiche écrite').waitFor();
  await aller(p, '');
  const remplace = p.getByRole('listitem').filter({ hasText: 'La seconde décision remplace-t-elle' });
  await remplace.waitFor();
  const faite = p.getByRole('listitem').filter({ hasText: 'Cette action est-elle faite ?' });
  verifier('promesse retrouvée tenue dans la réunion suivante', (await faite.innerText()).includes("J'ai envoyé le devis")); // prettier-ignore
  await ecran(p, "aujourd'hui");
  await remplace.getByRole('button', { name: /^Oui/ }).click();
  await remplace.waitFor({ state: 'detached' });
  await faite.getByRole('button', { name: 'Non' }).click();
  await faite.waitFor({ state: 'detached' });

  await aller(p, 'suivi');
  await p.getByRole('button', { name: /^Modifier : / }).click(); // prettier-ignore
  await p.getByRole('dialog').getByLabel('Échéance').fill('2099-12-01');
  await p.getByRole('dialog').getByRole('button', { name: 'Enregistrer' }).click();
  await p.getByText(/repoussée 1 fois/).waitFor();
  verifier('échéance reportée, et comptée', await p.getByText('1 décembre 2099').isVisible());
  await ecran(p, 'suivi modifiable');
  await p.getByRole('link', { name: 'Préparer la prochaine réunion' }).click();
  await p.getByRole('heading', { name: /Dernières décisions/ }).waitFor();
  const prep = await p.locator('#vue').innerText();
  verifier('préparation : la décision remplacée a disparu, la nouvelle est là', prep.includes('23 novembre') && !prep.includes('9 novembre')); // prettier-ignore
  await ecran(p, 'préparer');

  // « Oui, remplacée » se défait
  await aller(p, 'savoir?t=decision');
  await p.getByRole('link', { name: /9 novembre/ }).click(); // prettier-ignore
  await p.getByRole('button', { name: 'Rétablir cette décision' }).click();
  await p.getByRole('button', { name: 'Rétablir cette décision' }).waitFor({ state: 'detached' });
  verifier('décision remplacée rétablie', true);
  await p.getByRole('button', { name: 'En a-t-on reparlé ?' }).click();
  await p.getByText('Les passages les plus proches').waitFor();
  verifier('« En a-t-on reparlé ? » mène au passage', await p.locator('main a[href*="?r="]').first().isVisible());
  await aller(p, 'preparer');

  // Revenir sur une validation, puis tout effacer
  await p.getByRole('link', { name: /23 novembre/ }).click(); // prettier-ignore
  await p.getByRole('button', { name: 'Retirer' }).click();
  await p.getByRole('dialog').getByRole('button', { name: 'Retirer' }).click();
  await p.waitForFunction(() => location.hash.startsWith('#/savoir?'));
  await aller(p, '');
  await p.getByRole('link', { name: /Point atelier/ }).click(); // prettier-ignore
  await p.getByRole('button', { name: 'Supprimer' }).click();
  await p.getByRole('dialog').getByLabel(/Effacer aussi/).check(); // prettier-ignore
  await ecran(p, 'supprimer');
  await p.getByRole('dialog').getByRole('button', { name: 'Supprimer' }).click();
  await p.waitForFunction(() => location.hash === '#/');
  for (let i = 0; i < 20; i++) {
    await p.waitForTimeout(500);
    await aller(p, 'savoir');
    if (!(await p.getByRole('button', { name: /^(Actions|Décisions)/ }).count())) break; // prettier-ignore
  }
  verifier('réunion supprimée avec ses fiches', !(await p.getByRole('button', { name: /^(Actions|Décisions)/ }).count())); // prettier-ignore

  verifier('aucune erreur, aucun refus de la CSP', !p.releve.erreurs.length, p.releve.erreurs.slice(0, 3).join(' ; '));
  verifier('aucune adresse extérieure', !p.releve.dehors.length, p.releve.dehors.slice(0, 3).join(' '));
} catch (e) {
  verifier('parcours mené au bout', false, `${String(e).slice(0, 700)}\n${await texteAffiche(nav)}`);
} finally {
  code = bilan(`relecture, ${NAVIGATEUR}`);
  await nav.close();
  s.fermer();
}
process.exit(code);
