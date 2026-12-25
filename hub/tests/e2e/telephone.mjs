// Parcours au téléphone, 360 px, en français : enregistrer sans réseau, reprendre l'envoi, valider, retrouver.
import {
  aller,
  BASE,
  bilan,
  ecran,
  locaux,
  navigateur,
  NAVIGATEUR,
  page,
  premierCompte,
  serveur,
  texteAffiche,
  verifier,
} from './outils.mjs';

const vu = (x) => x.waitFor().then(() => true, () => false); // prettier-ignore
const s = await serveur();
const nav = await navigateur();
let code = 1;
try {
  const p = await page(nav, {
    locale: 'fr-FR',
    viewport: { width: 360, height: 740 },
    hasTouch: true,
    ...(NAVIGATEUR === 'firefox' ? {} : { isMobile: true }),
  });
  const cx = p.context();

  await p.goto(BASE);
  await p.getByRole('heading', { name: 'Première ouverture' }).waitFor();
  await ecran(p, 'première ouverture');
  await premierCompte(p, s.jeton);
  await p.getByRole('heading', { name: 'Créer un espace' }).waitFor();
  await p.getByLabel('Nom').fill('Équipe portail');
  await p.getByRole('button', { name: 'Créer', exact: true }).tap();
  await p.getByText('1 personne').waitFor();
  await ecran(p, 'espaces');
  await aller(p, '');
  verifier('accueil vide : explication', await p.getByText('Aucune réunion pour le moment').isVisible());
  await ecran(p, 'accueil');

  // Micro. WebKit sous Linux n'a pas de micro factice : le fichier prend alors le relais.
  await p.getByRole('link', { name: 'Enregistrer' }).tap();
  if (NAVIGATEUR !== 'webkit') {
    verifier(
      'avertissement avant de commencer',
      await vu(p.getByText("Gardez l'écran allumé et cette page devant vous."))
    );
    verifier('dictaphone proposé', await p.getByText('dictaphone du téléphone').isVisible());
    await ecran(p, 'avant enregistrement');
    if (NAVIGATEUR === 'chromium') await p.evaluate(() => navigator.serviceWorker.ready);
    await p.getByLabel('Titre').fill('Point portail');
    await p.getByLabel('Projet').fill('Portail');
    await p.getByRole('button', { name: /Démarrer/ }).tap();
    await p.getByRole('heading', { name: 'Enregistrement en cours' }).waitFor();
    await p.waitForTimeout(5600); // un morceau de cinq secondes est écrit
    await p.getByRole('button', { name: 'Marquer ce moment' }).tap();
    await p.getByRole('button', { name: 'Marquer ce moment (1 marqué)' }).waitFor();
    await ecran(p, 'enregistrement en cours');
    verifier('le son est rangé pendant la réunion', (await locaux(p)) >= 2);
    verifier('jauge du micro : elle bouge', await p.waitForFunction(() => document.getElementById('niveau').value > 0.2).then(() => true, () => false)); // prettier-ignore
    verifier("micro entendu : pas d'alerte", !(await p.getByText("Le micro n'entend presque rien").isVisible()));
    await cx.setOffline(true);
    await p.getByRole('button', { name: 'Terminer et envoyer' }).tap();
    await p.getByText('En attente').first().waitFor();
    verifier('sans réseau : bandeau', await p.getByText('Hors ligne.').isVisible());
    await ecran(p, 'accueil hors ligne');
    if (NAVIGATEUR === 'chromium') {
      // Téléphone éteint puis rallumé, toujours sans réseau : l'application s'ouvre et rien n'est perdu
      await p.reload();
      await p.getByText('Point portail').first().waitFor();
      verifier("rechargée sans réseau : l'enregistrement est là", (await locaux(p)) >= 2);
      await p.getByRole('link', { name: 'Savoir' }).tap();
      await p.getByText('Le serveur ne répond pas').waitFor();
      await ecran(p, 'savoir hors ligne');
      await p.getByRole('link', { name: 'Accueil' }).tap();
    }
    // Le réseau revient, puis lâche au milieu de l'envoi
    let refus = 1;
    await cx.route('**/morceaux/*', (r) => (refus-- > 0 ? r.abort() : r.continue()));
    await cx.setOffline(false);
  } else {
    verifier(
      'sans micro utilisable : dictaphone puis dépôt proposés',
      await vu(p.getByText('Enregistrez avec votre dictaphone'))
    );
    await ecran(p, 'sans micro');
    await aller(p, '');
    await p.locator('#fichier').setInputFiles({ name: 'Point portail.md', mimeType: 'text/markdown', buffer: note() });
  }
  await p.getByText(/à valider$/).first().waitFor({ timeout: 40000 }); // prettier-ignore
  verifier('envoi repris : une réunion, pas deux', (await p.locator('a[href^="#/reunion/"]').count()) === 1);
  verifier("effacé de l'appareil après confirmation", (await locaux(p)) === 0);

  await p.getByRole('link', { name: /À valider/ }).first().tap(); // prettier-ignore
  await p.getByText('Ce qui a été dit').waitFor();
  await ecran(p, 'à valider');
  verifier('une seule proposition à la fois', !(await p.locator('ol.file').isVisible()));
  verifier('citation montrée dans son contexte', (await p.locator('.detail mark').count()) === 1);
  const barre = await p.locator('.barre').boundingBox();
  verifier('boutons de décision visibles sans défiler', barre.y + barre.height <= 740);

  // Première proposition modifiée, deuxième rejetée puis rétablie, le reste validé
  await p.getByRole('button', { name: 'Modifier' }).tap();
  await p.getByLabel('Texte').fill('Passage à la version 2 du portail.');
  await ecran(p, 'modifier');
  await p.getByRole('button', { name: 'Enregistrer et valider' }).tap();
  await p.getByText(/^1 sur/).waitFor();
  await p.getByRole('button', { name: 'Rejeter' }).tap();
  await p.getByRole('dialog').getByRole('button', { name: 'Rejeter' }).tap();
  verifier('rejet sans raison refusé', await p.getByRole('dialog').isVisible());
  await p.getByText('Sans intérêt').tap();
  await ecran(p, 'rejeter');
  await p.getByRole('dialog').getByRole('button', { name: 'Rejeter' }).tap();
  await p.getByRole('button', { name: 'Annuler' }).tap();
  await p.waitForFunction(() => location.hash.startsWith('#/valider/'));
  await p.getByText('Ce qui a été dit').waitFor();
  verifier('rejet annulé : la proposition revient', true);
  for (let i = 0; i < 20; i++) {
    if (await p.getByText('Tout est validé').isVisible()) break;
    const b = p.getByRole('button', { name: 'Valider', exact: true });
    if (await b.isVisible()) await b.tap({ timeout: 3000 }).catch(() => {});
    await p.waitForTimeout(400);
  }
  verifier('tout est validé', await p.getByText('Tout est validé').isVisible());
  await ecran(p, 'à valider, vide');

  await p.waitForTimeout(1500);
  await aller(p, 'savoir?t=decision');
  await ecran(p, 'savoir');
  await p.getByRole('link', { name: /Passage à la version 2/ }).tap();
  await p.getByText(/Décisions\/.*\.md/).waitFor();
  verifier(
    'la fiche garde la citation exacte',
    (await p.locator('.carte .texte').innerText()).includes(
      "On valide le passage à la version deux du portail, c'est décidé."
    )
  );
  await ecran(p, 'fiche');
  await aller(p, 'savoir');
  await p.getByRole('searchbox').fill('Quel devis pour le prestataire ?');
  await p.getByRole('button', { name: 'Chercher' }).tap();
  await p.getByText('Noé, tu envoies le devis').first().waitFor();
  verifier('question : réponse avec sa source', await p.locator('a.carte[href*="#/reunion/"]').first().isVisible());
  await p.getByRole('searchbox').fill('Quelle est la recette du gâteau ?');
  await p.getByRole('button', { name: 'Chercher' }).tap();
  await p.getByText('Je ne trouve pas').waitFor();
  verifier('question sans réponse : « je ne trouve pas »', true);

  await aller(p, 'suivi');
  await ecran(p, 'suivi');
  await p.getByLabel(/^État de/).first().selectOption('faite'); // prettier-ignore
  await p.getByText('Aucune action ouverte.').waitFor();
  await p.getByRole('button', { name: 'Montrer aussi les terminées' }).tap();
  verifier(
    'action terminée : sortie de la liste, retrouvée à la demande',
    await p
      .getByLabel(/^État de/)
      .first()
      .isVisible()
  );
  await p.getByRole('button', { name: 'Préparer' }).tap();
  await aller(p, 'valider');
  verifier(
    'reporting : une proposition à valider, pas un document déjà écrit',
    await vu(p.locator('.detail .genre.reporting'))
  );

  await aller(p, '');
  await p.getByRole('link', { name: /Point portail/ }).tap();
  await p.getByText('Texte de la réunion').waitFor();
  if (NAVIGATEUR !== 'webkit')
    verifier(
      'moment marqué : retrouvé après transcription',
      await vu(p.getByRole('button', { name: /^Moment marqué à/ }))
    );
  await ecran(p, 'réunion');
  await p.getByRole('button', { name: 'Participants' }).first().tap();
  await p.getByRole('dialog').getByRole('textbox').fill('Noé');
  await p.getByRole('dialog').getByRole('button', { name: 'Enregistrer' }).tap();
  await p.getByRole('button', { name: 'Noé' }).first().waitFor();
  verifier('intervenant renommé partout', (await p.getByRole('button', { name: 'Participants' }).count()) === 0);
  for (const x of ['indicateurs', 'personnes', 'jetons', 'modeles', 'journal']) {
    await aller(p, `admin/${x}`);
    await ecran(p, `administration, ${x}`);
  }
  await p.getByRole('button', { name: "Vérifier l'intégrité" }).tap();
  await p.getByText(/intact/i).waitFor();
  verifier("journal : intégrité vérifiée depuis l'écran", true);

  verifier('aucune erreur, aucun refus de la CSP', !p.releve.erreurs.length, p.releve.erreurs.slice(0, 3).join(' ; '));
  verifier('aucune adresse extérieure', !p.releve.dehors.length, p.releve.dehors.slice(0, 3).join(' '));
} catch (e) {
  verifier('parcours mené au bout', false, `${String(e).slice(0, 700)}\n${await texteAffiche(nav)}`);
} finally {
  code = bilan(`téléphone, ${NAVIGATEUR}`);
  await nav.close();
  s.fermer();
}
process.exit(code);

/** La même réunion, en note Lowsper. */
function note() {
  const dites = [
    "On valide le passage à la version deux du portail, c'est décidé.",
    'Noé, tu envoies le devis au prestataire avant vendredi.',
    "Le risque, c'est que la livraison prenne deux semaines de retard.",
    "Est-ce qu'on garde l'ancien formulaire ? On ne sait pas encore.",
  ];
  const lignes = dites.map((x, i) => `**[00:00:${String(i * 5).padStart(2, '0')}] Participants :** ${x}`);
  return Buffer.from(
    `---\ntitre: "Point portail"\nprojet: "Portail"\n---\n\n# Point portail\n\n${lignes.join('\n\n')}\n`
  );
}
