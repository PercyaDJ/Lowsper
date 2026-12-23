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
  verifier(
    'avertissement avant de commencer',
    await vu(p.getByText("Gardez l'écran allumé et cette page devant vous."))
  );
  verifier('dictaphone proposé', await p.getByText('dictaphone du téléphone').isVisible());
  await ecran(p, 'avant enregistrement');
  if (NAVIGATEUR === 'chromium') await p.evaluate(() => navigator.serviceWorker.ready);
  await p.getByLabel('Titre').fill('Point portail');
  await p.getByLabel('Projet').fill('Portail');
  if (NAVIGATEUR !== 'webkit') {
    await p.getByRole('button', { name: /Démarrer/ }).tap();
    await p.getByRole('heading', { name: 'Enregistrement en cours' }).waitFor();
    await p.waitForTimeout(5600); // un morceau de cinq secondes est écrit
    await ecran(p, 'enregistrement en cours');
    verifier('le son est rangé pendant la réunion', (await locaux(p)) >= 2);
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
    await aller(p, '');
    await p.locator('#fichier').setInputFiles({ name: 'Point portail.wav', mimeType: 'audio/wav', buffer: silence(7) });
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
  await p.getByRole('button', { name: 'Poser la question' }).tap();
  await p.getByText('Noé, tu envoies le devis').first().waitFor();
  verifier('question : réponse avec sa source', await p.locator('a.carte[href*="#/reunion/"]').first().isVisible());
  await p.getByRole('searchbox').fill('Quelle est la recette du gâteau ?');
  await p.getByRole('button', { name: 'Poser la question' }).tap();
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
  verifier('parcours mené au bout', false, String(e).slice(0, 700));
} finally {
  code = bilan(`téléphone, ${NAVIGATEUR}`);
  await nav.close();
  s.fermer();
}
process.exit(code);

/** WAV 16 kHz de n secondes, assez pour que ffmpeg le lise : la transcription du test est fausse. */
function silence(n) {
  const b = Buffer.alloc(44 + n * 32000);
  b.write('RIFF', 0);
  b.writeUInt32LE(b.length - 8, 4);
  b.write('WAVEfmt ', 8);
  b.writeUInt32LE(16, 16);
  b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22);
  b.writeUInt32LE(16000, 24);
  b.writeUInt32LE(32000, 28);
  b.writeUInt16LE(2, 32);
  b.writeUInt16LE(16, 34);
  b.write('data', 36);
  b.writeUInt32LE(n * 32000, 40);
  return b;
}
