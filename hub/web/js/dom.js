// Construction de l'interface sans jamais écrire de HTML : tout texte passe par textContent.

/** h('button', {class: 'btn', onclick: f}, 'Texte', autreElement) */
export function h(nom, props = {}, ...enfants) {
  const e = document.createElement(nom);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'value' || k === 'checked' || k === 'selected' || k === 'disabled') e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...enfants.flat(9).filter((x) => x !== null && x !== undefined && x !== false));
  return e;
}

const TRACES = {
  accueil: 'M3 11l9-8 9 8M5 9.5V21h5v-6h4v6h5V9.5',
  valider: 'M9 11l3 3 8-8M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h9',
  savoir: 'M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5v14zM4 19.5A2.5 2.5 0 0 0 6.5 22H20v-5',
  suivi: 'M8 2v4M16 2v4M3 9h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM8 14h5M8 18h8',
  admin: 'M4 6h10M18 6h2M4 12h2M10 12h10M4 18h8M16 18h4M14 4v4M6 10v4M12 16v4',
  micro: 'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v4',
  fichier: 'M12 16V4M7 9l5-5 5 5M4 16v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3',
  alerte: 'M12 3L2 20h20L12 3zM12 10v4M12 17v.5',
  theme: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z',
  compte: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  gauche: 'M15 5l-7 7 7 7',
  droite: 'M9 5l7 7-7 7',
  plus: 'M12 5v14M5 12h14',
  crayon: 'M4 20h4L19 9l-4-4L4 16v4zM13 7l4 4',
  marque: 'M6 3h12v18l-6-4-6 4V3z',
}; // prettier-ignore

export function icone(nom) {
  const ns = 'http://www.w3.org/2000/svg';
  const s = document.createElementNS(ns, 'svg');
  s.setAttribute('viewBox', '0 0 24 24');
  s.setAttribute('class', 'ico');
  s.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(ns, 'path');
  p.setAttribute('d', TRACES[nom]);
  s.append(p);
  return s;
}

/** Message bref, lu par les lecteurs d'écran. action : [libellé, fonction] */
let minuteur;
export function annoncer(texte, action) {
  document.getElementById('annonce').textContent = texte;
  document.querySelector('.bulle')?.remove();
  clearTimeout(minuteur);
  const fermer = () => bulle.remove();
  const bulle = h('div', { class: 'bulle' }, h('span', {}, texte),
    action && h('button', { class: 'lien', type: 'button', onclick: () => { fermer(); action[1](); } }, action[0])); // prettier-ignore
  document.body.append(bulle);
  minuteur = setTimeout(fermer, action ? 9000 : 5000);
}

/** Redessine une zone sans perdre la place de qui navigue au clavier : même bouton, sinon titre de sa partie. */
export function remplacer(zone, ...enfants) {
  const a = document.activeElement;
  const dedans = a !== zone && zone.contains(a);
  const cle = (x) => [x.closest('[id]')?.id, x.getAttribute('aria-label') || x.textContent].join('|');
  const voulue = dedans && cle(a); // lue avant : une fois détaché, l'élément n'a plus de parents
  const pareils = () => [...zone.querySelectorAll(a.tagName)].filter((x) => cle(x) === voulue);
  const rang = dedans && pareils().indexOf(a);
  const partie = dedans && a.closest('section')?.getAttribute('aria-labelledby');
  zone.replaceChildren(...enfants);
  if (!dedans) return;
  const memes = pareils().filter((x) => !x.disabled);
  const cible = memes[Math.min(rang, memes.length - 1)] || document.getElementById(partie) || zone.querySelector('h1, h2'); // prettier-ignore
  if (!cible) return;
  if (/^H\d$/.test(cible.tagName)) cible.tabIndex = -1;
  cible.focus({ preventScroll: true });
}

/** Boîte de dialogue native : focus piégé, Échap, retour au bouton d'origine. Rend la valeur du formulaire ou null. */
export function dialogue(titre, contenu, boutons) {
  return new Promise((rendre) => {
    const f = h('form', { method: 'dialog' }, h('h2', { id: 'dlg-titre' }, titre), contenu);
    const d = h('dialog', { 'aria-labelledby': 'dlg-titre' }, f);
    f.append(
      h('div', { class: 'boutons' },
        boutons.map(([texte, valeur, classe]) =>
          valeur === ''
            ? h('button', { class: 'btn', type: 'button', onclick: () => d.close('') }, texte) // jamais déclenché par Entrée
            : h('button', { class: `btn ${classe || ''}`, value: valeur, type: 'submit' }, texte))),
    ); // prettier-ignore
    d.addEventListener('close', () => {
      const v = d.returnValue;
      const donnees = Object.fromEntries(new FormData(f));
      d.remove();
      rendre(v ? { valeur: v, ...donnees } : null);
    });
    document.body.append(d);
    d.showModal();
  });
}

export function champ(libelle, controle, aide) {
  const id = controle.id || (controle.id = `c${Math.random().toString(36).slice(2, 9)}`);
  if (aide) controle.setAttribute('aria-describedby', `${id}-aide`);
  return h(
    'div',
    { class: 'champ' },
    h('label', { for: id }, libelle),
    controle,
    aide && h('p', { class: 'fin', id: `${id}-aide` }, aide)
  );
}

export function choix(nom, options, valeur, autres = {}) {
  return h(
    'select',
    { name: nom, ...autres },
    options.map(([v, texte]) => h('option', { value: v, selected: v === valeur }, texte))
  );
}
