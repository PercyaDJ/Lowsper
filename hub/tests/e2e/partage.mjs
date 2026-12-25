// « Partager » depuis une autre application du téléphone : rangé, demandé, puis envoyé. Même sans réseau, VPN éteint
// ou session fermée. Le geste du système n'est pas simulable : on envoie la même requête que lui.
import { aller, BASE, bilan, ecran, locaux, MOT, navigateur, NAVIGATEUR, page, premierCompte, serveur, texteAffiche, verifier } from './outils.mjs'; // prettier-ignore

if (NAVIGATEUR !== 'chromium') {
  console.log(`RÉSUMÉ partage, ${NAVIGATEUR} : sans objet, seul Chromium reçoit un partage`);
  process.exit(0);
}
const vu = (x) => x.waitFor({ timeout: 15000 }).then(() => true, () => false); // prettier-ignore
const question = (p) => p.getByRole('dialog', { name: 'Envoyer au Hub ?' });
const ranges = (p) =>
  p.evaluate(
    () =>
      new Promise((ok) => {
        const r = indexedDB.open('hub-partages', 1);
        r.onupgradeneeded = () => r.result.createObjectStore('fichiers', { autoIncrement: true });
        r.onsuccess = () => {
          const n = r.result.transaction('fichiers').objectStore('fichiers').count();
          n.onsuccess = () => (r.result.close(), ok(n.result));
        };
      })
  );
