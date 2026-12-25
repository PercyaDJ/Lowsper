// Accueil : enregistrer, déposer, et l'état réel de chaque réunion.
import { api, etat, get, ici, peut } from '../api.js';
import { annoncer, champ, choix, dialogue, h, icone } from '../dom.js';
import * as micro from '../enregistreur.js';
import * as envois from '../envois.js';
import { dateLongue, duree, erreurLisible, minutes, t } from '../i18n.js';
import * as partages from '../partages.js';
import { dessiner as dessinerJour } from './aujourdhui.js';

const NOTES = ['md', 'txt', 'vtt', 'srt'];
const EN_COURS = ['attente', 'transcription', 'analyse'];
const jourLocal = () => {
  const d = new Date();
  return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
};
const heureLocale = () => new Date().toTimeString().slice(0, 5);

export async function montrer(zone, { route, suite }) {
  if (route === 'enregistrer') return enregistrer(zone);
  if (route === 'partage') {
    // Une seule fois : recharger la page ne doit pas le redire
    history.replaceState(null, '', '/#/');
    remis = false;
    if (suite[0] === 'refuse') annoncer(erreurLisible('stockage_refuse'));
  }
  const attente = h('section', { 'aria-live': 'polite' });
  const liste = h('section', { 'aria-labelledby': 't-reunions' });
  const jour = h('section', { 'aria-labelledby': 't-jour' });
  zone.append(h('h1', {}, t('accueil.titre')));
  if (peut('membre')) zone.append(actions());
  zone.append(attente, jour, liste);
  if (peut('membre')) void proposerPartages().catch(() => {}); // stockage interdit : rien n'a pu être partagé

  let minuteur;
  const file = async () => attente.replaceChildren(...(await fileLocale()));
  let fini = false;
  let affiche;
  const lire = async () => {
    clearTimeout(minuteur);
    let delai = 10000; // après une panne, on continue de demander
    try {
      const d = await get(ici('/reunions'));
      delai = d.taches || d.reunions.some((r) => EN_COURS.includes(r.etat)) ? 2000 : 15000;
      // Redessiner sans raison ferait perdre sa place au clavier et au lecteur d'écran
      if (JSON.stringify(d) !== affiche) dessinerListe(liste, d);
      affiche = JSON.stringify(d);
    } finally {
      clearTimeout(minuteur);
      if (!fini) minuteur = setTimeout(recu, delai);
    }
  };
  const recu = () => void lire().catch(() => {});
  addEventListener('hub:envois', file);
  addEventListener('hub:recu', recu);
  await file().catch(() => {});
  try {
    await lire();
    await dessinerJour(jour);
  } catch (e) {
    // Sans réseau, enregistrer reste possible : seule la liste manque
    if (e.code !== 'hors_ligne') throw e;
    liste.replaceChildren(h('div', { class: 'vide', role: 'status' }, h('p', {}, t('accueil.horsLigne'))));
  }
  return () => {
    fini = true;
    clearTimeout(minuteur);
    removeEventListener('hub:envois', file);
    removeEventListener('hub:recu', recu);
  };
}

function actions() {
  const { extensions } = etat.session.limites;
  const fichier = h('input', {
    type: 'file', hidden: true, id: 'fichier', multiple: true,
    accept: [...extensions, ...NOTES, 'sqlite'].map((x) => `.${x}`).join(',') + ',audio/*',
    onchange: async (e) => {
      for (const f of e.target.files) await deposer(f);
      e.target.value = '';
    },
  }); // prettier-ignore
  const depot = h(
    'button',
    { class: 'btn grand', type: 'button', onclick: () => fichier.click() },
    icone('fichier'),
    t('accueil.deposer')
  );
  const boite = h('div', {
    class: 'entrees',
    ondragover: (e) => { e.preventDefault(); boite.classList.add('survol'); },
    ondragleave: () => boite.classList.remove('survol'),
    ondrop: async (e) => {
      e.preventDefault();
      boite.classList.remove('survol');
      for (const f of e.dataTransfer.files) await deposer(f);
    },
  }, h('a', { class: 'btn principal grand', href: '#/enregistrer' }, icone('micro'), t('accueil.enregistrer')), depot, fichier,
    h('p', { class: 'fin' }, t('accueil.formats', { h: etat.session.limites.audio_heures }))); // prettier-ignore
  return boite;
}

