// Ce qui arrive un jour de réunion : VPN en retard, deux onglets, session perdue, réseau coupé, mauvaise touche.
// Un enregistrement ne se perd jamais, et une décision n'est jamais prise par erreur.
import { aller, BASE, bilan, locaux, MOT, navigateur, NAVIGATEUR, page, premierCompte, serveur, texteAffiche, verifier } from './outils.mjs'; // prettier-ignore

const s = await serveur();
const nav = await navigateur();
let code = 1;
const vu = (x, timeout = 20000) => x.waitFor({ timeout }).then(() => true, () => false); // prettier-ignore

async function enregistrer(p, titre, ms = 5600) {
  await aller(p, 'enregistrer');
  await p.getByLabel('Titre').fill(titre);
  await p.getByRole('button', { name: /Démarrer/ }).click();
  await p.getByRole('heading', { name: 'Enregistrement en cours' }).waitFor();
  await p.waitForTimeout(ms);
}
async function connecter(p) {
  await p.getByLabel('Identifiant').fill('camille');
  await p.getByLabel('Mot de passe').fill(MOT);
  await p.getByRole('button', { name: 'Se connecter' }).click();
  await p.locator('.onglets').waitFor();
  await aller(p, '');
}
const quitter = async (p) => {
  await p.locator('details.compte summary').click();
  await p.locator('.volet').getByRole('button', { name: 'Se déconnecter' }).click();
};
async function traitee(p, titre) {
  const vue = await vu(p.getByRole('link', { name: new RegExp(`${titre}.*(à valider|Prête)`, 's') }), 40000);
  if (!vue)
    console.log(`        à l'écran : ${(await p.locator('body').innerText()).replace(/\s+/g, ' ').slice(0, 500)}`);
  return vue;
}

