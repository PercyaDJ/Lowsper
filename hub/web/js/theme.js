// Chargé avant l'affichage : le thème choisi s'applique sans éclair blanc.
(() => {
  try {
    const t = localStorage.getItem('hub.theme');
    if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
  } catch {
    // Stockage interdit : thème du système
  }
})();