async function deposer(f) {
  const ext = f.name.split('.').pop().toLowerCase();
  const genre = NOTES.includes(ext) ? 'note' : ['sqlite', 'db', 'sqlite3'].includes(ext) ? 'meetily' : 'audio';
  const { extensions, audio_mo: mo } = etat.session.limites;
  if (genre === 'audio' && !extensions.includes(ext)) return annoncer(erreurLisible('format_non_pris_en_charge'));
  if (genre === 'audio' && f.size > mo * 1024 * 1024) return annoncer(erreurLisible('fichier_trop_grand'));
  if (!f.size) return annoncer(erreurLisible('fichier_vide'));
  // Date du fichier : une indication, que l'on corrige dans la réunion
  const d = new Date(f.lastModified);
  const date = [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
  try {
    await envois.deposer(f, genre, genre === 'audio' ? { date } : {});
  } catch (e) {
    annoncer(erreurLisible(e.code || 'stockage_refuse'));
  }
}

let remis = false; // « Plus tard », ou question déjà à l'écran

/** Sons partagés depuis une autre application : rien ne part sans accord, un autre site a pu les glisser là. */
async function proposerPartages() {
  if (remis) return;
  const tous = await partages.lister();
  if (!tous.length || remis) return;
  remis = true;
  const contenu = h('div', {}, h('p', {}, t('partage.texte', { espace: etat.espace.nom })),
    h('ul', {}, tous.map((x) => h('li', {}, x.fichier.name)))); // prettier-ignore
  const r = await dialogue(t('partage.titre'), contenu, [
    [t('partage.plusTard'), ''],
    [t('partage.ignorer'), 'non', 'danger'],
    [t('partage.envoyer'), 'oui', 'principal'],
  ]);
  // Déconnexion pendant la question : tout reste rangé
  if (!r || !etat.session || !etat.espace) return;
  for (const { cle, fichier } of tous) {
    if (r.valeur === 'oui') await deposer(fichier);
    await partages.oublier(cle);
  }
  remis = false;
}

async function abandonner(e) {
  const texte = t(e.micro ? 'micro.jeterTexte' : 'envoi.abandonnerTexte');
  const r = await dialogue(t('envoi.abandonnerTitre'), h('p', {}, texte), [
    [t('annuler'), ''],
    [t('envoi.abandonner'), 'oui', 'danger'],
  ]);
  if (r) await envois.supprimer(e);
}

/** Copie de l'enregistrement dans les fichiers de l'appareil, quoi que dise le serveur. */
async function garder(e) {
  const url = URL.createObjectURL(await envois.assembler(e));
  h('a', { href: url, download: e.nom }).click();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

async function fileLocale() {
  const tous = (await envois.lister()).filter((e) => e.pret);
  const coupes = await envois.interrompus();
  const lignes = coupes.map((e) =>
    h('li', { class: 'carte ligne' }, h('div', {}, h('strong', {}, e.nom), h('p', { class: 'fin' }, t('envoi.interrompu'))),
      h('div', { class: 'boutons' }, h('button', { class: 'btn', type: 'button', onclick: () => abandonner(e) }, t('supprimer')),
        h('button', { class: 'btn principal', type: 'button', onclick: () => envois.terminer(e) }, t('envoi.recuperer'))))); // prettier-ignore
  for (const e of tous) {
    const p = envois.avancement.get(e.id);
    lignes.push(
      h('li', { class: 'carte ligne' }, h('div', {}, h('strong', {}, e.nom),
        h('p', { class: e.erreur ? 'erreur' : 'fin' }, e.erreur ? erreurLisible(e.erreur) : p === undefined ? t('envoi.attente') : t('envoi.envoi')),
        p !== undefined && h('progress', { max: '1', value: String(p), 'aria-label': t('envoi.envoi') })),
        (e.erreur || p === undefined) && h('div', { class: 'boutons' },
          h('button', { class: 'btn', type: 'button', onclick: () => abandonner(e) }, t('envoi.abandonner')),
          e.micro && h('button', { class: 'btn', type: 'button', onclick: () => garder(e) }, t('envoi.garder')),
          e.erreur && h('button', { class: 'btn principal', type: 'button', onclick: () => envois.retenter(e) }, t('reessayer')))),
    ); // prettier-ignore
  }
  return lignes.length ? [h('h2', {}, t('envoi.titre')), h('ul', { class: 'liste' }, lignes)] : [];
}

function dessinerListe(zone, { reunions }) {
  if (!reunions.length) {
    zone.replaceChildren(
      h('div', { class: 'vide' }, h('h2', { id: 't-reunions' }, t('accueil.vide')), h('p', {}, t('accueil.videTexte')))
    );
    return;
  }
  zone.replaceChildren(
    h('h2', { id: 't-reunions' }, t('accueil.reunions')),
    h('ul', { class: 'liste' }, reunions.map((r) =>
      h('li', {}, h('a', { class: 'carte ligne', href: `#/reunion/${r.id}` },
        h('div', {}, h('strong', {}, r.titre), h('p', { class: 'fin' }, [dateLongue(r.date), r.projet, r.duree && duree(r.duree)].filter(Boolean).join(' · '))),
        etatDe(r))))),
  ); // prettier-ignore
}

export function etatDe(r) {
  if (r.etat === 'echec') return h('span', { class: 'etiquette rouge' }, t('etat.echec'));
  if (r.etat === 'transcription')
    return h('span', { class: 'etiquette' }, `${t('etat.transcription')} ${Math.round(r.avancement * 100)} %`);
  if (EN_COURS.includes(r.etat)) return h('span', { class: 'etiquette' }, t(`etat.${r.etat}`));
  if (r.erreur) return h('span', { class: 'etiquette rouge' }, t('reunion.incomplete'));
  if (r.a_valider) return h('span', { class: 'etiquette forte' }, t('etat.aValider', { n: r.a_valider }));
  return h('span', { class: 'etiquette' }, t('etat.prete'));
}

// --- Enregistrement ---

function enregistrer(zone) {
  const dessiner = () => zone.replaceChildren(...(micro.courant.actif ? pendant() : avant()));
  let minuteur;
  const dessinerLimite = () => (location.hash = '#/');
  addEventListener('hub:micro', dessiner);
  addEventListener('hub:limite', dessinerLimite);
  dessiner();
  const battre = () => {
    const c = document.getElementById('chrono');
    if (c && micro.courant.actif) {
      c.textContent = minutes(micro.ecoule());
      document.getElementById('niveau').value = micro.courant.pause ? 0 : micro.courant.niveau;
      // Sans redessiner l'écran : ni la place au clavier ni le nombre de moments marqués ne se perdent
      const alerte = micro.courant.sourd && !micro.courant.coupe ? t('micro.sourd') : '';
      const p = document.getElementById('sourd');
      if (p.textContent !== alerte) p.textContent = alerte;
    }
    minuteur = setTimeout(battre, 250);
  };
  battre();
  return () => {
    clearTimeout(minuteur);
    removeEventListener('hub:micro', dessiner);
    removeEventListener('hub:limite', dessinerLimite);
  };
}

let finEnCours = false;
async function finir(garder) {
  if (finEnCours) return;
  finEnCours = true;
  try {
    await micro.arreter(garder);
    location.hash = '#/';
  } catch (e) {
    annoncer(erreurLisible(e.code || 'stockage_refuse'));
  }
  finEnCours = false;
}

function avant() {
  const retour = h('a', { class: 'retour', href: '#/' }, icone('gauche'), t('nav.accueil'));
  if (!micro.possible())
    return [retour, h('h1', {}, t('micro.titre')), h('div', { class: 'vide', role: 'alert' }, h('p', {}, erreurLisible('micro_absent')))]; // prettier-ignore
  const erreur = h('p', { class: 'erreur', role: 'alert' });
  const titre = h('input', { name: 'titre', type: 'text', maxlength: '100', placeholder: t('micro.exemple') });
  const projet = h('input', { name: 'projet', type: 'text', maxlength: '80', list: 'projets' });
  const projets = h('datalist', { id: 'projets' });
  get(ici('/reunions')).then((d) => projets.append(...d.projets.map((p) => h('option', { value: p })))).catch(() => {}); // prettier-ignore
  const b = h('button', { class: 'btn principal grand rouge', type: 'submit' }, icone('micro'), t('micro.demarrer'));
  return [
    retour,
    h('h1', {}, t('micro.titre')),
    h('form', {
      class: 'carte',
      onsubmit: async (e) => {
        e.preventDefault();
        erreur.textContent = '';
        b.disabled = true;
        const f = Object.fromEntries(new FormData(e.target));
        const nom = f.titre.trim() || t('micro.sansTitre', { h: heureLocale() });
        try {
          await micro.demarrer({ titre: nom, projet: f.projet.trim(), langue: f.langue, date: jourLocal(), heure: heureLocale() }, nom.replace(/[\\/:*?"<>|]/g, '-').slice(0, 80), etat.session.limites.audio_min * 60); // prettier-ignore
        } catch (x) {
          erreur.textContent = erreurLisible(x.code || 'micro_absent');
          b.disabled = false;
        }
      },
    },
    h('div', { class: 'avis' }, icone('alerte'), h('div', {}, h('p', {}, h('strong', {}, t('micro.avis1'))), h('p', {}, t('micro.avis4')), h('p', {}, t('micro.avis2')), h('p', {}, t('micro.avis3')))),
    champ(t('micro.nom'), titre), champ(t('projet'), projet, t('micro.projetAide')), projets,
    champ(t('micro.langue'), choix('langue', [['', t('micro.auto')], ['fr', 'Français'], ['en', 'English']], etat.espace.langue)),
    h('p', { class: 'fin' }, t('micro.accord')), erreur, b),
  ]; // prettier-ignore
}

function pendant() {
  const { pause, erreur, coupe } = micro.courant;
  return [
    h('h1', {}, t(pause ? 'micro.enPause' : 'micro.enCours')),
    h('div', { class: 'carte micro' },
      h('p', { id: 'chrono', class: 'chrono', role: 'timer' }, minutes(micro.ecoule())),
      h('meter', { id: 'niveau', min: '0', max: '1', 'aria-label': t('micro.niveau') }),
      (erreur || coupe) && h('p', { class: 'erreur', role: 'alert' }, erreur ? erreurLisible(erreur) : t('micro.coupe')),
      h('p', { id: 'sourd', class: 'erreur', role: 'alert' }),
      h('p', { class: 'fin' }, t('micro.gardez')),
      h('button', { class: 'btn large', type: 'button', disabled: pause || !!coupe, onclick: (e) => {
        e.currentTarget.lastChild.textContent = t('micro.marques', { n: micro.marquer() });
        annoncer(t('micro.marque', { t: minutes(micro.ecoule()) }));
      } }, icone('marque'), h('span', {}, t('micro.marquer'))),
      h('div', { class: 'boutons' },
        h('button', { class: 'btn', type: 'button', onclick: micro.basculerPause, disabled: !!coupe }, t(pause ? 'micro.reprendre' : 'micro.pause')),
        h('button', { class: 'btn principal', type: 'button', onclick: () => finir(true) }, t('micro.terminer'))),
      h('button', { class: 'lien', type: 'button', onclick: async () => {
        const r = await dialogue(t('micro.jeter'), h('p', {}, t('micro.jeterTexte')), [[t('annuler'), ''], [t('micro.jeterOui'), 'oui', 'danger']]);
        if (r) await finir(false);
      } }, t('micro.jeter'))),
  ]; // prettier-ignore
}

export const relancer = (id) => api('POST', `/reunions/${id}/relancer`);