try {
  const p = await page(nav, { locale: 'fr-FR', viewport: { width: 1280, height: 800 } });
  const cx = p.context();
  await premierCompte(p, s.jeton);
  await p.getByRole('heading', { name: 'Créer un espace' }).waitFor();
  await p.getByLabel('Nom').fill('Équipe portail');
  await p.getByRole('button', { name: 'Créer', exact: true }).click();
  await p.getByText('1 personne').waitFor();
  await p.evaluate(() => navigator.serviceWorker.ready);

  // --- Durée maximale, atteinte pendant que l'on regarde un autre écran ---
  await cx.route('**/api/session', async (r) => {
    const rep = await r.fetch();
    const d = await rep.json();
    if (d.limites) d.limites.audio_min = 0.12;
    await r.fulfill({ response: rep, json: d });
  });
  await p.reload();
  await enregistrer(p, 'Durée maximale', 1000);
  await aller(p, 'savoir');
  verifier(
    'durée maximale : arrêt annoncé depuis un autre écran',
    await vu(p.locator('.bulle').getByText('Durée maximale atteinte'))
  );
  await cx.unroute('**/api/session');
  await aller(p, '');
  verifier('durée maximale : le son est traité', await traitee(p, 'Durée maximale'));

  // --- Deux onglets : l'enregistrement de l'un n'est pas une épave pour l'autre ---
  await enregistrer(p, 'Deux onglets');
  const p2 = await cx.newPage();
  await p2.goto(BASE);
  await p2.getByRole('heading', { name: 'Réunions', exact: true }).first().waitFor();
  await p2.waitForTimeout(800);
  verifier(
    "deux onglets : l'enregistrement en cours n'est pas proposé ailleurs",
    !(await p2.getByText('Deux onglets').isVisible())
  );

  // --- Session rouverte dans l'autre onglet : le jeton de cette page est périmé ---
  await p2.evaluate(async () => {
    const { csrf } = await (await fetch('/api/session')).json();
    await fetch('/api/deconnexion', { method: 'POST', headers: { 'X-CSRF': csrf } });
  });
  await p2.reload();
  await connecter(p2);
  await p2.close();
  await p.getByRole('button', { name: 'Terminer et envoyer' }).click();
  verifier("session rouverte ailleurs : l'envoi passe quand même", await traitee(p, 'Deux onglets'));

  // --- Refus du serveur : on peut réessayer, garder le fichier, ou abandonner après confirmation ---
  await cx.route('**/api/espaces/*/envois', (r) => r.fulfill({ status: 422, json: { erreur: 'trop_d_envois' } }));
  await enregistrer(p, 'Refus puis reprise');
  await p.getByRole('button', { name: 'Terminer et envoyer' }).click();
  await p.getByRole('button', { name: 'Réessayer' }).waitFor();
  const [fichier] = await Promise.all([
    p.waitForEvent('download'),
    p.getByRole('button', { name: "Garder sur l'appareil" }).click(),
  ]);
  verifier(
    "refus : copie gardée sur l'appareil",
    fichier.suggestedFilename().startsWith('Refus puis reprise'),
    fichier.suggestedFilename()
  );
  await p.getByRole('button', { name: 'Abandonner' }).click();
  await p.getByRole('dialog').getByRole('button', { name: 'Annuler' }).click();
  verifier('refus : abandonner demande confirmation', (await locaux(p)) > 0);
  await cx.unroute('**/api/espaces/*/envois');
  await p.getByRole('button', { name: 'Réessayer' }).click();
  verifier('refus : un nouvel essai suffit', await traitee(p, 'Refus puis reprise'));

  // --- Application ouverte avant le VPN, sans aucun événement « réseau revenu » ---
  await enregistrer(p, 'VPN en retard');
  await cx.route('**/api/**', (r) => r.abort());
  await p.getByRole('button', { name: 'Terminer et envoyer' }).click();
  await p.getByText('En attente').first().waitFor();
  await p.reload();
  await p.getByText('Hors ligne.').waitFor();
  await cx.unroute('**/api/**');
  verifier('serveur revenu sans événement : la file part seule', await traitee(p, 'VPN en retard'));
  verifier('serveur revenu : le bandeau disparaît', !(await p.getByText('Hors ligne.').isVisible()));

  // --- L'application redémarre derrière la façade ---
  await cx.route(/\/(#.*)?$/, (r) => r.fulfill({ status: 502, body: '' }));
  const intercepte = await p.evaluate(async () => (await fetch('/')).status);
  await p.reload();
  verifier(
    "façade seule (502) : l'application s'ouvre",
    intercepte === 200 && (await vu(p.getByRole('heading', { name: 'Réunions', exact: true }).first()))
  );
  await cx.unroute(/\/(#.*)?$/);

  // --- Clavier ---
  await p.getByRole('link', { name: /VPN en retard/ }).click();
  await p.getByRole('button', { name: 'Participants' }).first().click();
  await p.getByRole('dialog').getByRole('textbox').fill('Noé');
  await p.keyboard.press('Enter');
  verifier("Entrée enregistre au lieu d'annuler", await vu(p.getByRole('button', { name: 'Noé' }).first()));
  await p
    .getByRole('link', { name: /à valider/ })
    .first()
    .click();
  await p.getByText('Ce qui a été dit', { exact: true }).waitFor();
  // Une proposition qui arrive entre deux lectures : la page ne reste pas vide
  await aller(p, '');
  let vides = 1;
  await cx.route('**/propositions', (r) => (vides-- > 0 ? r.fulfill({ json: [] }) : r.continue()));
  await aller(p, 'valider').catch(() => {});
  verifier(
    'proposition arrivée entre deux lectures : affichée',
    await vu(p.getByText('Ce qui a été dit', { exact: true }))
  );
  await cx.unroute('**/propositions');
  const avant = await p.locator('.compteur').innerText();
  await p.getByRole('button', { name: 'Modifier' }).click();
  await p.getByLabel('Texte').fill('Correction en cours.');
  await p.locator('.barre').getByRole('button', { name: 'Annuler' }).focus();
  await p.keyboard.press('v');
  await p.waitForTimeout(600);
  verifier(
    'V pendant une modification ne valide rien',
    (await p.getByLabel('Texte').inputValue()) === 'Correction en cours.' &&
      (await p.locator('.compteur').innerText()) === avant
  );

  // --- Le document change pendant que la personne écrit ---
  let change = 1;
  await cx.route('**/propositions/*/decision', (r) => change-- > 0 ? r.fulfill({ status: 409, json: { erreur: 'contenu_change' } }) : r.continue()); // prettier-ignore
  await p.getByRole('button', { name: 'Enregistrer et valider' }).click();
  await p.getByText('Votre texte est gardé').first().waitFor();
  verifier('contenu changé : le texte en cours est gardé', (await p.getByLabel('Texte').inputValue()) === 'Correction en cours.'); // prettier-ignore
  await p.getByRole('button', { name: 'Enregistrer et valider' }).click();
  verifier('contenu changé : enregistrer de nouveau suffit', await p.waitForFunction((a) => document.querySelector('.compteur')?.innerText !== a, avant).then(() => true, () => false)); // prettier-ignore
  await cx.unroute('**/propositions/*/decision');

  // --- Le micro ne survit pas à la déconnexion, et une déconnexion sans réseau en est une ---
  await enregistrer(p, 'Micro oublié');
  await aller(p, 'savoir');
  await cx.route('**/api/**', (r) => r.abort());
  await quitter(p);
  await p.getByRole('dialog').getByRole('button', { name: 'Se déconnecter' }).click();
  await p.getByText('Le serveur ne répond pas').waitFor();
  const n = await locaux(p);
  await p.waitForTimeout(6000);
  verifier('déconnexion : le micro est coupé, le son gardé', n > 0 && (await locaux(p)) === n);
  await p.getByRole('button', { name: 'Switch to English' }).click();
  verifier('serveur absent : changer de langue ne vide pas la page', await vu(p.getByRole('alert').first()));
  await p.getByRole('button', { name: 'Passer en français' }).click();
  await cx.unroute('**/api/**');
  await p.reload();
  verifier("déconnexion sans réseau : personne n'est connecté au retour", await vu(p.getByLabel('Mot de passe')));
  await connecter(p);
  verifier('après reconnexion, le son gardé est traité', await traitee(p, 'Micro oublié'));

  // --- Session expirée pendant un enregistrement ---
  await enregistrer(p, 'Session expirée');
  await cx.clearCookies();
  await aller(p, 'savoir').catch(() => {});
  await p.getByLabel('Mot de passe').waitFor();
  await p.getByRole('button', { name: 'Terminer et envoyer' }).click();
  await connecter(p);
  verifier('session expirée : le micro reste visible et le son arrive', await traitee(p, 'Session expirée'));

  // --- Micro presque muet : dit pendant la réunion, pas après ---
  // Un oscillateur : le bip du micro factice est un son fixe, que la réduction du bruit efface
  await p.evaluate(() => {
    const c = new AudioContext();
    const [voix, gain, sortie] = [c.createOscillator(), c.createGain(), c.createMediaStreamDestination()];
    gain.gain.value = 0.0005;
    voix.connect(gain).connect(sortie);
    voix.start();
    window.essai = { gain, demande: null };
    navigator.mediaDevices.getUserMedia = async (x) => {
      window.essai.demande = x.audio;
      return sortie.stream;
    };
  });
  await enregistrer(p, 'Micro muet', 3000);
  const sourd = p.getByText("Le micro n'entend presque rien");
  verifier('micro muet : aucune alerte pour un court silence', !(await sourd.isVisible()));
  verifier('micro muet : dit pendant la réunion', await vu(sourd));
  verifier('bruit réduit à la source', await p.evaluate(() => window.essai.demande.noiseSuppression === true));
  await p.evaluate(() => (window.essai.gain.gain.value = 0.2));
  verifier("micro de nouveau entendu : l'alerte part", await sourd.waitFor({ state: 'hidden' }).then(() => true, () => false)); // prettier-ignore
  verifier('jauge du micro : elle suit la voix', await p.waitForFunction(() => document.getElementById('niveau').value > 0.5).then(() => true, () => false)); // prettier-ignore
  await p.getByRole('button', { name: 'Terminer et envoyer' }).click();
  verifier('micro muet : le son est gardé et traité', await traitee(p, 'Micro muet'));

  verifier('aucun enregistrement resté en route', (await locaux(p)) === 0);
  verifier('aucune erreur, aucun refus de la CSP', !p.releve.erreurs.length, p.releve.erreurs.slice(0, 3).join(' ; '));
} catch (e) {
  verifier('parcours mené au bout', false, `${String(e).slice(0, 700)}\n${await texteAffiche(nav)}`);
} finally {
  code = bilan(`incidents, ${NAVIGATEUR}`);
  await nav.close();
  s.fermer();
}
process.exit(code);