/** Une seconde de son, en WAV, dans un formulaire identique à celui du système. Le ton suit le nom : le Hub reconnaît un son déjà reçu. */
async function partager(p, nom) {
  await p.evaluate((n) => {
    const v = new DataView(new ArrayBuffer(44 + 32000));
    const mot = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
    mot(0, 'RIFF'); v.setUint32(4, 36 + 32000, true); mot(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
    v.setUint16(22, 1, true); v.setUint32(24, 16000, true); v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
    mot(36, 'data'); v.setUint32(40, 32000, true);
    for (let i = 0; i < 16000; i++) v.setInt16(44 + i * 2, 9000 * Math.sin(i / (3 + ([...n].reduce((s, c) => s + c.charCodeAt(0), 0) % 97) / 10)), true);
    const champs = new DataTransfer();
    champs.items.add(new File([v.buffer], n, { type: 'audio/wav' }));
    const f = document.createElement('form');
    Object.assign(f, { method: 'POST', enctype: 'multipart/form-data', action: '/partage' });
    const i = Object.assign(document.createElement('input'), { type: 'file', name: 'fichiers', multiple: true });
    i.files = champs.files;
    f.append(i);
    document.body.append(f);
    f.submit();
  }, nom); // prettier-ignore
  await p.waitForLoadState('load');
}

const s = await serveur();
const nav = await navigateur();
let code = 1;
try {
  const p = await page(nav, { locale: 'fr-FR', viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true });
  const cx = p.context();
  await premierCompte(p, s.jeton);
  await p.getByRole('heading', { name: 'Créer un espace' }).waitFor();
  await p.getByLabel('Nom').fill('Équipe portail');
  await p.getByRole('button', { name: 'Créer', exact: true }).tap();
  await p.getByText('1 personne').waitFor();
  await aller(p, '');
  await p.evaluate(() => navigator.serviceWorker.ready);
  await p.waitForFunction(() => navigator.serviceWorker.controller);
  const m = await (await p.request.get(`${BASE}/manifest.webmanifest`)).json();
  verifier('manifeste : partage déclaré', m.share_target.action === '/partage' && m.share_target.method === 'POST');

  await partager(p, 'Point du lundi.wav');
  verifier('partage reçu : la question est posée', await vu(question(p)));
  verifier('le nom du fichier est montré', await question(p).getByText('Point du lundi.wav').isVisible());
  verifier('rien ne part sans accord', (await locaux(p)) === 0 && (await ranges(p)) === 1);
  await ecran(p, 'question du partage');
  await question(p).getByRole('button', { name: 'Plus tard' }).tap();
  await p.reload();
  verifier('« Plus tard » : la question revient', await vu(question(p)));
  await question(p).getByRole('button', { name: 'Envoyer', exact: true }).tap();
  verifier('envoyé : la réunion apparaît', await vu(p.locator('a[href^="#/reunion/"]').first()));
  await p.waitForFunction(() => !document.querySelector('progress'));
  verifier("plus rien sur l'appareil", (await ranges(p)) === 0);

  await partager(p, 'À jeter.wav');
  await question(p).getByRole('button', { name: 'Ne pas envoyer' }).tap();
  await p.waitForTimeout(500);
  verifier('« Ne pas envoyer » : effacé, rien envoyé', (await ranges(p)) === 0 && (await locaux(p)) === 0);

  // Sans réseau : le partage est rangé, puis part tout seul au retour
  await cx.setOffline(true);
  await partager(p, 'Hors ligne.wav');
  verifier('sans réseau : la question est posée', await vu(question(p)));
  await question(p).getByRole('button', { name: 'Envoyer', exact: true }).tap();
  verifier('sans réseau : en attente', await vu(p.getByText('En attente').first()));
  await cx.setOffline(false);
  await p.waitForFunction(() => document.querySelectorAll('a[href^="#/reunion/"]').length === 2, null, {
    timeout: 40000,
  });
  verifier('réseau revenu : envoyé sans rien toucher', true);

  // Passerelle qui n'accepte que le VPN : 403 sans JSON pour tout
  await cx.route('**/*', (r) => r.fulfill({ status: 403, body: '' }));
  await partager(p, 'VPN éteint.wav');
  verifier('VPN éteint (403) : la question est posée', await vu(question(p)));
  await question(p).getByRole('button', { name: 'Envoyer', exact: true }).tap();
  verifier('VPN éteint : en attente', await vu(p.getByText('En attente').first()));
  await cx.unroute('**/*');
  await p.waitForFunction(() => document.querySelectorAll('a[href^="#/reunion/"]').length === 3, null, {
    timeout: 60000,
  });
  verifier('VPN rallumé : envoyé sans rien toucher', true);

  // Demande sans réponse, comme une adresse de VPN jointe hors du VPN
  s.figer();
  const avant = Date.now();
  await partager(p, 'Sans réponse.wav');
  verifier('serveur muet : la question est posée quand même', await vu(question(p)));
  verifier('serveur muet : moins de quinze secondes', Date.now() - avant < 15000, `${Date.now() - avant} ms`);
  await question(p).getByRole('button', { name: 'Ne pas envoyer' }).tap();
  s.reprendre();

  await p.getByText('Hors ligne.').waitFor({ state: 'detached', timeout: 60000 });
  verifier('serveur revenu : plus de bandeau hors ligne', true);

  // Session fermée : le partage attend la connexion
  await p.locator('details.compte summary').tap();
  await p.getByRole('button', { name: 'Se déconnecter' }).tap();
  await p.getByLabel('Mot de passe').waitFor();
  await partager(p, 'Avant connexion.wav');
  await p.getByLabel('Mot de passe').waitFor();
  verifier('sans session : aucune question', !(await question(p).isVisible()));
  await p.getByLabel('Identifiant').fill('camille');
  await p.getByLabel('Mot de passe').fill(MOT);
  await p.getByRole('button', { name: 'Se connecter' }).tap();
  verifier('connecté : la question est posée', await vu(question(p)));

  verifier('aucune erreur, aucun refus de la CSP', !p.releve.erreurs.length, p.releve.erreurs.slice(0, 3).join(' ; '));
  verifier('aucune adresse extérieure', !p.releve.dehors.length, p.releve.dehors.slice(0, 3).join(' '));
} catch (e) {
  verifier('parcours mené au bout', false, `${String(e).slice(0, 700)}\n${await texteAffiche(nav)}`);
} finally {
  code = bilan(`partage, ${NAVIGATEUR}`);
  await nav.close();
  s.fermer();
}
process.exit(code);
