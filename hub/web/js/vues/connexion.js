// Connexion, première ouverture du serveur, activation d'un compte par lien.
import { api, get } from '../api.js';
import { champ, h } from '../dom.js';
import { erreurLisible, t } from '../i18n.js';

function formulaire(titre, texte, champs, bouton, envoyer) {
  const erreur = h('p', { class: 'erreur', role: 'alert' });
  const b = h('button', { class: 'btn principal large', type: 'submit' }, bouton);
  return h('form', {
    class: 'carte',
    onsubmit: async (e) => {
      e.preventDefault();
      erreur.textContent = '';
      b.disabled = true;
      try {
        await envoyer(Object.fromEntries(new FormData(e.target)));
      } catch (x) {
        erreur.textContent = erreurLisible(x.code);
      }
      b.disabled = false;
    },
  }, h('h1', {}, titre), texte && h('p', {}, texte), champs, erreur, b); // prettier-ignore
}

const saisie = (name, type, autocomplete, autres = {}) =>
  h('input', { name, type, autocomplete, required: true, ...autres });
const nouveauMot = () =>
  champ(
    t('cx.nouveauMot'),
    saisie('mot_de_passe', 'password', 'new-password', { minlength: '12' }),
    t('cx.nouveauMotAide')
  );

export async function montrer(zone, suite) {
  const [chemin, requete] = location.hash.replace(/^#\/?/, '').split('?');
  const jeton = new URLSearchParams(requete).get('jeton') || '';
  if (chemin === 'activation') {
    // Jeton donné par la commande du serveur : à coller ; jeton d'un lien : déjà là
    const aColler = !jeton && champ(t('cx.jetonSecours'), saisie('jeton', 'text', 'off'), t('cx.jetonAide'));
    zone.replaceChildren(
      formulaire(t('cx.activer'), t('cx.activerTexte'), [aColler, nouveauMot()], t('cx.activerBouton'), async (d) => {
        await api('POST', '/activation', { jeton: jeton || d.jeton.trim(), mot_de_passe: d.mot_de_passe });
        // Le jeton ne reste pas dans l'historique
        history.replaceState(null, '', '/#/');
        await suite();
      })
    );
    return;
  }
  const { initialise } = await get('/sante');
  if (!initialise) {
    zone.replaceChildren(
      formulaire(t('cx.premier'), t('cx.premierTexte'), [
        champ(t('cx.jeton'), saisie('jeton', 'text', 'off', { value: jeton }), t('cx.jetonAide')),
        champ(t('cx.nom'), saisie('nom', 'text', 'name')),
        champ(t('cx.identifiant'), saisie('identifiant', 'text', 'username', { autocapitalize: 'none' }), t('cx.identifiantAide')),
        nouveauMot(),
      ], t('cx.premierBouton'), async (d) => {
        await api('POST', '/premier-admin', d);
        location.hash = '#/admin/espaces';
        await suite();
      }),
    ); // prettier-ignore
    return;
  }
  zone.replaceChildren(
    formulaire(t('cx.titre'), t('cx.texte'), [
      champ(t('cx.identifiant'), saisie('identifiant', 'text', 'username', { autocapitalize: 'none' })),
      champ(t('cx.mot'), saisie('mot_de_passe', 'password', 'current-password')),
    ], t('cx.bouton'), async (d) => {
      await api('POST', '/connexion', d);
      await suite();
    }),
    h('p', { class: 'fin' }, h('a', { href: '#/activation' }, t('cx.aiJeton'))),
  ); // prettier-ignore
}
