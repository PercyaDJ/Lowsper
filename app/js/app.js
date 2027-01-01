/*
 * Lowsper : contrôleur de l'interface.
 *
 * États : idle -> recording -> finishing -> done -> idle
 * Le moteur se prépare dès l'ouverture de la page, en arrière-plan. On peut lancer
 * l'enregistrement avant qu'il soit prêt : les segments attendent dans la file.
 */
(function () {
  'use strict';

  const L = window.Lowsper;
  // Texte de l'interface dans la langue choisie (i18n.js)
  const tr = (key, vars) => L.t(key, vars);
  // Les éléments de la mini-fenêtre changent de document : on garde des références directes.
  const cache = new Map();
  const $ = (id) => {
    let el = cache.get(id);
    if (!el || (!el.isConnected && document.getElementById(id))) {
      el = document.getElementById(id);
      // Élément déjà passé dans la mini-fenêtre avant sa première utilisation
      if (!el && window.LowsperApp && window.LowsperApp.pip) el = window.LowsperApp.pip.document.getElementById(id);
      if (el) cache.set(id, el);
    }
    return el;
  };

  const app = {
    state: 'idle',
    workers: [],
    engineReady: false,
    engineError: null,
    modelLabel: '',
    queue: [], // { source, seg }
    inFlight: 0,
    transcript: null,
    capture: null,
    pausedAt: null,
    timer: null,
    wakeLock: null,
    finalMarkdown: '',
  };
  window.LowsperApp = app; // utile pour le diagnostic et les tests

  // ---------------------------------------------------------------------------
  // Moteur
  // ---------------------------------------------------------------------------

  // État du moteur : gardé pour être réécrit si la langue de l'interface change
  function setEngine(state, key, vars) {
    app.engineStatus = { state, key, vars };
    $('engine').dataset.state = state;
    $('engine-text').textContent = tr(key, vars);
  }

  async function bootEngine() {
    const problem = checkBrowser();
    if (problem) {
      app.engineError = problem;
      setEngine('error', 'engine.incompatible');
      toast(problem, 10000);
      return;
    }
    const installed = self.LOWSPER_INSTALLED || [];
    if (!installed.length) {
      setEngine('idle', 'engine.toInstall');
      $('model-current').textContent = tr('set.noModel');
      showInstall();
      return;
    }
    try {
      const preferred = store.get('lowsper.model');
      const model = installed.find((m) => m.id === preferred) || installed[0];
      app.modelLabel = model.label;
      app.modelId = model.id;
      $('foot-model').textContent = modelLabel(model);
      renderModelSelect(installed, model.id);

      const assets = await L.loadAssets(
        (r) => setEngine('loading', 'engine.preparingPct', { pct: Math.round(r * 100) }),
        model.id
      );
      setEngine('loading', 'engine.starting');

      // Analyse audio : détection de parole (Silero) et empreintes vocales (WeSpeaker)
      if (assets.analysis) {
        try {
          // Deux analyseurs séparés : la détection de parole (temps réel, légère) ne doit jamais
          // attendre derrière le calcul des empreintes vocales (lourd). Sur un PC chargé, une file
          // commune retardait la détection de plusieurs minutes, et l'audio en attente était perdu.
          app.analyzer = new L.Analyzer({ ...assets.analysis, speaker: null });
          app.voiceAnalyzer = assets.analysis.speaker ? new L.Analyzer(assets.analysis) : null;
          await app.analyzer.ready;
          if (app.voiceAnalyzer) await app.voiceAnalyzer.ready.catch(() => (app.voiceAnalyzer = null));
        } catch (e) {
          console.warn('Analyse audio indisponible, repli sur la détection par volume', e);
          app.analyzer = null;
        }
      }
      // Moteurs : chaque moteur occupe un cœur du processeur pendant qu'il transcrit.
      // On en démarre quelques-uns ; d'autres sont ajoutés en renfort si du retard s'accumule.
      app.mainAssets = assets;
      app.limits = computeLimits(assets.device);
      for (let i = 0; i < app.limits.start; i++) app.workers.push(newWorker(assets));
      await Promise.all(app.workers.map((w) => w.ready));
      app.engineReady = true;
      setEngine('ready', 'engine.ready');
      pump();
      // Voie rapide de secours (Whisper base), si installé et si le modèle principal est plus lent
      const fastModel = installed.find((m) => m.id === 'whisper-base');
      if (fastModel && model.id !== 'whisper-base' && assets.device !== 'webgpu' && !assets.tiny) {
        L.loadAssets(null, fastModel.id)
          .then((fa) => {
            const w = newWorker(fa);
            app.fastWorkers.push(w);
            return w.ready;
          })
          .then(() => pump())
          .catch((e) => console.warn('Voie rapide indisponible', e));
      }
      // Première utilisation de ce modèle sur ce PC : mesure automatique de la vitesse
      const known = store.get('lowsper.speed.' + model.id);
      if (known) {
        try {
          const k = JSON.parse(known);
          $('speed-result').textContent = tr('speed.last', { pct: Math.round(k.load * 100) });
        } catch {}
      } else if (app.state !== 'recording') {
        speedTest(true);
      }
    } catch (err) {
      console.error(err);
      app.engineError = String(err.message || err);
      setEngine('error', 'engine.unavailable');
      toast(tr('start.engineFailed', { error: app.engineError }), 12000);
    }
  }

  // ---------------------------------------------------------------------------
  // Puissance de calcul
  //
  // Un moteur qui transcrit occupe un cœur à 100 %. Sur un portable à 6 cœurs / 12 fils qui fait
  // tourner en même temps Teams, Office, Outlook..., on limite le nombre de moteurs actifs :
  //   - économe    : 1 moteur ;
  //   - équilibrée : 1/4 des fils en temps normal, 1/3 en renfort si du retard s'accumule ;
  //   - maximale   : la moitié des fils.
  // Avec la carte graphique (WebGPU), un seul moteur suffit (le GPU traite les calculs en série).
  // ---------------------------------------------------------------------------

  app.fastWorkers = [];
  // Santé du moteur pendant la réunion : relances, passages impossibles à transcrire (audio gardé)
  app.health = { restarts: 0, retried: 0 };
  app.failed = [];
  app.running = new Set(); // passages en cours de transcription
  app.stats = { ok: 0, failed: 0 };
  // Journal technique (sur ce poste uniquement, sans aucun texte de réunion) : pour comprendre
  // un incident. Téléchargeable sur l'écran de fin.
  app.journalLines = [];
  function journal(type, data) {
    const line = new Date().toISOString().slice(11, 19) + ' ' + type + (data ? ' ' + JSON.stringify(data) : '');
    app.journalLines.push(line);
    if (app.journalLines.length > 5000) app.journalLines.splice(0, 1000);
  }
  document.addEventListener('visibilitychange', () => journal('onglet', { visible: !document.hidden }));
  window.addEventListener('error', (e) => journal('erreur-page', { message: String(e.message).slice(0, 200) }));
  app.finished = []; // réunions déjà terminées pendant cette session (enchaînement)
  app.drafts = []; // passages transcrits par la voie rapide, à améliorer
  app.blockSeq = 0;

  // Formule partagée avec la recommandation de l'écran de bienvenue (recommend.js)
  function computeLimits(device) {
    return L.Recommend.limits(
      navigator.hardwareConcurrency,
      navigator.deviceMemory,
      store.get('lowsper.power') || 'balanced',
      device
    );
  }

  function newWorker(assets) {
    const w = L.createTranscriber(assets);
    w.assets = assets;
    w.idle = true;
    w.jobs = 0;
    w.ready.catch(() => (w.broken = true));
    return w;
  }

  // Remplace un moteur en panne (ou usé) par un moteur neuf : mémoire remise à zéro.
  // La file d'attente garde l'audio : rien n'est perdu pendant le redémarrage (une vingtaine de s).
  function replaceWorker(w) {
    const pool = app.fastWorkers.includes(w) ? app.fastWorkers : app.workers;
    const i = pool.indexOf(w);
    if (i < 0) return;
    try {
      w.dispose();
    } catch {}
    const fresh = newWorker(w.assets);
    fresh.starting = true;
    pool[i] = fresh;
    app.health.restarts++;
    fresh.ready
      .then(() => {
        fresh.starting = false;
        pump();
      })
      .catch((e) => console.error('Redémarrage du moteur impossible', e));
  }

  // Renfort : démarre des moteurs supplémentaires (une vingtaine de secondes de préparation)
  function ensureWorkers(n) {
    while (app.workers.length < Math.min(n, app.limits.max)) {
      const w = newWorker(app.mainAssets);
      w.starting = true;
      app.workers.push(w);
      w.ready.then(() => {
        w.starting = false;
        pump();
      });
    }
  }

  // Un moteur est libre et rien n'attend : les blocs partent dès la fin d'une phrase
  function engineIdle() {
    return app.engineReady && app.queue.length === 0 && app.workers.some((w) => w.idle && !w.starting);
  }

  function checkBrowser() {
    if (!window.WebAssembly || !window.Worker || !window.Blob) {
      return tr('browser.tooOld');
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return tr('browser.noMic');
    }
    return null;
  }

  // File de transcription : le segment le plus ancien part vers le premier moteur libre.
  const FAST_AFTER = 15000; // un passage qui attend plus de 15 s part par la voie rapide

  function pump() {
    if (!app.engineReady) return updateQueue();
    // Ordre d'arrivée (numéro de passage) : deux réunions enchaînées ont chacune leur horloge
    app.queue.sort((a, b) => a.seg.id - b.seg.id);
    const backlog = app.queue.length;
    // Combien de moteurs principaux ont le droit de travailler en ce moment
    // Réunion terminée : le PC est libéré, la fin du transcript peut utiliser le renfort
    // Import d'un fichier : pas de réunion en cours, le PC peut aussi utiliser le renfort
    const allowed =
      backlog >= 2 || app.state === 'finishing' || app.state === 'importing' ? app.limits.boost : app.limits.normal;
    if (backlog >= 2) ensureWorkers(app.limits.boost);
    let busy = app.workers.filter((w) => !w.idle).length;

    for (const w of app.workers) {
      if (!app.queue.length || busy >= allowed) break;
      if (!w.idle || w.starting || w.broken) continue;
      busy++;
      run(w, app.queue.shift(), false);
    }
    // Voie rapide : le passage le plus ancien attend depuis trop longtemps
    for (const w of app.fastWorkers) {
      if (!w.idle || w.broken || !app.queue.length) continue;
      const oldest = app.queue[0];
      // Un fichier n'a pas de « direct » à tenir : la voie rapide ne ferait que doubler le travail
      if (oldest.transcript && oldest.transcript.meta.file) break;
      if (Date.now() - oldest.queuedAt < FAST_AFTER) break;
      run(w, app.queue.shift(), true);
    }
    // Rattrapage : en période calme, les passages « rapides » sont retranscrits avec le bon modèle
    if (!app.queue.length && app.drafts.length) {
      const limit = app.state === 'done' ? app.limits.boost : app.limits.normal;
      for (const w of app.workers) {
        if (!app.drafts.length || busy >= limit) break;
        if (!w.idle || w.starting || w.broken) continue;
        busy++;
        const d = app.drafts.shift();
        run(w, { ...d, seg: { ...d.seg, audio: d.keepDraft.slice() }, redo: true }, false);
      }
    }
    updateQueue();
  }

  // Délai maximal d'un passage : au-delà, le moteur est considéré bloqué et remplacé
  const jobTimeout = (job) => Math.max(180000, job.dur * 15000);

  function run(w, job, fast) {
    w.idle = false;
    w.jobs++;
    app.inFlight++;
    app.running.add(job);
    const t = job.transcript;
    // Une langue imposée, ou la liste où le moteur reconnaît celle du passage (languages.js)
    const lang = L.Languages.forEngine(t.meta.language);
    const tracker = job.source === 'others' ? t.tracker : null;
    job.dur = job.seg.audio.length / 16000;
    // L'audio du passage reste dans la file tant qu'il n'est pas transcrit : le moteur reçoit
    // une copie. Si le moteur tombe en panne, le passage est relancé au lieu d'être perdu.
    const mic = job.source === 'me' && !job.redo ? t.micVoice : null;
    const keep = (tracker || mic) && !job.redo ? job.seg.audio.slice() : null;
    const keepDraft = fast ? job.seg.audio.slice() : null;
    let timer;
    const watchdog = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(tr('err.notResponding'))), jobTimeout(job));
    });
    Promise.race([
      w.transcribe(
        job.seg.audio.slice(),
        lang,
        promptFor(t, job),
        (job.seg.map || []).map((m) => m.at)
      ),
      watchdog,
    ])
      .then(async (res) => {
        if (!fast) recordLoad(res.ms || 0, job.dur);
        if (job.redo) {
          t.replaceBlock(job.source, job.seg, res);
          return;
        }
        let voices = null;
        if (tracker) {
          try {
            voices = await tracker.label(keep, res.chunks, job.seg);
          } catch (e) {
            console.warn('Distinction des voix impossible pour ce passage', e);
          }
        }
        let embs = null;
        if (mic) {
          try {
            embs = await mic.embed(keep, res.chunks, job.seg);
          } catch (e) {
            console.warn('Empreinte du micro impossible pour ce passage', e);
          }
        }
        t.addSegment(job.source, job.seg, res, voices, {
          block: job.seg.id,
          draft: fast,
          embs,
        });
        if (tracker) regroupLive(t, tracker);
        if (fast)
          app.drafts.push({
            source: job.source,
            seg: { ...job.seg, audio: null },
            transcript: t,
            keepDraft,
          });
      })
      .then(() => {
        if (job.redo) return;
        t.markDone(job.source, job.seg);
        t.covered = t.covered || {};
        (t.covered[job.source] = t.covered[job.source] || []).push(...(job.seg.abs || []));
        app.stats.ok++;
      })
      .catch((err) => jobFailed(w, job, err))
      .finally(() => {
        clearTimeout(timer);
        app.running.delete(job);
        w.idle = true;
        app.inFlight--;
        pump();
      });
  }

  // Échec d'un passage : le moteur est remplacé (une panne de mémoire le laisse inutilisable),
  // le passage repart en tête de file. Après 3 essais, il est mis de côté avec son audio et
  // signalé dans le transcript ; « Réessayer » sur l'écran de fin le relance.
  function jobFailed(w, job, err) {
    console.error('Passage non transcrit, essai %d', (job.attempts || 0) + 1, err);
    journal('échec', {
      source: job.source,
      essai: (job.attempts || 0) + 1,
      erreur: String((err && err.message) || err).slice(0, 200),
    });
    app.stats.failed++;
    replaceWorker(w);
    job.attempts = (job.attempts || 0) + 1;
    app.health.retried++;
    if (job.redo) {
      // Retranscription d'un passage « rapide » : la version rapide reste en place
      if (job.attempts < 3)
        app.drafts.push({
          ...job,
          seg: { ...job.seg, audio: null },
          keepDraft: job.seg.audio,
        });
      return;
    }
    if (job.attempts < 3) {
      app.queue.unshift(job);
    } else {
      app.failed.push(job);
      job.transcript.markGap(job.source, job.seg);
      if (app.state === 'recording') notice(tr('rec.gap'));
    }
  }

  // Corrections apprises (« Mira Bello » -> « Mirabelle »), conservées comme les réglages
  function learnedFixes() {
    try {
      const v = JSON.parse(store.get('lowsper.fixes') || '[]');
      return Array.isArray(v) ? v.filter((x) => Array.isArray(x) && x.length === 2) : [];
    } catch {
      return [];
    }
  }

  // Retient une correction (mal reconnu -> bonne écriture) ; le bon mot rejoint le glossaire.
  // Retourne false si la saisie est incomplète.
  function learnFix(wrong, right) {
    wrong = String(wrong || '').trim();
    right = String(right || '')
      .trim()
      .replace(/[*_`[\]]/g, '');
    if (!wrong || !right || wrong.toLowerCase() === right.toLowerCase()) return false;
    const fixes = learnedFixes().filter(([w]) => w.toLowerCase() !== wrong.toLowerCase());
    fixes.push([wrong, right]);
    store.set('lowsper.fixes', JSON.stringify(fixes.slice(-200)));
    // Le bon mot rejoint le glossaire : Whisper l'écrira directement la prochaine fois
    const terms = $('glossary')
      .value.split(/[,;\n]+/)
      .map((x) => x.trim())
      .filter(Boolean);
    if (!terms.some((x) => x.toLowerCase() === right.toLowerCase())) {
      terms.push(right);
      $('glossary').value = terms.join(', ');
      store.set('lowsper.glossary', $('glossary').value);
    }
    renderFixes();
    return true;
  }

  // Paramètres : ajouter une correction à l'avance, sans attendre la fin d'une réunion
  function addFixFromSettings() {
    if (!learnFix($('set-fix-wrong').value, $('set-fix-right').value)) return;
    $('set-fix-wrong').value = '';
    $('set-fix-right').value = '';
    $('set-fix-wrong').focus();
  }

  // Écran de fin : corriger dans le transcript et retenir pour la suite
  function applyFix() {
    const t = app.transcript;
    const wrong = $('fix-wrong').value.trim();
    const right = $('fix-right')
      .value.trim()
      .replace(/[*_`[\]]/g, '');
    if (!t || !learnFix(wrong, right)) return;
    const n = t.replaceEverywhere(wrong, right);
    refreshNote(t);
    $('fix-wrong').value = '';
    $('fix-right').value = '';
    $('fix-wrong').focus();
    renderSuspects();
    toast(tr('done.fixResult', { n }), 6000);
    // Copie dans le dossier Lowsper (clic = geste de l'utilisateur)
    L.Settings.save({ interactive: true })
      .then(renderSaved)
      .catch(() => {});
  }

  // Écran de fin : noms propres probables à vérifier, un clic pré-remplit la correction
  function renderSuspects() {
    const box = $('fix-suspects');
    box.replaceChildren();
    if (!app.transcript) return;
    const words = app.transcript.suspectWords();
    if (words.length) {
      const label = document.createElement('span');
      label.className = 'suspects-label';
      label.textContent = tr('done.suspects');
      box.appendChild(label);
    }
    for (const w of words) {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = w;
      b.addEventListener('click', () => {
        $('fix-wrong').value = w;
        $('fix-right').focus();
      });
      box.appendChild(b);
    }
  }

  function renderFixes() {
    const fixes = learnedFixes();
    const box = $('fix-chips');
    box.replaceChildren();
    for (const [wrong, right] of fixes) {
      const chip = document.createElement('span');
      chip.className = 'fix-chip';
      chip.textContent = `${wrong} → ${right}`;
      const del = document.createElement('button');
      del.type = 'button';
      del.title = tr('set.fixForget');
      del.setAttribute('aria-label', tr('set.fixForget') + ' : ' + wrong);
      del.textContent = '×';
      del.addEventListener('click', () => {
        store.set('lowsper.fixes', JSON.stringify(learnedFixes().filter(([w]) => w !== wrong)));
        renderFixes();
      });
      chip.appendChild(del);
      box.appendChild(chip);
    }
    if (!fixes.length) {
      const none = document.createElement('span');
      none.className = 'fine';
      none.textContent = tr('set.fixesNone');
      box.appendChild(none);
    }
    if ($('v-fixes')) renderSettingsValues();
  }

  // Langues parlées cochées (languages.js : lit aussi l'ancien réglage « lowsper.language »)
  function spokenLanguages() {
    return L.Languages.read((k) => store.get(k));
  }

  /** Langues de la réunion : un modèle qui ne devine pas la langue (tinyasr) n'en a qu'une. */
  function meetingLanguages() {
    const model = (self.LOWSPER_INSTALLED || []).find((m) => m.id === app.modelId);
    const spoken = spokenLanguages();
    return model && model.languages ? [L.Tinyasr.pickLanguage(spoken, model.languages)] : spoken;
  }

  /**
   * Un modèle limité à quelques langues (tinyasr) refuse une réunion dont aucune langue cochée n'est
   * connue de lui, et prévient si une partie seulement l'est : il écrirait des mots sans rapport.
   */
  function languagesReady() {
    const model = (self.LOWSPER_INSTALLED || []).find((m) => m.id === app.modelId);
    const spoken = spokenLanguages();
    const used = meetingLanguages();
    const missing = model && model.languages ? spoken.filter((c) => !used.includes(c)) : [];
    if (!missing.length) return true;
    const names = (codes) => codes.map((c) => tr('lang.' + c)).join(', ');
    const vars = { model: modelLabel(model), known: names(model.languages), langs: names(missing) };
    const none = L.unsupportedLanguages(model, spoken).length === spoken.length;
    toast(tr(none ? 'start.langNone' : 'start.langSome', vars), 9000);
    return !none;
  }

  function selectedVocab() {
    return (store.get('lowsper.vocab') || '').split(',').filter((id) => id && L.Vocabulary.PRESETS[id]);
  }

  // Contexte donné à Whisper : vocabulaires métier, nom de la réunion et glossaire (vocabulary.js).
  // Plusieurs langues parlées : un contexte par langue, le moteur prend celui de la langue
  // reconnue (les termes d'une liste espagnole n'aident pas un passage en français).
  function promptFor(t) {
    const build = L.promptBuilder(app.assets);
    const one = (lang) => build({ vocab: t.promptVocab(lang), title: t.meta.title, glossary: t.meta.glossary });
    const langs = t.spokenLanguages();
    if (langs.length === 1) return one(langs[0]);
    const byLang = {};
    for (const lang of langs) byLang[lang] = one(lang);
    return byLang;
  }

  // Regroupement des voix en cours de réunion (toutes les 45 s environ) : l'affichage en
  // direct converge vers le bon nombre d'intervenants au lieu d'accumuler des voix provisoires.
  function regroupLive(t, tracker) {
    if (app.state !== 'recording' || tracker.items.length < 20) return;
    if (Date.now() - (tracker.regroupedAt || 0) < 45000) return;
    tracker.regroupedAt = Date.now();
    try {
      t.applyVoiceMap(tracker.finalize({ maxSegments: 240 }));
    } catch (e) {
      console.warn('Regroupement des voix en direct impossible', e);
    }
  }

  // Vérifie régulièrement l'âge des passages en attente (voie rapide)
  setInterval(() => {
    if (app.queue.length) pump();
  }, 3000);

  // Charge du moteur : temps de calcul / durée d'audio, sur les derniers passages
  app.loadSamples = [];
  app.behindSince = null;
  function recordLoad(ms, dur) {
    app.loadSamples.push({ ms, dur: dur || 1, at: Date.now() });
    if (app.loadSamples.length > 12) app.loadSamples.shift();
  }
  function engineLoad() {
    const s = app.loadSamples;
    if (!s.length) return null;
    const ms = s.reduce((n, x) => n + x.ms, 0);
    const dur = s.reduce((n, x) => n + x.dur, 0);
    return ms / 1000 / dur / Math.max(1, app.limits ? app.limits.normal : app.workers.length);
  }

  function pendingCount() {
    return app.queue.length + app.inFlight;
  }

  function updateQueue() {
    const n = pendingCount();
    let text = '';
    if (app.state === 'recording') {
      if (!app.engineReady && !app.engineError) text = tr('queue.preparing');
      else if (n === 0) text = tr('queue.upToDate');
      else if (n === 1) text = tr('queue.one');
      else text = tr('queue.many', { n });
      const load = engineLoad();
      if (load != null) text += tr('queue.load', { pct: Math.round(load * 100) });
      // Retard durable : le PC ne suit pas le rythme de la réunion
      if (n >= 4) {
        app.behindSince = app.behindSince || Date.now();
        if (Date.now() - app.behindSince > 120000 && !app.warnedSlow) {
          app.warnedSlow = true;
          notice(tr('rec.slow'));
        }
      } else {
        app.behindSince = null;
      }
    }
    app.queueText = text;
    if (app.state === 'recording') renderChecks();
    if (app.state === 'finishing') {
      $('finish-text').textContent = !app.engineReady
        ? tr('finish.preparing')
        : n > 1
          ? tr('finish.left', { n })
          : tr('finish.last');
    }
  }

  // ---------------------------------------------------------------------------
  // Démarrage
  // ---------------------------------------------------------------------------

  async function start() {
    if (app.state !== 'idle' || $('start').disabled) return;
    if (app.engineError && !app.engineReady) {
      toast(tr('start.engineDown', { error: app.engineError }), 8000);
      return;
    }
    if (!languagesReady()) return;
    const withOthers = $('with-others').checked && !!navigator.mediaDevices.getDisplayMedia;
    app.othersWanted = withOthers;
    $('start').disabled = true;

    // 1. Partage d'écran EN PREMIER : le navigateur exige qu'il suive directement le clic.
    let others = null;
    let othersError = null;
    if (withOthers) {
      try {
        // Après un échec du son de tout l'ordinateur : son de toutes les applications (§51), ou
        // fenêtre de choix ouverte sur les onglets
        others = await L.getSystemAudio((app.lastShareMode = shareMode()));
        rememberSurface(others);
      } catch (err) {
        othersError = err;
        journal('partage-son', {
          erreur: err && (err.code || err.name),
          message: String((err && err.message) || err).slice(0, 120),
        });
      }
    }

    // 2. Micro
    let mic = null;
    let micError = null;
    try {
      mic = await L.getMicrophone();
    } catch (err) {
      micError = err;
    }

    if (!mic && !others) {
      $('start').disabled = false;
      toast(
        micError && micError.name === 'NotAllowedError'
          ? tr('start.micDenied')
          : tr('start.noSource', { error: (micError || othersError || {}).message || tr('start.unknownError') }),
        9000
      );
      return;
    }

    L.Transcript.clearSaved();
    $('recover').hidden = true;
    app.warnedSlow = false;
    app.behindSince = null;
    app.loadSamples = [];
    app.transcript = createTranscript($('title').value.trim(), parseInt($('people').value, 10));
    $('meet-title').value = app.transcript.meta.title;
    resetQuickNote();

    app.capture = new L.Capture(
      (source, seg) => {
        const t = app.transcript;
        seg.id = ++app.blockSeq;
        const abs = L.speechIntervals ? L.speechIntervals(seg) : []; // temps de la capture
        shiftSeg(seg, t.meta.offset); // horodatage relatif au début de CETTE réunion
        seg.abs = abs;
        journal('bloc', { source, s: +(seg.speech || 0).toFixed(1) });
        // Moments où les participants parlent (pour reconnaître l'écho au micro, en fin de réunion)
        if (source === 'others' && L.speechIntervals) t.othersBusy.push(...L.speechIntervals(seg));
        app.queue.push({ source, seg, transcript: t, queuedAt: Date.now() });
        t.markQueued(source, seg);
        pump();
      },
      {
        analyzer: app.analyzer,
        emitEarly: engineIdle,
        recorders: (app.recorders = {}),
      }
    );
    await app.capture.init();
    if (mic) attachSource('me', mic);
    app.micTrack = mic ? mic.getAudioTracks()[0] : null;
    setMuted(false);
    if (others) attachSource('others', others);
    watchSound(others);

    setState('recording');
    journal('début', {
      modèle: app.modelId,
      puissance: store.get('lowsper.power') || 'balanced',
      moteurs: app.workers.length,
      coeurs: navigator.hardwareConcurrency,
      memoire_go: navigator.deviceMemory,
      micro: !!mic,
      micro_essai: mic && mic._lowsperAttempt,
      participants: !!others,
      son_traitement_coupe: others ? !!others._lowsperProcessed : null,
      navigateur: navigator.userAgent.slice(0, 120),
    });
    app.lastHealth = 0;
    app.warnedLag = false;
    renderLive();
    // Après quelques réunions, le mode d'emploi se replie (il reste à un clic)
    store.set('lowsper.meetings', String((Number(store.get('lowsper.meetings')) || 0) + 1));
    // Comme un appel Teams : Lowsper se réduit tout de suite en mini-fenêtre, si le navigateur
    // l'autorise encore (le clic sur « Démarrer » compte comme geste pendant quelques secondes).
    if (store.get('lowsper.opt.autopip') !== '0' && navigator.userActivation && navigator.userActivation.isActive) {
      openPip({ quiet: true });
    }
    setMeter('me', mic ? 'on' : 'off');
    setMeter('others', others ? 'on' : 'off');
    labelAddSound(others);
    if (!mic) notice(tr('rec.noMic'));
    else if (withOthers && !others) explainOthersError(othersError);
    else if (!withOthers) notice(tr('rec.micOnly'));

    app.timer = setInterval(tick, 100);
    requestWakeLock();
  }

  // Nouveau transcript de réunion, avec ses propres outils (voix, écho, couverture)
  function createTranscript(title, people, offset) {
    const t = new L.Transcript({
      title,
      startedAt: Date.now(),
      language: meetingLanguages(),
      glossary: $('glossary').value.trim(),
      vocab: selectedVocab(),
      fixes: learnedFixes(),
      model: app.modelLabel,
      sources: [],
      offset: offset || 0,
      profile: L.Notes.current().id, // profil de sortie choisi à l'accueil
      noteLang: L.i18n.lang(), // langue de la note : celle de l'interface au début de la réunion
      highlights: store.get('lowsper.opt.highlights') !== '0', // compte rendu extractif (extract.js)
    });
    L.Transcript.current = t; // seule la réunion en cours est sauvegardée pour la récupération
    t.onChange(renderLive);
    t.onChange(renderDrafts);
    t.onChange(() => {
      if (app.state !== 'done' || !app.gapsShown || t !== app.transcript) return;
      refreshNote(t);
      renderGaps();
    });
    // Micro = une seule personne (vous) : votre voix sert à reconnaître l'écho des haut-parleurs
    if (app.voiceAnalyzer) t.micVoice = new L.MicVoice(app.voiceAnalyzer);
    t.othersBusy = [];
    if (app.voiceAnalyzer && $('distinguish').checked) {
      t.tracker = new L.SpeakerTracker(app.voiceAnalyzer);
      // Nombre de personnes indiqué (vous compris) : les autres voix sont au plus n - 1
      if (people >= 2) {
        t.tracker.expected = Math.min(29, people - 1);
        t.meta.people = people;
      }
    }
    return t;
  }

  // ---------------------------------------------------------------------------
  // Import de fichiers audio (dictaphone, téléphone, enregistrement fait ailleurs)
  //
  // Même chaîne que le direct : découpage par la détection de parole, file de transcription,
  // moteurs, distinction des voix, glossaire et corrections. Différences : la détection de parole
  // n'a pas de délai (rien ne presse, rien n'est sauté), la voie rapide est inutile, et le décodage
  // attend que la file se vide (mémoire bornée, même pour plusieurs heures).
  // ---------------------------------------------------------------------------
  const FILE_AHEAD = 6; // passages d'avance au plus dans la file pendant un import

  function createFileTranscript(file, people, title) {
    const t = new L.Transcript({
      title: title || file.name.replace(/\.[^.]+$/, ''),
      startedAt: Date.now(),
      language: meetingLanguages(),
      glossary: $('glossary').value.trim(),
      vocab: selectedVocab(),
      fixes: learnedFixes(),
      model: app.modelLabel,
      sources: ['others'],
      offset: 0,
      file: {
        name: file.name,
        size: file.size,
        modifiedAt: file.lastModified || null,
        recordedAt: null,
        duration: 0,
      },
      profile: L.Notes.current().id,
      noteLang: L.i18n.lang(),
      highlights: store.get('lowsper.opt.highlights') !== '0',
    });
    t.othersBusy = [];
    if (app.voiceAnalyzer && $('distinguish').checked) {
      t.tracker = new L.SpeakerTracker(app.voiceAnalyzer);
      // Dans un enregistrement, toutes les personnes sont « de l'autre côté » : pas de « vous » au micro
      if (people >= 1) {
        t.tracker.expected = Math.min(30, people);
        t.meta.people = people;
      }
    }
    return t;
  }

  async function importFiles(list) {
    const files = [...list].filter((f) => f && f.size > 0);
    if (!files.length || (app.state !== 'idle' && app.state !== 'done')) return;
    if (app.engineError && !app.engineReady) {
      toast(tr('start.engineDown', { error: app.engineError }), 8000);
      return;
    }
    if (!languagesReady()) return;
    if (app.state === 'done') reset();
    L.Transcript.clearSaved();
    $('recover').hidden = true;
    const people = parseInt($('people').value, 10);
    // Le nom de réunion saisi ne vaut que pour un fichier seul ; sinon, chacun garde le sien
    const title = files.length === 1 ? $('title').value.trim() : '';
    app.imports = files.map((file) => ({ file, status: 'waiting' }));
    app.importAbort = new AbortController();
    app.finished = [];
    app.failed = [];
    setState('importing');
    requestWakeLock();
    renderImport();
    const done = [];
    for (const item of app.imports) {
      if (app.importAbort.signal.aborted) {
        item.status = 'cancelled';
        continue;
      }
      item.status = 'running';
      renderImport();
      try {
        const t = await transcribeFile(item, people, title, app.importAbort.signal);
        item.status = 'done';
        done.push(t);
        await exportNote(t);
        t.markSaved();
      } catch (e) {
        item.status = e && e.code === 'ABORT' ? 'cancelled' : 'failed';
        item.error = (e && e.message) || String(e);
        journal('import-échec', {
          format: item.meta && item.meta.format,
          erreur: item.error.slice(0, 200),
        });
      }
      renderImport();
    }
    releaseWakeLock();
    const failures = app.imports.filter((i) => i.status === 'failed');
    if (!done.length) {
      setState('idle');
      if (failures.length)
        toast(failures.map((i) => tr('import.failure', { name: i.file.name, error: i.error })).join('\n'), 12000);
      else toast(tr('import.cancelledToast'), 4000);
      return;
    }
    // Écran de fin : le dernier fichier transcrit ; les autres restent téléchargeables
    const t = done.pop();
    app.finished = done;
    app.transcript = t;
    L.Transcript.current = t;
    app.finalMarkdown = noteOf(t).content;
    app.doneFailures = failures.map((i) => ({ name: i.file.name, error: i.error }));
    openDone(t);
    renderExport(t);
    renderPrompts();
    renderSuspects();
    renderGaps();
    renderFinished();
    setState('done');
  }

  async function transcribeFile(item, people, title, signal) {
    const t = createFileTranscript(item.file, people, title);
    app.transcript = t;
    L.Transcript.current = t;
    item.t = t;
    item.startedAt = Date.now();
    item.decoded = 0; // secondes de son décodées
    item.ratio = 0; // part du fichier lue
    const analyzer = app.analyzer;
    const VAD_ID = 'fichier';
    if (analyzer) await analyzer.reset(VAD_ID).catch(() => {});
    const segmenter = new L.Segmenter(
      (seg) => {
        seg.id = ++app.blockSeq;
        seg.abs = L.speechIntervals ? L.speechIntervals(seg) : [];
        app.queue.push({
          source: 'others',
          seg,
          transcript: t,
          queuedAt: Date.now(),
        });
        t.markQueued('others', seg);
        pump();
      },
      {
        vad: analyzer ? { run: (samples) => analyzer.vad(VAD_ID, samples) } : null,
        vadTimeout: null,
      }
    );
    const tick = setInterval(() => renderImportProgress(item), 500);
    try {
      for await (const chunk of L.AudioFile.decode(item.file, {
        signal,
        onInfo: (meta) => {
          item.meta = meta;
          if (meta.recordedAt) t.meta.file.recordedAt = meta.recordedAt;
          journal('import', {
            format: meta.format,
            méthode: meta.method,
            durée_min: meta.duration ? Math.round(meta.duration / 60) : null,
          });
        },
        onProgress: (r) => (item.ratio = r),
      })) {
        await segmenter.push(chunk, false);
        item.decoded += chunk.length / L.AUDIO_RATE;
        // Mémoire bornée : le décodage attend que la transcription rattrape son retard
        while (pendingFor(t) > FILE_AHEAD && !signal.aborted) await new Promise((r) => setTimeout(r, 200));
        if (signal.aborted)
          throw Object.assign(new Error(tr('import.aborted')), {
            code: 'ABORT',
          });
      }
      await segmenter.flush();
      t.meta.file.duration = item.decoded;
      t.meta.endedAt = Date.now();
      t.markUnsaved();
      item.ratio = 1;
      // Fin de la transcription, annulable à tout moment (la finalisation n'attend plus rien ensuite)
      await new Promise((resolve, reject) => {
        const wait = () => {
          if (signal.aborted)
            reject(
              Object.assign(new Error(tr('import.aborted')), {
                code: 'ABORT',
              })
            );
          else if (pendingFor(t) === 0) resolve();
          else setTimeout(wait, 200);
        };
        wait();
      });
      await finalizeMeeting(t, (text) => (item.step = text));
      if (signal.aborted)
        throw Object.assign(new Error(tr('import.aborted')), {
          code: 'ABORT',
        });
      return t;
    } catch (e) {
      // Annulation ou échec : les passages en attente de ce fichier sont retirés de la file
      app.queue = app.queue.filter((j) => j.transcript !== t);
      throw e;
    } finally {
      clearInterval(tick);
    }
  }

  // Avancement : la part du fichier déjà transcrite (tout ce qui précède le plus ancien passage
  // encore en attente), et une estimation du temps restant d'après le rythme observé.
  function renderImportProgress(item) {
    if (app.state !== 'importing' || !item.t) return;
    const t = item.t;
    let frontier = item.decoded;
    for (const j of [...app.queue, ...app.running]) if (j.transcript === t) frontier = Math.min(frontier, j.seg.start);
    const total =
      item.meta && item.meta.duration
        ? Math.max(item.meta.duration, item.decoded)
        : item.ratio > 0.02
          ? item.decoded / item.ratio
          : 0;
    const ratio = total ? Math.min(1, frontier / total) : 0;
    const pct = Math.round(ratio * 100);
    $('import-bar').style.width = pct + '%';
    $('import-progress').setAttribute('aria-valuenow', String(pct));
    const elapsed = (Date.now() - item.startedAt) / 1000;
    let text = item.step && item.ratio >= 1 && pendingFor(t) === 0 ? item.step : tr('import.pct', { pct });
    if (total) text += tr('import.position', { at: L.formatTime(frontier), total: L.formatTime(total) });
    if (ratio > 0.03 && elapsed > 20 && ratio < 1) {
      const left = (elapsed / ratio) * (1 - ratio);
      text += tr('import.left', { left: left < 90 ? Math.round(left) + ' s' : Math.round(left / 60) + ' min' });
    }
    $('import-text').textContent = text;
  }

  function renderImport() {
    const list = app.imports || [];
    const i = list.findIndex((x) => x.status === 'running');
    const current = i >= 0 ? list[i] : null;
    $('import-current').textContent = current
      ? current.file.name + (list.length > 1 ? tr('import.ofFiles', { i: i + 1, n: list.length }) : '')
      : '';
    if (current) {
      $('import-bar').style.width = '0%';
      $('import-progress').setAttribute('aria-valuenow', '0');
      $('import-text').textContent = tr('import.reading');
    }
    const box = $('import-list');
    box.replaceChildren();
    for (const x of list) {
      const li = document.createElement('li');
      if (x === current) li.className = 'current';
      if (x.status === 'failed') li.className = 'error';
      const name = document.createElement('span');
      name.textContent = x.file.name;
      const st = document.createElement('span');
      st.className = 'st';
      st.textContent =
        x.status === 'failed' ? tr('import.failedWith', { error: x.error }) : tr('import.status.' + x.status);
      li.append(name, st);
      box.appendChild(li);
    }
    $('import-list').hidden = list.length < 2 && !list.some((x) => x.status === 'failed');
  }

  // Temps de la réunion en cours (la capture continue d'une réunion à l'autre quand on enchaîne)
  function meetingNow() {
    return app.capture ? app.capture.now() - ((app.transcript && app.transcript.meta.offset) || 0) : 0;
  }

  app.meetingNow = () => meetingNow(); // tests

  function shiftSeg(seg, off) {
    if (!off) return;
    seg.start -= off;
    seg.end -= off;
    if (seg.map) for (const m of seg.map) m.t -= off;
  }

  /**
   * « Réunion suivante » : la réunion en cours se termine et la suivante commence aussitôt, avec le
   * même partage d'écran et le même micro (aucune fenêtre à revalider, aucun temps mort). La
   * réunion terminée est finalisée en arrière-plan puis enregistrée dans les Téléchargements.
   */
  async function chainNext() {
    if (app.state !== 'recording' || app.chaining) return;
    app.chaining = true;
    try {
      const old = app.transcript;
      flushQuickNote(); // une note en cours de frappe appartient à la réunion qui se termine
      if (app.capture.paused) togglePause();
      // Les paroles en cours appartiennent encore à la réunion qui se termine
      await app.capture.cut();
      const cut = app.capture.now();
      old.meta.endedAt = Date.now();
      old.meta.endAbs = cut;
      app.transcript = createTranscript('', NaN, cut);
      old.markUnsaved(); // proposée au prochain lancement si le navigateur se ferme avant sa note
      $('meet-title').value = '';
      resetQuickNote();
      for (const id of Object.keys(app.capture.sources))
        if (!app.transcript.meta.sources.includes(id)) app.transcript.meta.sources.push(id);
      app.pausedAt = null;
      renderLive();
      toast(tr('rec.chained'), 6000);
      finalizeMeeting(old)
        .then(() => {
          // Le son brut de la réunion terminée n'est plus utile : mémoire libérée
          for (const rec of Object.values(app.recorders || {})) rec.trim(old.meta.endAbs);
          app.finished.push(old);
          return exportNote(old).then((ex) => {
            old.markSaved();
            toast(
              tr('rec.chainedSaved', {
                title: old.meta.title,
                where: ex.where === 'dossier' ? tr('where.folder', { folder: ex.folder }) : tr('where.downloads'),
              }),
              7000
            );
          });
        })
        .catch((e) => console.error('Finalisation de la réunion précédente', e));
    } finally {
      app.chaining = false;
    }
  }

  /**
   * Rattrapage d'une réunion : relit le son brut reçu (en mémoire), repère la parole qu'aucun
   * passage transcrit ne couvre, la confirme avec le détecteur de parole et l'envoie au moteur.
   * Retourne le nombre de passages ajoutés.
   */
  async function sweepMeeting(t) {
    const recs = app.recorders || {};
    const from = t.meta.offset || 0;
    const to = t.meta.endAbs || from;
    let added = 0;
    for (const [source, rec] of Object.entries(recs)) {
      const covered = ((t.covered && t.covered[source]) || []).slice();
      for (const p of t.meta.pauses || []) covered.push([p.from + from, p.to + from]); // pauses voulues
      const regions = [];
      for (let w = from; w < to; w += 300) {
        const we = Math.min(to, w + 300);
        regions.push(...L.findUncovered(rec.read(w, we), w, covered));
      }
      // Confirmation par le détecteur de parole (évite de transcrire bruits, clics, musique)
      const speech = [];
      for (const r of regions) {
        const audio = rec.read(r.from, r.to);
        let keep = true;
        if (app.analyzer) {
          try {
            await app.analyzer.reset('rattrapage');
            const probs = await app.analyzer.vad('rattrapage', audio.subarray(0, Math.floor(audio.length / 512) * 512));
            const voiced = Array.from(probs).filter((p) => p > 0.4).length;
            keep = voiced >= Math.max(8, probs.length * 0.2);
          } catch {}
        }
        if (keep) speech.push({ ...r, audio });
      }
      // Passages regroupés en blocs de 22 s de parole au plus, comme en direct
      let block = null;
      const flush = () => {
        if (!block) return;
        const total = block.parts.reduce((n, p) => n + p.audio.length, 0) + 4800 * (block.parts.length - 1);
        const audio = new Float32Array(total);
        const map = [];
        let off = 0;
        block.parts.forEach((p, i) => {
          if (i) off += 4800; // 0,3 s de silence entre deux passages
          map.push({ at: off / 16000, t: p.from - from });
          audio.set(p.audio, off);
          off += p.audio.length;
        });
        const seg = {
          id: ++app.blockSeq,
          start: block.parts[0].from - from,
          end: block.parts[block.parts.length - 1].to - from,
          audio,
          speech: block.speech,
          map,
          abs: block.parts.map((p) => [p.from, p.to]),
        };
        app.queue.push({
          source,
          seg,
          transcript: t,
          queuedAt: Date.now(),
          sweep: true,
        });
        t.markQueued(source, seg);
        t.meta.recovered = (t.meta.recovered || 0) + seg.speech;
        added++;
        block = null;
      };
      for (const r of speech) {
        if (block && (block.speech + r.speech > 22 || r.from - block.parts[block.parts.length - 1].to > 30)) flush();
        if (!block) block = { parts: [], speech: 0 };
        block.parts.push(r);
        block.speech += r.speech;
      }
      flush();
    }
    journal('rattrapage', {
      passages: added,
      secondes: Math.round(t.meta.recovered || 0),
    });
    pump();
    return added;
  }

  // Passages encore à transcrire pour une réunion donnée
  function pendingFor(t) {
    let n = app.queue.filter((j) => j.transcript === t).length;
    for (const j of app.running) if (j.transcript === t && !j.redo) n++;
    return n;
  }

  /**
   * Termine une réunion : attend ses derniers passages, regroupe les voix, retire l'écho reconnu
   * à la voix. Utilisé à la fin (« Terminer ») et en arrière-plan quand on enchaîne.
   */
  async function finalizeMeeting(t, onStep) {
    const settled = () =>
      new Promise((resolve) => {
        const check = () =>
          (pendingFor(t) === 0 && app.engineReady) || app.engineError ? resolve() : setTimeout(check, 200);
        check();
      });
    await settled();
    // Rattrapage : la parole présente dans le son reçu mais jamais transcrite (détection en retard,
    // moteur en panne, PC saturé...) est retrouvée et transcrite maintenant.
    // Fichier importé : la détection de parole n'a pas de délai, rien n'a pu échapper en route
    if (!t.meta.file) {
      try {
        if (onStep) onStep(tr('finish.sweep'));
        const n = await sweepMeeting(t);
        if (n) {
          if (onStep) onStep(tr('finish.sweepN', { n }));
          await settled();
        }
      } catch (e) {
        console.warn('Rattrapage impossible', e);
        journal('rattrapage-erreur', {
          erreur: String(e.message || e).slice(0, 200),
        });
      }
    }
    if (t.tracker) {
      if (onStep) onStep(tr('finish.voices'));
      await new Promise((r) => setTimeout(r, 30)); // laisse l'affichage se mettre à jour
      try {
        const tracker = t.tracker;
        t.applyVoiceMap(tracker.finalize());
        // Voix mémorisées : reconnaissance automatique des intervenants déjà nommés
        if (app.memory.enabled && app.memory.count && tracker.centroids) {
          const present = new Map([...tracker.centroids].filter(([v]) => t.lines.some((l) => l.voice === v)));
          t.meta.recognized = [];
          for (const [voice, name] of app.memory.match(present)) {
            t.nameVoice(voice, name);
            t.meta.recognized.push(voice);
          }
        }
      } catch (e) {
        console.warn('Regroupement final des voix impossible', e);
      }
    }
    // Écho des haut-parleurs reconnu à la voix (micro = vous seul)
    try {
      t.meta.echoRemoved = t.removeVoiceEcho(t.micVoice, t.othersBusy);
    } catch (e) {
      console.warn('Filtrage de l’écho par la voix impossible', e);
    }
    t.emit();
  }

  function attachSource(id, stream, add) {
    const count = add ? app.capture.addInput(id, stream) : (app.capture.attach(id, stream), 1);
    if (!app.transcript.meta.sources.includes(id)) app.transcript.meta.sources.push(id);
    const track = stream.getAudioTracks()[0];
    if (track) {
      track.addEventListener('ended', () => {
        if (app.state !== 'recording' || !app.capture || !app.capture.sources[id]) return;
        // Plusieurs sons partagés (§48) : seul celui qui s'arrête est retiré
        if (app.capture.removeInput(id, stream) > 0) {
          toast(tr('rec.soundRemoved'));
          return;
        }
        setMeter(id, 'off');
        notice(id === 'others' ? tr('rec.othersStopped') : tr('rec.micStopped'), id);
      });
    }
    return count;
  }

  // Un son de plus pour la réunion (onglet d'une vidéo présentée, autre fenêtre), additionné aux
  // sons déjà partagés (decision.md §48). Nécessite un clic : appelé depuis le bouton.
  async function addOthers() {
    if (app.state !== 'recording' || !app.capture) return;
    try {
      // Le son de toutes les applications exclut ce navigateur : on ajoute alors un onglet
      const mode = shareMode() === 'screen' ? 'screen' : 'tab';
      const stream = await L.getSystemAudio((app.lastShareMode = mode));
      rememberSurface(stream);
      const n = attachSource('others', stream, true);
      setMeter('others', 'on');
      $('rec-notice').hidden = true;
      toast(tr('rec.soundAdded', { n }));
    } catch (err) {
      journal('partage-son', {
        erreur: err && (err.code || err.name),
        message: String((err && err.message) || err).slice(0, 120),
      });
      explainOthersError(err);
    }
  }

  /**
   * « Ajouter un onglet » quand le son de toutes les applications est capté (il exclut ce
   * navigateur : une visio ou une vidéo dans un de ses onglets s'ajoute d'un clic), sinon
   * « Ajouter un son ».
   */
  function labelAddSound(stream) {
    const tab = !!(stream && stream._lowsperRestricted);
    const b = $('others-add');
    b.textContent = tr(tab ? 'meet.addTab' : 'meet.addSound');
    b.title = tr(tab ? 'meet.addTabSub' : 'meet.addSoundSub');
  }

  function explainOthersError(err) {
    let msg;
    app.othersStartFailed = false;
    app.othersOffer = 'tab';
    app.othersOffers = null;
    if (err && err.code === 'NO_AUDIO') {
      msg = tr('rec.noAudio');
    } else if (err && err.name === 'NotAllowedError') {
      msg = tr('rec.shareCancelled');
    } else if (
      err &&
      (err.name === 'NotReadableError' || err.name === 'OverconstrainedError' || err.name === 'AbortError')
    ) {
      // Le son de l'ordinateur n'a pas pu s'ouvrir. Si le navigateur sait exclure son propre son,
      // il copie alors le son de chaque application au lieu de la sortie son de Windows, qui est
      // ce qui échoue (casque surround, decision.md §51) : c'est le chemin proposé en premier et
      // retenu pour les réunions suivantes. Sinon, comme avant : l'onglet et le strict minimum.
      app.othersStartFailed = true;
      if (app.lastShareMode !== 'apps' && L.canRestrictOwnAudio()) {
        store.set('lowsper.share.surface', 'apps');
        app.othersOffer = 'apps';
        msg = tr('rec.othersStartFailedApps', { error: err.message || err.name });
      } else {
        store.set('lowsper.share.surface', 'tab');
        app.othersOffer = 'tab';
        msg = tr('rec.othersStartFailed', { error: err.message || err.name });
      }
    } else {
      msg = tr('rec.othersFailed', { error: (err && err.message) || tr('start.unknownError') });
    }
    notice(msg, 'others');
  }

  // Relance du partage audio en cours de réunion (nécessite un clic : on est dans un handler)
  // Retient la surface qui a marché : un écran ou une fenêtre qui donne le son rétablit le choix
  // par défaut ; un onglet garde la présélection des onglets.
  function rememberSurface(stream) {
    if (!stream) return;
    journal('partage-son', {
      essai: stream._lowsperAttempt,
      surface: stream._lowsperSurface,
      sans_navigateur: !!stream._lowsperRestricted,
      ok: true,
    });
    // Le son de toutes les applications n'est retenu que quand du son est vraiment passé
    // (heardSound, decision.md §55) : une piste ouverte peut rester muette selon le PC. Le son du
    // système retenu de cette façon ('system') n'est pas remplacé par la simple ouverture.
    if (stream._lowsperAttempt === 'apps') return;
    const pref = store.get('lowsper.share.surface');
    if ((stream._lowsperSurface === 'monitor' || stream._lowsperSurface === 'window') && pref !== 'system')
      store.set('lowsper.share.surface', 'screen');
  }

  /**
   * Suivi du son du partage principal (decision.md §55) : le chemin est retenu dès que du son y
   * passe ; s'il reste muet SOUND_MUTED_S secondes, les autres chemins sont proposés, une fois.
   */
  function watchSound(stream) {
    app.sound = stream ? { attempt: stream._lowsperAttempt, heard: false, offered: false } : null;
    app.othersOffers = null;
  }

  function checkSound() {
    const s = app.sound;
    const c = s && app.capture.soundCheck('others');
    if (!c || app.capture.paused) return;
    if (c.heard && !s.heard) {
      s.heard = true;
      const learned = L.Meeting.soundLearned(s.attempt, app.windows11, L.canRestrictOwnAudio());
      if (learned) {
        store.set('lowsper.share.surface', learned);
        store.set('lowsper.sound.verified', learned);
        renderSoundCheck();
      }
      journal('partage-son', { essai: s.attempt, son: 'entendu', retenu: learned });
    }
    if (L.Meeting.soundMuted({ attempt: s.attempt, heard: s.heard, elapsedS: c.elapsedS, offered: s.offered })) {
      s.offered = true;
      journal('partage-son', { essai: s.attempt, son: 'muet', secondes: Math.round(c.elapsedS) });
      app.othersOffers = L.Meeting.soundOffers(s.attempt, L.canRestrictOwnAudio());
      notice(tr('rec.soundMuted'), 'others');
    }
  }

  /**
   * Façon de demander le son de la réunion. Sous Windows 11, quand le navigateur sait exclure son
   * propre son, le son de toutes les applications d'emblée : il ne passe pas par la sortie son de
   * Windows, qui échoue avec certains casques, et évite tout message d'erreur (decision.md §52).
   * Sinon, ce qui a marché ou échoué sur ce PC.
   */
  function shareMode() {
    const pref = store.get('lowsper.share.surface');
    // Son du système retenu parce qu'il a laissé passer du son sur ce PC (decision.md §55)
    if (pref === 'system') return 'screen';
    if (L.canRestrictOwnAudio() && pref !== 'tab' && (pref === 'apps' || app.windows11)) return 'apps';
    return pref === 'tab' ? 'tab' : 'screen';
  }
  // Windows 11 ? Connu à l'avance (la demande de partage doit suivre le clic sans attendre)
  app.windows11 = false;
  L.isWindows11().then((yes) => (app.windows11 = yes));

  async function retryOthers(mode) {
    try {
      app.lastShareMode = mode === 'tab' || mode === 'apps' ? mode : app.othersStartFailed ? 'simple' : 'screen';
      const stream = await L.getSystemAudio(app.lastShareMode);
      rememberSurface(stream);
      attachSource('others', stream);
      watchSound(stream);
      setMeter('others', 'on');
      $('rec-notice').hidden = true;
      labelAddSound(stream);
      toast(tr('rec.othersCaptured'));
    } catch (err) {
      journal('partage-son', {
        erreur: err && (err.code || err.name),
        message: String((err && err.message) || err).slice(0, 120),
      });
      explainOthersError(err);
    }
  }

  function notice(text, retryFor) {
    const el = $('rec-notice');
    el.textContent = text;
    if (retryFor === 'others' && navigator.mediaDevices.getDisplayMedia) {
      // Deux chemins : l'onglet de la visio (son pris dans le navigateur, quel que soit le casque),
      // ou l'écran entier et les fenêtres d'application (son passé par Windows)
      const label = { apps: 'rec.shareApps', tab: 'rec.shareTab', screen: 'rec.shareSystem' };
      const offers = app.othersOffers
        ? app.othersOffers.map((m) => [label[m], m])
        : app.othersOffer === 'apps'
          ? [
              ['rec.shareApps', 'apps'],
              ['rec.shareTab', 'tab'],
            ]
          : [
              ['rec.shareTab', 'tab'],
              ['rec.shareOthers', 'screen'],
            ];
      for (const [key, mode] of offers) {
        const b = document.createElement('button');
        b.textContent = tr(key);
        b.dataset.mode = mode;
        b.addEventListener('click', () => retryOthers(mode));
        el.appendChild(b);
      }
    }
    el.hidden = false;
  }

  // Source captée ('on') ou non ('off') ; l'heure de la dernière parole entendue
  function setMeter(id, mode) {
    app.src = app.src || {};
    app.heard = app.heard || {};
    app.src[id] = mode;
    app.heard[id] = Date.now();
    renderChecks();
  }

  /** Retard du texte : âge en secondes du plus ancien passage de la réunion encore à transcrire. */
  app.textDelay = () => textDelay(); // diagnostic et tests
  function textDelay() {
    const t = app.transcript;
    let oldest = Infinity;
    for (const j of [...app.queue, ...app.running])
      if (j.transcript === t && !j.redo && j.queuedAt) oldest = Math.min(oldest, j.queuedAt);
    return oldest === Infinity ? 0 : (Date.now() - oldest) / 1000;
  }

  // Écrit une ligne du contrôle d'état seulement si elle change (appelée dix fois par seconde)
  function setRow(id, state, status, title) {
    const row = $('row-' + id);
    if (row.dataset.state !== state) row.dataset.state = state;
    const el = $(id + '-status');
    if (el.textContent !== status) el.textContent = status;
    if (title != null && row.title !== title) row.title = title;
  }

  /** Contrôle d'état en langage simple : micro, son de la réunion, texte écrit (meeting.js). */
  function renderChecks() {
    if (app.state !== 'recording' || !app.capture) return;
    const src = app.src || {};
    const c = L.Meeting.checks({
      me: src.me,
      others: src.others,
      othersWanted: app.othersWanted,
      othersSilentMs: Date.now() - ((app.heard && app.heard.others) || 0),
      paused: app.capture.paused,
      micMuted: !!app.micMuted,
      engineReady: app.engineReady,
      engineError: app.engineError,
      delayS: textDelay(),
    });
    setRow('me', c.me.state, tr(c.me.key));
    setRow('others', c.others.state, tr(c.others.key));
    setRow('text', c.text.state, tr(c.text.key, c.text.vars), app.queueText);
    $('others-fix').hidden = !c.others.fix || !navigator.mediaDevices.getDisplayMedia;
    // Mini-barre : icône orange et explication au survol
    const mini = $('mini-others-row');
    const warn = c.others.state === 'warn';
    mini.classList.toggle('warn', warn);
    const miniTitle = warn ? tr(c.others.key) + ' ' + tr('meet.fixShort') : tr('meet.sound');
    if (mini.title !== miniTitle) mini.title = miniTitle;
  }

  // ---------------------------------------------------------------------------
  // Pendant l'enregistrement
  // ---------------------------------------------------------------------------

  function tick() {
    if (!app.capture) return;
    checkSound();
    // Minutes:secondes, comme la maquette ; les heures seulement au-delà d'une heure
    const full = L.formatTime(meetingNow());
    const short = full.startsWith('00:') ? full.slice(3) : full.replace(/^0/, '');
    $('timer').textContent = short;
    $('mini-timer').textContent = short;
    // Santé toutes les 30 s : retard de la détection de parole, file d'attente
    const now = Date.now();
    if (now - (app.lastHealth || 0) > 30000) {
      app.lastHealth = now;
      const lag = Math.max(...['me', 'others'].map((id) => app.capture.lag(id)), 0);
      const vadTimeouts = Object.values(app.capture.sources).reduce((n, e) => n + (e.segmenter.vadTimeouts || 0), 0);
      journal('santé', {
        retard_s: Math.round(lag),
        file: app.queue.length,
        en_cours: app.inFlight,
        vad_lent: vadTimeouts,
        ok: app.stats.ok,
        échecs: app.stats.failed,
        mémoire_mo: performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1e6) : undefined,
      });
      if (lag > 30 && !app.warnedLag) {
        app.warnedLag = true;
        notice(tr('rec.lag'));
      }
    }
    for (const id of ['me', 'others']) {
      const on = !!app.capture.sources[id];
      const w = on ? Math.round(app.capture.level(id) * 100) + '%' : '0';
      $(id + '-level').style.width = w;
      $('mini-' + id).style.width = w;
      // Dernière parole entendue (la pause ne compte pas comme un silence)
      if (on && (app.capture.paused || app.capture.isSpeaking(id))) app.heard[id] = now;
    }
    renderChecks();
  }

  function renderPauseLabels(paused) {
    const label = paused ? tr('rec.resume') : tr('rec.pause');
    $('pause').querySelector('.lbl').textContent = label;
    $('mini-pause').setAttribute('aria-label', label);
    $('mini-pause').title = label;
    $('rec-label').textContent = paused ? tr('rec.paused') : tr('rec.recording');
    $('mini-state').title = paused ? tr('rec.paused') : tr('rec.recording');
  }

  /**
   * Couper le micro, comme dans la visio (decision.md §53) : la piste du micro ne donne plus que
   * du silence (track.enabled), donc rien n'est transcrit, ni en direct ni au rattrapage de fin de
   * réunion. Le son de la réunion continue d'être capté.
   */
  function setMuted(muted) {
    app.micMuted = !!muted && !!app.micTrack;
    if (app.micTrack) app.micTrack.enabled = !app.micMuted;
    const b = $('mic-mute');
    b.hidden = !app.micTrack;
    b.setAttribute('aria-pressed', String(app.micMuted));
    b.textContent = tr(app.micMuted ? 'meet.unmute' : 'meet.mute');
    b.title = tr(app.micMuted ? 'meet.unmuteTitle' : 'meet.muteTitle');
    $('row-me').classList.toggle('muted', app.micMuted);
    const m = $('mini-mute');
    m.setAttribute('aria-pressed', String(app.micMuted));
    m.title = tr(app.micMuted ? 'meet.unmuteTitle' : 'meet.muteTitle');
    m.setAttribute('aria-label', m.title);
    if (app.transcript) journal('micro', { coupe: app.micMuted });
    renderChecks();
  }
  app.setMuted = setMuted; // tests

  function togglePause() {
    if (!app.capture) return;
    const paused = !app.capture.paused;
    app.capture.setPaused(paused);
    if (paused) {
      app.pausedAt = meetingNow();
    } else if (app.pausedAt != null) {
      app.transcript.addPause(app.pausedAt, meetingNow());
      app.pausedAt = null;
    }
    renderPauseLabels(paused);
    for (const id of ['pause', 'mini-pause', 'rec-status', 'mini-state']) $(id).classList.toggle('paused', paused);
    renderChecks();
  }

  // ---------------------------------------------------------------------------
  // Notes rapides (lot C2) : tapées pendant la réunion, reprises dans la note (« Vos notes »)
  // avec l'heure de leur première frappe. Rien ne passe par le moteur : le direct n'est pas touché.
  // ---------------------------------------------------------------------------
  app.qnStart = null; // heure de la réunion à la première frappe de la note en cours

  function resetQuickNote() {
    $('qn-input').value = '';
    app.qnStart = null;
    $('qn-status').textContent = '';
    renderQuickNotes();
  }

  /** Ajoute la note en cours de frappe, s'il y en a une. Retourne la note ajoutée, ou null. */
  function flushQuickNote() {
    const text = $('qn-input').value;
    if (!app.transcript || !text.trim()) return null;
    const note = app.transcript.addNote(app.qnStart != null ? app.qnStart : meetingNow(), text);
    $('qn-input').value = '';
    app.qnStart = null;
    renderQuickNotes();
    return note;
  }

  function renderQuickNotes() {
    const box = $('qn-list');
    const list = (app.transcript && app.transcript.meta.notes) || [];
    const frag = document.createDocumentFragment();
    for (const n of list) {
      const li = document.createElement('li');
      const time = L.formatTime(n.t);
      const t = document.createElement('span');
      t.className = 't';
      t.textContent = time;
      const txt = document.createElement('span');
      txt.className = 'txt';
      txt.textContent = n.text;
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'linkish';
      del.textContent = tr('qn.remove');
      del.setAttribute('aria-label', tr('qn.removeLabel', { t: time }));
      del.addEventListener('click', () => {
        app.transcript.removeNote(n);
        renderQuickNotes();
        $('qn-input').focus();
      });
      li.append(t, txt, del);
      frag.appendChild(li);
    }
    box.replaceChildren(frag);
    box.hidden = !list.length;
    box.scrollTop = box.scrollHeight;
  }

  function renderLive() {
    if (!app.transcript || app.state === 'idle') return;
    const box = $('live');
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
    const paras = app.transcript.paragraphs().slice(-60);
    if (!paras.length) {
      box.innerHTML = '';
      const p = document.createElement('p');
      p.className = 'placeholder';
      p.textContent = tr('rec.placeholder');
      box.appendChild(p);
      return;
    }
    const frag = document.createDocumentFragment();
    for (const para of paras) {
      const p = document.createElement('p');
      if (para.draft) {
        p.className = 'draft';
        p.title = tr('rec.draftTitle');
      }
      const t = document.createElement('span');
      t.className = 't';
      t.textContent = L.formatTime(para.start);
      const s = document.createElement('span');
      s.className = 's ' + para.source;
      s.textContent = tr('rec.speaker', { name: app.transcript.speakerName(para) });
      p.append(t, s, document.createTextNode(para.text));
      frag.appendChild(p);
    }
    box.replaceChildren(frag);
    if (nearBottom) box.scrollTop = box.scrollHeight;
  }

  // ---------------------------------------------------------------------------
  // Fin de réunion
  // ---------------------------------------------------------------------------

  async function stop() {
    if (app.state !== 'recording') return;
    flushQuickNote(); // ce que vous étiez en train de taper n'est pas perdu
    if (app.capture.paused && app.pausedAt != null) {
      app.transcript.meta.pauses.push({ from: app.pausedAt, to: meetingNow() });
      app.pausedAt = null;
    }
    app.transcript.meta.endedAt = Date.now();
    app.transcript.meta.endAbs = app.capture.now();
    app.transcript.markUnsaved(); // jusqu'à l'enregistrement de la note (§75)
    clearInterval(app.timer);
    // Rien ne doit empêcher de terminer : chaque étape est protégée
    try {
      if (app.pip) closePip();
    } catch (e) {
      console.warn('Fermeture de la mini-fenêtre', e);
      app.pip = null;
    }
    setState('finishing');
    try {
      // termine les segments en cours -> file d'attente (10 s au plus)
      await Promise.race([app.capture.stop(), new Promise((r) => setTimeout(r, 10000))]);
    } catch (e) {
      console.warn('Arrêt de la capture', e);
    }
    app.capture = null;
    releaseWakeLock();
    pump();

    journal('fin', {
      durée_min: Math.round(((app.transcript.meta.endAbs || 0) - (app.transcript.meta.offset || 0)) / 60),
    });
    await finalizeMeeting(app.transcript, (text) => ($('finish-text').textContent = text));
    journal('couverture', app.transcript.coverageSummary());
    await showDone(app.transcript);
  }

  /** Écran de fin d'une réunion terminée, ou retrouvée après une fermeture : la note est enregistrée. */
  async function showDone(t) {
    app.finalMarkdown = noteOf(t).content;
    app.doneFailures = [];
    openDone(t);
    renderExport(t);
    renderPrompts();
    renderSuspects();
    renderGaps();
    renderFinished();
    setState('done');
    renderDrafts();
    await exportNote(t);
    if (t.export.where) t.markSaved();
    if (app.transcript === t) renderExport(t);
  }

  // Écran de fin : résumé de la réunion ou du fichier (réécrit si la langue change)
  function renderDoneInfo() {
    const t = app.transcript;
    if (!t) return;
    renderDoneHead(t);
    const paras = t.paragraphs().length;
    const cov = t.coverageSummary();
    // Réunion retrouvée après une fermeture : la fin manque, et on ne sait pas toujours combien
    const covered = t.meta.interrupted
      ? tr(t.meta.file ? 'done.fileInterrupted' : 'done.interrupted', {
          at: L.formatTime(t.meta.file ? t.meta.file.duration : 0),
          missing: cov.missing >= 1 ? Math.round(cov.missing) : 0,
        })
      : cov.missing < 1
        ? tr('done.allCovered')
        : '';
    if (t.meta.file) {
      const failures = app.doneFailures || [];
      $('done-info').textContent =
        tr('done.file', { name: t.meta.file.name, dur: L.formatTime(t.meta.file.duration), n: paras }) +
        covered +
        (failures.length
          ? tr('done.filesFailed', {
              n: failures.length,
              list: failures.map((f) => tr('done.fileFailed', f)).join(tr('done.listSep')),
            })
          : '');
      return;
    }
    const minutes = Math.max(1, Math.round((t.meta.endedAt - t.meta.startedAt) / 60000));
    const echo = t.meta.echoRemoved || 0;
    $('done-info').textContent =
      tr('done.meeting', { min: minutes, n: paras }) +
      covered +
      (t.meta.recovered >= 1 ? tr('done.recovered', { s: Math.round(t.meta.recovered) }) : '') +
      (echo ? tr('done.echo', { n: echo }) : '');
  }

  // Écran de fin : titre, puis « Aujourd'hui, 10:02 · 12 minutes · 5 personnes »
  function renderDoneHead(t) {
    const loc = L.i18n.locale();
    const parts = [];
    if (t.meta.file) {
      $('done-title').textContent = t.meta.title || t.meta.file.name;
      parts.push(tr('done.minutes', { n: Math.max(1, Math.round(t.meta.file.duration / 60)) }));
    } else {
      $('done-title').textContent = t.meta.title || tr('meeting.untitled');
      const d = new Date(t.meta.startedAt);
      const time = d.toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' });
      parts.push(
        d.toDateString() === new Date().toDateString()
          ? tr('done.today', { time })
          : d.toLocaleDateString(loc, { day: 'numeric', month: 'long', year: 'numeric' }) + ', ' + time
      );
      parts.push(tr('done.minutes', { n: Math.max(1, Math.round((t.meta.endedAt - t.meta.startedAt) / 60000)) }));
    }
    // Nombre de personnes : seulement si les voix ont été distinguées (sinon, inconnu)
    const paras = t.paragraphs();
    const others = paras.some((p) => p.source === 'others');
    if (!others || t.hasVoices()) {
      const n = (paras.some((p) => p.source === 'me') ? 1 : 0) + t.voiceOrder().length;
      if (n) parts.push(tr('done.people', { n }));
    }
    $('done-sub').textContent = parts.join(tr('done.subSep'));
  }

  // Écran de fin : suivi de la retranscription des passages « rapides »
  function renderDrafts() {
    const t = app.transcript;
    const box = $('drafts');
    if (!t || app.state !== 'done') return;
    const n = t.draftCount();
    if (n) {
      box.textContent = tr('done.drafts', { n });
      box.hidden = false;
      app.improvedPending = true;
    } else if (app.improvedPending) {
      app.improvedPending = false;
      refreshNote(t);
      app.draftsDone = true;
      box.textContent = t.export && t.export.where === 'dossier' ? tr('done.draftsFolder') : tr('done.draftsDownload');
      box.hidden = false;
    } else {
      box.hidden = !t.meta.quick;
      if (t.meta.quick) box.textContent = tr('done.quick', { n: t.meta.quick });
    }
  }

  // Écran de fin : réunions enchaînées plus tôt dans la session (nouveau téléchargement possible)
  function renderFinished() {
    const box = $('finished-list');
    box.replaceChildren();
    for (const t of app.finished) {
      const b = document.createElement('button');
      b.type = 'button';
      const d = new Date(t.meta.startedAt);
      b.textContent =
        (t.meta.title || tr('meeting.untitled')) +
        ' · ' +
        d.toLocaleTimeString(L.i18n.locale(), { hour: '2-digit', minute: '2-digit' });
      b.title = tr('done.downloadAgain');
      b.addEventListener('click', () => {
        const n = noteOf(t);
        download(n.content, n.name);
      });
      box.appendChild(b);
    }
    $('finished').hidden = !app.finished.length;
  }

  // Écran de fin : passages que le moteur n'a pas pu transcrire (audio gardé en mémoire)
  function renderGaps() {
    const t = app.transcript;
    if (!t || app.state !== 'done') return;
    const gaps = (t.meta.gaps || []).length;
    const pending = app.failed.length;
    if (gaps) {
      const cov = t.coverageSummary();
      $('gaps-text').textContent = tr('done.gaps', { n: gaps, s: Math.round(cov.missing) });
      $('gaps-retry').hidden = !pending;
      $('gaps').hidden = false;
    } else if (app.gapsShown) {
      $('gaps-text').textContent = tr('done.gapsAll');
      $('gaps-retry').hidden = true;
      $('gaps').hidden = false;
    } else {
      $('gaps').hidden = true;
    }
    if (gaps) app.gapsShown = true;
  }

  function retryGaps() {
    const jobs = app.failed.splice(0);
    for (const j of jobs) {
      j.attempts = 0;
      app.queue.push(j);
    }
    $('gaps-retry').hidden = true;
    $('gaps-text').textContent = tr('done.retrying');
    pump();
  }

  /** Ouvre l'écran de fin sur un transcript : en-tête, texte lisible, consigne du profil. */
  function openDone(t) {
    app.aiChoice = null;
    app.summaryCopied = false;
    app.editingVoice = null;
    renderSummaryButton();
    renderDoneInfo();
    renderDoneText();
    $('done-text').scrollTop = 0;
  }

  // Écran de fin : le texte lisible (plus de Markdown brut), et le renommage des voix directement
  // sur les répliques. Un clic sur « Intervenant 2 » le remplace par un champ ; le nom change
  // partout, la note est réécrite, et la mémoire des voix l'apprend quand la saisie est validée.
  function renderDoneText() {
    const t = app.transcript;
    if (!t) return;
    // Jamais pendant une saisie : le champ serait perdu. Le texte est redessiné à la fin.
    if (app.editingVoice != null) return void (app.doneTextStale = true);
    app.doneTextStale = false;
    const box = $('done-lines');
    const frag = document.createDocumentFragment();
    let renamable = false;
    for (const para of t.paragraphs()) {
      const p = document.createElement('div');
      p.className = 'done-line' + (para.source === 'me' ? ' me' : '') + (para.draft ? ' draft' : '');
      if (para.draft) p.title = tr('rec.draftTitle');
      const head = document.createElement('div');
      head.className = 'done-who';
      if (para.source === 'others' && para.voice != null) renamable = true;
      const chip = makeChip(t, para);
      const time = document.createElement('span');
      time.className = 'done-time';
      time.textContent = L.formatTime(para.start);
      head.append(chip, time);
      p.dataset.source = para.source;
      p.dataset.start = para.start;
      p.dataset.end = para.end;
      if (t.meta.highlights !== false && !para.draft) {
        const add = document.createElement('button');
        add.type = 'button';
        add.className = 'cr-add';
        add.textContent = '+';
        const label = tr('cr.addLabel', { name: t.speakerName(para), t: L.formatTime(para.start) });
        add.setAttribute('aria-label', label);
        add.title = tr('cr.addTitle');
        add.addEventListener('click', () => openCrAdd(t, para));
        head.append(add);
      }
      const text = document.createElement('p');
      text.textContent = para.text;
      p.append(head, text);
      frag.appendChild(p);
    }
    box.replaceChildren(frag);
    $('done-hint').hidden = !renamable;
    renderCr();
  }

  // Écran de fin : le compte rendu de la note, montré avant le texte et relu sur place. Chaque
  // retrait ou ajout réécrit la note ; sans relecture, la note reste celle des règles seules.
  function renderCr() {
    const t = app.transcript;
    if (!t) return;
    const shown = t.meta.highlights !== false;
    $('done-cr').hidden = $('copy-cr').hidden = !shown;
    if (!shown) return;
    const box = $('done-cr-list');
    box.replaceChildren();
    const found = t.highlights();
    $('copy-cr').disabled = !found.length;
    $('done-cr-intro').hidden = !found.length;
    if (!found.length) {
      const none = document.createElement('p');
      none.textContent = tr('cr.none');
      box.append(none);
    }
    for (const kind of L.Extract.KINDS) {
      const items = found.filter((f) => f.kind === kind);
      if (!items.length) continue;
      const title = document.createElement('h4');
      title.textContent = tr('cr.' + kind);
      const list = document.createElement('ul');
      for (const f of items) {
        const li = document.createElement('li');
        const see = document.createElement('button');
        see.type = 'button';
        see.className = 'cr-see';
        see.title = tr('cr.see');
        const who = document.createElement('span');
        who.className = 'fine';
        who.textContent = `${f.speaker} · ${L.formatTime(f.start)}`;
        see.append(f.text, who);
        see.addEventListener('click', () => showPassage(t, f));
        const drop = document.createElement('button');
        drop.type = 'button';
        drop.className = 'linkish';
        drop.textContent = tr('cr.remove');
        drop.setAttribute('aria-label', tr('cr.removeLabel', { text: f.text }));
        drop.addEventListener('click', () => {
          app.crUndo = { t, review: t.meta.review };
          t.dropHighlight(f);
          refreshNote(t, { text: false });
          renderCr();
          $('done-cr-title').focus();
        });
        li.append(see, drop);
        list.append(li);
      }
      box.append(title, list);
    }
    if (app.crUndo && app.crUndo.t === t) {
      const undo = document.createElement('button');
      undo.type = 'button';
      undo.id = 'cr-undo';
      undo.className = 'linkish';
      undo.textContent = tr('cr.undo');
      undo.addEventListener('click', () => {
        t.restoreReview(app.crUndo.review);
        app.crUndo = null;
        refreshNote(t, { text: false });
        renderCr();
        $('done-cr-title').focus();
      });
      box.append(undo);
    }
  }

  /** Deux personnes parlent parfois à la même heure : le passage est reconnu à son texte, puis à son heure. */
  function showPassage(t, { start, text }) {
    const source = t.sentenceKey(start, text).split('|')[0];
    const rows = [...document.querySelectorAll('#done-lines .done-line')];
    const near = rows.filter((r) => Number(r.dataset.start) <= start && start <= Number(r.dataset.end));
    const same = near.filter((r) => r.lastElementChild.textContent.includes(text));
    const row = same.find((r) => r.dataset.source === source) || same[0] || near[0];
    if (!row) return;
    for (const r of rows) r.classList.toggle('cited', r === row);
    row.tabIndex = -1;
    row.focus({ preventScroll: true });
    row.scrollIntoView({ block: 'center' });
  }

  function openCrAdd(t, para) {
    const list = t.sentencesOf(para);
    $('cr-sentences').replaceChildren(
      ...list.map((s, i) => {
        const label = document.createElement('label');
        const radio = document.createElement('input');
        radio.type = 'radio';
        radio.name = 'cr-sentence';
        radio.value = i;
        radio.checked = i === 0;
        label.append(radio, ' ', s.text);
        return label;
      })
    );
    $('cr-form').onsubmit = (e) => {
      e.preventDefault();
      const data = new FormData($('cr-form'));
      const sentence = list[Number(data.get('cr-sentence'))];
      app.crUndo = null;
      if (sentence) t.keepHighlight(sentence, data.get('cr-kind'));
      $('cr-dialog').close();
      refreshNote(t, { text: false });
      renderCr();
    };
    $('cr-dialog').showModal();
  }

  /** Étiquette d'une réplique : bouton pour une voix distinguée, simple texte sinon (« Vous »). */
  function makeChip(t, para) {
    let chip;
    if (para.source === 'others' && para.voice != null) {
      chip = document.createElement('button');
      chip.type = 'button';
      chip.dataset.voice = para.voice;
      chip.title = (t.meta.recognized || []).includes(para.voice) ? tr('done.recognized') : tr('done.renameTitle');
      chip.addEventListener('click', () => editVoice(chip, para.voice));
    } else chip = document.createElement('span');
    chip.className = 'chip ' + para.source + (t.meta.names && t.meta.names[para.voice] ? ' named' : '');
    chip.textContent = t.speakerName(para);
    return chip;
  }

  function editVoice(chip, voice) {
    const t = app.transcript;
    if (!t) return;
    const label = t.voiceSummary().find((v) => v.voice === voice);
    const before = (t.meta.names && t.meta.names[voice]) || '';
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 60;
    input.className = 'chip-input';
    input.value = before;
    input.placeholder = label ? label.label : '';
    input.setAttribute('aria-label', tr('done.rename', { label: input.placeholder }));
    input.autocomplete = 'off';
    input.spellcheck = false;
    app.editingVoice = voice;
    chip.replaceWith(input);
    input.focus();
    input.select();
    let closed = false;
    // Toutes les répliques de cette voix changent pendant la saisie
    const show = () => {
      for (const c of document.querySelectorAll(`#done-lines .chip[data-voice="${voice}"]`)) {
        c.textContent = t.speakerName({ source: 'others', voice });
        c.classList.toggle('named', !!(t.meta.names && t.meta.names[voice]));
      }
      renderCr();
    };
    input.addEventListener('input', () => {
      t.nameVoice(voice, input.value);
      show();
      refreshNote(t, { text: false });
    });
    const close = (keep) => {
      if (closed) return;
      closed = true;
      if (!keep) {
        t.nameVoice(voice, before);
        refreshNote(t, { text: false });
      }
      // Mémoire des voix : on retient l'empreinte quand la saisie est validée
      const c = t.tracker && t.tracker.centroids && t.tracker.centroids.get(voice);
      const named = t.meta.names && t.meta.names[voice];
      if (keep && app.memory.enabled && c && named && named !== before) {
        app.memory.remember(named, c.emb, c.seconds);
        renderMemory();
      }
      app.editingVoice = null;
      // L'étiquette revient à sa place, sans redessiner le texte : un clic sur une autre
      // étiquette, qui a provoqué la fin de cette saisie, n'est pas perdu.
      const back = makeChip(t, { source: 'others', voice });
      const focused = input === document.activeElement;
      input.replaceWith(back);
      show();
      if (focused) back.focus();
      if (app.doneTextStale) setTimeout(renderDoneText, 0);
    };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        close(true);
      } else if (e.key === 'Escape') {
        e.preventDefault();
        close(false);
      }
    });
    input.addEventListener('blur', () => close(true));
  }

  function reset() {
    // Aucune retouche ne se perd en passant à la réunion suivante
    if (isStale(app.transcript)) exportNote(app.transcript);
    L.Transcript.clearSaved();
    app.transcript = null;
    resetQuickNote();
    app.failed = [];
    app.finished = [];
    app.gapsShown = false;
    $('gaps').hidden = true;
    app.finalMarkdown = '';
    $('title').value = '';
    $('start').disabled = false;
    renderPauseLabels(false);
    for (const id of ['pause', 'mini-pause', 'rec-status', 'mini-state']) $(id).classList.remove('paused');
    $('rec-notice').hidden = true;
    $('timer').textContent = '00:00';
    $('mini-timer').textContent = '00:00';
    app.improvedPending = false;
    app.draftsDone = false;
    app.editingVoice = null;
    // Note relue avant même l'installation du modèle : retour à l'installation
    if (app.needsInstall) showInstall();
    else setState('idle');
  }

  // ---------------------------------------------------------------------------
  // Utilitaires
  // ---------------------------------------------------------------------------

  // Fenêtre de Lowsper réduite à une barre (très basse) pendant l'enregistrement : même
  // présentation que la mini-fenêtre.
  function updateMini() {
    document.body.classList.toggle('mini', app.state === 'recording' && !app.pip && window.innerHeight <= 240);
  }
  window.addEventListener('resize', updateMini);

  function setState(state) {
    app.state = state;
    setTimeout(updateMini, 0);
    $('view-install').hidden = state !== 'install';
    $('view-idle').hidden = state !== 'idle';
    $('view-rec').hidden = state !== 'recording';
    $('view-import').hidden = state !== 'importing';
    $('view-finish').hidden = state !== 'finishing';
    $('view-done').hidden = state !== 'done';
    if (state === 'recording') setTimeout(fitLive, 0);
    // Langue de l'interface : changeable seulement quand rien ne tourne (textes en cours stables)
    const busy = state === 'recording' || state === 'finishing' || state === 'importing';
    $('row-ui-lang').disabled = busy;
    $('ui-lang-busy').hidden = !busy;
    // Menu de langue de l'en-tête : sur l'écran de bienvenue seulement
    $('lang-menu').hidden = state !== 'install';
    if (state !== 'install') closeLangMenu();
    updateQueue();
  }

  // ---------------------------------------------------------------------------
  // Note de la réunion : profil de sortie, dossier de destination, mises à jour (notes.js)
  // ---------------------------------------------------------------------------
  const profileOf = (t) => L.Notes.list().find((p) => p.id === t.meta.profile) || L.Notes.current();
  const noteOf = (t) => L.Notes.note(t, profileOf(t));

  /**
   * Enregistre la note d'un transcript : dans le dossier du profil (choisi, ou par défaut
   * Lowsper/Notes/<emplacement>) si l'accès est accordé, sinon dans les Téléchargements. options.interactive : appelé depuis un clic (l'accès peut être
   * redemandé). options.update : mise à jour d'une note déjà écrite dans le dossier (jamais de
   * nouveau téléchargement).
   */
  async function exportNote(t, options) {
    const o = options || {};
    const profile = profileOf(t);
    const n = L.Notes.note(t, profile);
    const ex = (t.export = t.export || {});
    const rev = ex.rev; // une retouche faite pendant l'écriture n'est pas dans ce fichier
    ex.profile = profile.name;
    let acc = { state: 'aucun' };
    try {
      acc = await L.Notes.access(profile, !!o.interactive, true);
    } catch (e) {
      console.warn('Accès au dossier de notes', e);
      ex.error = (e && e.message) || String(e);
    }
    if (acc.state === 'accorde') {
      try {
        ex.savedAs = await L.Notes.writeNote(acc.dir, n.name, n.content, ex.where === 'dossier' ? ex.savedAs : null);
        // Première note dans Lowsper/Notes : le nom du sous-dossier est figé (decision.md §30)
        if (acc.kind === 'lowsper' && !profile.subfolder) updateProfile(profile.id, { subfolder: acc.sub });
        Object.assign(ex, {
          where: 'dossier',
          folder: acc.kind === 'lowsper' ? tr('prof.lowsperPath', { sub: acc.sub }) : profile.folderName,
          at: Date.now(),
          error: null,
          pending: null,
          stale: ex.rev !== rev,
        });
        journal('note', { où: acc.kind === 'lowsper' ? 'lowsper-notes' : 'dossier', profil: profile.format });
        return ex;
      } catch (e) {
        ex.error = (e && e.message) || String(e);
        journal('note-erreur', { erreur: ex.error.slice(0, 200) });
      }
    }
    if (o.update) return ex;
    if (o.interactive && ex.where === 'telechargements') return ex; // pas de second téléchargement
    download(n.content, n.name);
    Object.assign(ex, {
      where: 'telechargements',
      savedAs: n.name,
      at: Date.now(),
      pending: acc.state,
      stale: false,
    });
    journal('note', { où: 'téléchargements', accès: acc.state });
    return ex;
  }

  // Après la réunion, chaque correction (voix nommée, mot corrigé, passage retranscrit) réécrit
  // la note du dossier, quelques secondes après la dernière modification. o.text === false : le
  // texte de l'écran est déjà à jour (saisie d'un nom, seules les étiquettes changent).
  function refreshNote(t, o) {
    if (!t) return;
    app.finalMarkdown = noteOf(t).content;
    if (t === app.transcript && !(o && o.text === false)) renderDoneText();
    if (t.export && t.export.where) {
      // Pas encore dans un fichier. Dans un dossier, la note est réécrite juste après ; un fichier
      // téléchargé ne se réécrit pas : l'écran le dit et propose une copie à jour
      t.export.stale = true;
      t.export.rev = (t.export.rev || 0) + 1;
      if (t === app.transcript && t.export.where === 'telechargements') renderExport(t);
    }
    if (!t.export || t.export.where !== 'dossier') return;
    clearTimeout(t.export.timer);
    t.export.timer = setTimeout(async () => {
      await exportNote(t, { update: true });
      if (t === app.transcript) renderExport(t);
    }, 1500);
  }

  /** Ligne de l'écran de fin : où est la note, et comment l'enregistrer dans le dossier. */
  function renderExport(t) {
    const ex = (t && t.export) || {};
    const box = $('export-info');
    const btn = $('export-folder');
    const hm = (ms) =>
      new Date(ms).toLocaleTimeString(L.i18n.locale(), {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
    const profile = profileOf(t);
    btn.hidden = true;
    if (ex.where === 'dossier') {
      box.textContent = tr(ex.stale && ex.error ? 'export.folderStale' : 'export.folder', {
        folder: ex.folder,
        profile: profile.name,
        file: ex.savedAs,
        at: hm(ex.at),
      });
    } else if (ex.where === 'telechargements') {
      box.textContent = tr('export.downloads', { file: ex.savedAs });
      if (ex.pending === 'a-demander' || ex.pending === 'oublie') {
        btn.textContent =
          ex.pending === 'oublie'
            ? tr('export.repick', { folder: profile.folderName })
            : tr('export.alsoFolder', { folder: folderLabel(profile) });
        btn.hidden = false;
        box.textContent +=
          ex.pending === 'oublie'
            ? tr('export.forgotten', { profile: profile.name })
            : tr('export.ask', { profile: profile.name });
      }
    } else box.textContent = '';
    // Dossier : seulement si l'écriture a échoué, sinon l'alerte clignoterait à chaque retouche
    const stale = ex.stale && (ex.where === 'telechargements' || !!ex.error);
    $('export-copy').hidden = !stale;
    if (stale) box.textContent += tr('export.stale');
    if (ex.error) box.textContent += tr('export.writeError', { error: ex.error });
    box.hidden = !box.textContent;
    $('saved-card').hidden = false;
    $('saved-card').dataset.state = stale ? 'error' : ex.where ? 'ok' : ex.error ? 'error' : 'busy';
    $('saved-title').textContent = tr(
      stale ? 'done.stale' : ex.where ? 'done.saved' : ex.error ? 'done.notSaved' : 'done.saving'
    );
  }

  /** Retouches pas encore dans un fichier. */
  const isStale = (t) => !!(t && t.export && t.export.where && t.export.stale);

  async function saveCopy() {
    const t = app.transcript;
    if (!t) return;
    await exportNote(t);
    renderExport(t);
  }

  async function saveToFolder() {
    const t = app.transcript;
    if (!t) return;
    const profile = profileOf(t);
    try {
      if (t.export && t.export.pending === 'oublie') {
        const name = await L.Notes.pickFolder(profile.id);
        if (!name) return;
        updateProfile(profile.id, { folderName: name });
      }
      const ex = await exportNote(t, { interactive: true });
      if (ex.where !== 'dossier') toast(tr('export.denied'), 6000);
    } catch (e) {
      toast(e.code === 'unsupported' ? e.message : tr('export.failed', { error: e.message }), 8000);
    }
    renderExport(t);
    renderProfileAccess();
  }

  // --- Consignes pour l'IA : éditeur, choix par profil, choix sur l'écran de fin ---
  const promptName = (p) => p.name + (p.modified ? tr('ai.modified') : '');
  // Liste des consignes dessinée par Lowsper (panel.js) : choix de la consigne d'un emplacement,
  // ou de la consigne à modifier
  function fillPromptChoices(box, value, onPick) {
    const list = L.Notes.prompts();
    L.Panel.choices(box, {
      options: list.map((p) => ({ value: p.id, label: promptName(p) })),
      value: list.some((p) => p.id === value) ? value : list[0].id,
      onPick,
    });
  }

  function renderPrompts() {
    const list = L.Notes.prompts();
    if (!list.some((p) => p.id === app.editPromptId)) app.editPromptId = list[0].id;
    fillPromptChoices($('ai-select'), app.editPromptId, (id) => {
      app.editPromptId = id;
      renderPrompts();
    });
    const p = list.find((x) => x.id === app.editPromptId);
    $('ai-name').value = p.name;
    $('ai-name').disabled = p.builtin;
    $('ai-text').value = p.text;
    $('ai-remove').textContent = p.builtin ? tr('ai.restore') : tr('ai.delete');
    $('ai-remove').disabled = p.builtin && !p.modified;
    const prof = L.Notes.list().find((x) => x.id === app.editProfileId);
    if (prof) renderProfilePrompt(prof);
    renderAiChoice();
  }

  // Écran de fin : consigne de « Obtenir un résumé » (celle du profil, sauf autre choix)
  function aiChoice() {
    const list = L.Notes.prompts();
    const t = app.transcript;
    const want = app.aiChoice || (t && profileOf(t).prompt);
    return list.find((p) => p.id === want) || list[0];
  }
  function renderAiChoice() {
    const p = aiChoice();
    $('ai-choice-label').textContent = promptName(p);
  }
  function summaryText() {
    const t = app.transcript;
    return t ? L.Notes.promptText(t, profileOf(t), aiChoice().id) : '';
  }
  function renderSummaryButton() {
    $('copy-ai-title').textContent = tr(app.summaryCopied ? 'done.summaryCopied' : 'done.summary');
    $('copy-ai-sub').textContent = tr(app.summaryCopied ? 'done.summaryCopiedSub' : 'done.summarySub');
  }

  // --- Profils de sortie : choix à l'accueil, éditeur dans les paramètres ---
  function updateProfile(id, patch) {
    const all = L.Notes.list().map((p) => (p.id === id ? L.Notes.normalize(Object.assign(p, patch)) : p));
    L.Notes.saveAll(all);
    return all.find((p) => p.id === id);
  }

  // Où va la note d'un emplacement, en clair (dossier choisi, Lowsper › Notes › ..., Téléchargements)
  const folderLabel = (p) => L.Notes.folderLabel(p, app.hasLowsper);

  /** Emplacements, dans la page « Emplacement » : choix de celui qu'on modifie. */
  function fillPlaceChoices(profiles, value) {
    L.Panel.choices($('prof-select'), {
      options: profiles.map((p) => ({ value: p.id, label: p.name, sub: folderLabel(p) })),
      value,
      onPick: (id) => {
        app.editProfileId = id;
        renderProfiles();
      },
    });
  }

  function renderProfilePrompt(p) {
    fillPromptChoices($('prof-prompt'), p.prompt, (id) => {
      updateProfile(app.editProfileId, { prompt: id });
      renderProfiles();
    });
    const pr = L.Notes.prompts().find((x) => x.id === p.prompt) || L.Notes.prompts()[0];
    $('v-prompt').textContent = promptName(pr);
  }

  // Exemple de nom de fichier, sur une réunion fictive
  function sampleTranscript() {
    const t = new L.Transcript({
      title: tr('sample.title'),
      startedAt: Date.now() - 3600000,
      endedAt: Date.now(),
      sources: ['me', 'others'],
      model: app.modelLabel,
      noteLang: L.i18n.lang(),
    });
    return t;
  }

  function renderProfiles() {
    const profiles = L.Notes.list();
    const current = L.Notes.current();
    renderPlace();
    if (!profiles.some((p) => p.id === app.editProfileId)) app.editProfileId = current.id;
    fillPlaceChoices(profiles, app.editProfileId);
    const p = profiles.find((x) => x.id === app.editProfileId);
    $('v-place').textContent = p.name;
    $('prof-delete').hidden = p.id === L.Notes.DEFAULT_ID;
    if (document.activeElement !== $('prof-name')) $('prof-name').value = p.name;
    $('prof-folder').textContent = folderLabel(p);
    $('v-folder').textContent = folderLabel(p);
    $('prof-folder-clear').hidden = !p.folderName;
    // Format de la note : « Texte simple » (format classique) ou « Pour les applications de notes »
    // (modèle, propriétés et liens)
    L.Panel.choices($('prof-format'), {
      options: [
        { value: 'classique', label: tr('fmt.plain'), sub: tr('fmt.plainSub') },
        { value: 'modele', label: tr('fmt.apps'), sub: tr('fmt.appsSub') },
      ],
      value: p.format,
      onPick: (format) => {
        updateProfile(app.editProfileId, { format });
        renderProfiles();
      },
    });
    $('v-format').textContent = tr(p.format === 'classique' ? 'fmt.plain' : 'fmt.apps');
    $('prof-custom').hidden = p.format === 'classique';
    $('prof-filename').value = p.fileName;
    $('prof-front').checked = !!p.front.enabled;
    const box = $('prof-front-fields');
    box.replaceChildren(
      ...L.Notes.FRONT_FIELDS.map(([key, label]) => {
        const l = document.createElement('label');
        l.className = 'check';
        const c = document.createElement('input');
        c.type = 'checkbox';
        c.checked = p.front.fields.includes(key);
        c.disabled = !p.front.enabled;
        c.addEventListener('change', () => {
          const q = L.Notes.list().find((x) => x.id === app.editProfileId);
          const fields = new Set(q.front.fields);
          if (c.checked) fields.add(key);
          else fields.delete(key);
          updateProfile(q.id, {
            front: Object.assign(q.front, { fields: [...fields] }),
          });
        });
        const sp = document.createElement('span');
        sp.textContent = label();
        l.append(c, sp);
        return l;
      })
    );
    $('prof-tags').value = p.front.tags;
    $('prof-extra').value = p.front.extra;
    for (const id of ['prof-tags', 'prof-extra']) $(id).disabled = !p.front.enabled;
    $('prof-links').checked = !!p.links;
    $('prof-template').value = p.template;
    renderProfilePrompt(p);
    renderProfileHints(p);
    renderProfileAccess();
  }

  function renderProfileHints(p) {
    const warn = [];
    const unknown = [...L.Notes.unknownVariables(p.template), ...L.Notes.unknownVariables(p.fileName)];
    if (unknown.length) warn.push(tr('prof.unknownVars', { list: unknown.map((v) => `{{${v}}}`).join(', ') }));
    const bad = L.Notes.badExtraLines(p.front.extra);
    if (bad.length) warn.push(tr('prof.badExtra', { list: bad.join(tr('done.listSep')) }));
    $('prof-warn').textContent = warn.join(' ');
    $('prof-filename-example').textContent =
      p.format === 'classique' ? '' : tr('prof.example', { name: L.Notes.note(sampleTranscript(), p).name });
  }

  // Champs texte de l'éditeur : enregistrés à chaque frappe
  function bindProfileField(id, apply) {
    $(id).addEventListener('input', () => {
      const p = L.Notes.list().find((x) => x.id === app.editProfileId);
      const q = updateProfile(p.id, apply(p, $(id)));
      renderProfileHints(q);
      if (id === 'prof-name') renderProfiles();
    });
  }

  /** Accueil : nom du profil choisi, dans la ligne « Enregistrer la note dans ». */
  function renderPlace() {
    $('place-current').textContent = L.Notes.current().name;
  }

  /** Accueil : le dossier du profil choisi demande-t-il un clic avant la réunion ? */
  async function renderProfileAccess() {
    const p = L.Notes.current();
    let acc = { state: 'aucun' };
    try {
      acc = (await L.Notes.access(p, false)) || acc;
    } catch {}
    const box = $('profile-access');
    app.profileAccess = acc.state;
    if (acc.state === 'a-demander') {
      $('profile-access-text').textContent = tr('prof.access.ask', { name: p.name, folder: folderLabel(p) });
      $('profile-allow').textContent = tr('prof.access.allow');
    } else if (acc.state === 'oublie') {
      $('profile-access-text').textContent = tr('prof.access.forgotten', { name: p.name, folder: p.folderName });
      $('profile-allow').textContent = tr('prof.access.repick');
    } else if (acc.state === 'aucun' && !p.folderName) {
      // Emplacement par défaut (Lowsper/Notes/...) et navigateur sans accès au dossier Lowsper :
      // c'est le cas d'un autre navigateur ouvert sur la même copie. L'accord d'un navigateur ne
      // vaut que pour lui ; un clic, une seule fois, suffit pour retrouver le même dossier de
      // notes (decision.md §52). Sans écriture dans un dossier (Brave, Firefox) : le dire.
      let base = null;
      try {
        base = await L.Settings.folder();
      } catch {}
      if (!base) {
        acc = { state: L.canInstall() ? 'lowsper' : 'impossible' };
        app.profileAccess = acc.state;
        $('profile-access-text').textContent =
          acc.state === 'lowsper' ? tr('prof.access.lowsper') : L.Browser.folderMessage('notes');
        $('profile-allow').textContent = tr('prof.access.pickLowsper');
        $('profile-allow').hidden = acc.state !== 'lowsper';
      }
    }
    if (acc.state !== 'impossible') $('profile-allow').hidden = false;
    box.hidden = !['a-demander', 'oublie', 'lowsper', 'impossible'].includes(acc.state);
  }

  async function allowProfileFolder() {
    const p = L.Notes.current();
    try {
      if (app.profileAccess === 'lowsper') {
        // Doit suivre immédiatement le clic : la fenêtre de choix s'ouvre sur Téléchargements
        const folder = await L.pickLowsperFolder();
        await L.Settings.setFolder(folder);
        await L.Settings.save({ force: true });
        await refreshLowsper();
        renderSaved();
        toast(tr('prof.access.lowsperDone'));
      } else if (app.profileAccess === 'oublie') {
        const name = await L.Notes.pickFolder(p.id);
        if (name) updateProfile(p.id, { folderName: name });
      } else await L.Notes.access(p, true);
    } catch (e) {
      if (e.code !== 'CANCELLED')
        toast(e.code === 'unsupported' ? e.message : tr('prof.folderError', { error: e.message }), 8000);
    }
    renderProfiles();
  }

  function download(text, name, type) {
    const url = URL.createObjectURL(new Blob([text], { type: (type || 'text/markdown') + ';charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    toast(tr('done.copied'));
  }

  let toastTimer = null;
  function toast(text, ms) {
    const el = $('toast');
    el.textContent = text;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (el.hidden = true), ms || 3000);
  }

  async function requestWakeLock() {
    try {
      if ('wakeLock' in navigator) app.wakeLock = await navigator.wakeLock.request('screen');
    } catch {}
  }
  function releaseWakeLock() {
    try {
      if (app.wakeLock) app.wakeLock.release();
    } catch {}
    app.wakeLock = null;
  }
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && app.state === 'recording') requestWakeLock();
  });

  window.addEventListener('beforeunload', (e) => {
    if (
      app.state === 'recording' ||
      app.state === 'finishing' ||
      app.state === 'importing' ||
      app.installing ||
      isStale(app.transcript)
    ) {
      e.preventDefault();
      e.returnValue = '';
    }
  });

  function renderRecovery() {
    const saved = app.recovered;
    if (!saved) return;
    const d = new Date(saved.meta.startedAt);
    const last = saved.lines[saved.lines.length - 1];
    const loc = L.i18n.locale();
    $('recover-info').textContent = tr('recover.info', {
      date: d.toLocaleDateString(loc),
      time: d.toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' }),
      min: Math.max(1, Math.round((last ? last.end : 0) / 60)),
    });
  }

  // Session interrompue (navigateur fermé pendant une réunion)
  function checkRecovery() {
    const saved = L.Transcript.loadUnfinished();
    if (!saved) return;
    const last = saved.lines[saved.lines.length - 1];
    app.recovered = saved;
    renderRecovery();
    $('recover').hidden = false;
    const close = () => {
      saved.settleDrafts();
      saved.meta.interrupted = true;
      if (saved.meta.file && !saved.meta.file.duration) saved.meta.file.duration = last.end;
      if (!saved.meta.endedAt) saved.meta.endedAt = saved.meta.startedAt + Math.round(last.end * 1000);
    };
    $('recover-open').addEventListener('click', async () => {
      const installing = app.state === 'install';
      if ((app.state !== 'idle' && !installing) || app.installing) return;
      app.needsInstall = installing;
      close();
      app.transcript = saved;
      $('recover').hidden = true;
      await showDone(saved);
    });
    $('recover-download').addEventListener('click', () => {
      close();
      const n = noteOf(saved);
      download(n.content, n.name);
    });
    $('recover-dismiss').addEventListener('click', () => {
      L.Transcript.clearSaved(saved);
      $('recover').hidden = true;
    });
  }

  // ---------------------------------------------------------------------------
  // Test de vitesse sur ce PC
  // ---------------------------------------------------------------------------

  async function speedTest(auto) {
    if (!app.engineReady || !app.workers.length) {
      if (!auto) toast(tr('speed.notReady'));
      return;
    }
    const out = $('speed-result');
    out.textContent = tr('speed.measuring');
    $('speed-test').disabled = true;
    try {
      const b = await app.workers[0].bench();
      const n = app.limits.normal;
      const load = L.estimateLoad(b, n);
      const perMin = Math.round(load * 60);
      const model = app.modelLabel;
      let advice;
      if (load <= 0.5) advice = tr('speed.comfortable');
      else if (load <= 0.9) advice = tr('speed.ok');
      else if (load <= 1.3) advice = tr('speed.tight');
      else advice = app.fastWorkers.length ? tr('speed.fastLane') : tr('speed.tooSlow');
      out.textContent = tr('speed.result', {
        model,
        perMin,
        pct: Math.round(load * 100),
        n,
        boost: app.limits.boost > n ? app.limits.boost : 0,
        fast: app.fastWorkers.length > 0,
        advice,
      });
      store.set('lowsper.speed.' + app.modelId, JSON.stringify({ load, at: Date.now() }));
    } catch (e) {
      out.textContent = tr('speed.failed', { error: e.message });
    } finally {
      $('speed-test').disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Mémoire des voix (facultative)
  // ---------------------------------------------------------------------------

  app.memory = new L.VoiceMemory();
  app.memory.purge(); // effacement automatique des empreintes trop anciennes

  function renderMemory() {
    const m = app.memory;
    $('memory-on').checked = m.enabled;
    $('memory-details').hidden = !m.enabled;
    $('row-memory-days').hidden = !m.enabled;
    $('v-memory-days').textContent = [30, 90, 180].includes(m.keepDays) ? tr('set.memoryDays.' + m.keepDays) : '';
    $('memory-clear').hidden = !m.enabled;
    $('memory-clear').disabled = !m.count;
    $('memory-list').textContent = m.count
      ? tr('memory.list', { n: m.count, names: m.names().join(', ') })
      : tr('memory.none');
  }

  // ---------------------------------------------------------------------------
  // Mini-fenêtre (Document Picture-in-Picture : Edge et Chrome récents)
  // ---------------------------------------------------------------------------

  app.pip = null;
  app.closePip = () => closePip(); // tests

  async function openPip(opts) {
    const quiet = opts && opts.quiet;
    if (app.pip || app.state !== 'recording') return;
    if (!('documentPictureInPicture' in window)) {
      if (!quiet) toast(tr('pip.unsupported'), 7000);
      return;
    }
    let win;
    try {
      // Taille d'un appel Teams réduit : une barre, la dernière phrase en dessous
      // Une seule ligne, comme un appel Teams réduit (la flèche déplie la dernière phrase)
      // 248 × 52 : la maquette ; respecté tel quel par Chromium, qui impose au moins 240 × 52
      // (mesures de decision.md §28)
      win = await window.documentPictureInPicture.requestWindow({ width: 248, height: 52 });
    } catch (e) {
      if (!quiet) toast(tr('pip.failed', { error: e.message }), 6000);
      return;
    }
    // Même feuille de style (fichier local : autorisé par la politique de sécurité)
    const link = win.document.createElement('link');
    link.rel = 'stylesheet';
    link.href = new URL('app/css/lowsper.css', location.href).href;
    win.document.head.appendChild(link);
    win.document.title = 'Lowsper';
    win.document.documentElement.lang = L.i18n.lang();
    L.Theme.apply(L.Theme.stored(), win.document);
    win.document.body.className = 'pip';
    win.document.body.appendChild($('mini'));
    app.pip = win;
    updateMini();
    win.addEventListener('pagehide', closePip, { once: true });
  }

  function closePip() {
    const w = app.pip;
    app.pip = null;
    try {
      const mini = (w && !w.closed && w.document.getElementById('mini')) || $('mini');
      if (mini) $('view-rec').appendChild(document.adoptNode(mini));
    } catch (e) {
      console.warn('Retour des commandes dans la page', e);
    }
    updateMini();
    try {
      if (w && !w.closed) w.close();
    } catch {}
  }

  // Ouverture automatique quand on change d'onglet, si le navigateur le permet
  // (Chrome récent, pour les pages qui utilisent le micro).
  try {
    if (navigator.mediaSession && navigator.mediaSession.setActionHandler) {
      navigator.mediaSession.setActionHandler('enterpictureinpicture', () => {
        if (app.state === 'recording') openPip();
      });
    }
  } catch {}

  // ---------------------------------------------------------------------------
  // Installation du modèle (premier lancement)
  // ---------------------------------------------------------------------------

  const store = {
    get(k) {
      try {
        return localStorage.getItem(k);
      } catch {
        return null;
      }
    },
    set(k, v) {
      try {
        localStorage.setItem(k, v);
      } catch {}
    },
  };

  const modelSize = (m) => m.files.reduce((n, f) => n + f.size, 0);

  // Nom d'un modèle dans la langue de l'interface (repli : celui du manifeste)
  const modelLabel = (m) =>
    L.t('model.label.' + m.id) !== 'model.label.' + m.id ? tr('model.label.' + m.id) : m.label;

  // Modèle Whisper « processeur » autre que Whisper base : Whisper base l'accompagne (voie rapide de secours)
  const needsBackup = (m) => m.device !== 'webgpu' && m.id !== 'whisper-base' && !m.engine;

  /**
   * Écran de bienvenue (premier lancement), ou ajout d'un modèle depuis les paramètres : ce qui a
   * été détecté, un seul modèle à choisir, le recommandé présélectionné, les modèles inutilisables
   * grisés avec leur raison, le dossier, un seul bouton (decision.md §26).
   */
  function showInstall() {
    const catalog = (self.LOWSPER_MANIFEST && self.LOWSPER_MANIFEST.catalog) || [];
    const installed = self.LOWSPER_INSTALLED || [];
    const installedIds = installed.map((m) => m.id);
    const adding = installed.length > 0;
    const hw = L.Recommend.hardware(navigator, app.gpu);
    const plan = L.Recommend.choose(catalog, hw, installedIds);
    app.installPlan = plan;
    $('install-title').textContent = tr(adding ? 'install.titleAdd' : 'install.title');
    $('view-install').querySelector('.lead').textContent = tr(adding ? 'install.leadAdd' : 'install.lead');
    renderHardware(hw);
    // Choix présélectionné : celui déjà fait sur cet écran, sinon le recommandé, sinon le premier possible
    const free = (id) => plan.options.some((o) => o.id === id && o.usable && !o.installed);
    if (!free(app.installChoice)) {
      app.installChoice = free(plan.recommended)
        ? plan.recommended
        : (plan.options.find((o) => o.usable && !o.installed) || {}).id || null;
    }
    const box = $('model-choices');
    box.replaceChildren();
    // Modèles utilisables d'abord, ceux qui demandent une carte graphique absente ensuite
    for (const o of [...plan.options.filter((x) => x.usable), ...plan.options.filter((x) => !x.usable)]) {
      const m = catalog.find((x) => x.id === o.id);
      const label = document.createElement('label');
      label.className = 'model-row';
      if (!o.usable) label.classList.add('unusable');
      if (o.installed) label.classList.add('done');
      const input = document.createElement('input');
      input.type = 'radio';
      input.name = 'model-choice';
      input.value = m.id;
      input.checked = m.id === app.installChoice;
      input.disabled = !o.usable || o.installed || !!app.installing;
      input.addEventListener('change', () => {
        app.installChoice = m.id;
        updateInstallButton();
      });
      const text = document.createElement('span');
      text.className = 'model-text';
      const name = document.createElement('span');
      name.className = 'model-name';
      const strong = document.createElement('strong');
      strong.textContent = modelLabel(m);
      name.appendChild(strong);
      const badge = (key, cls) => {
        const b = document.createElement('span');
        b.className = 'badge' + (cls ? ' ' + cls : '');
        b.textContent = tr(key);
        name.appendChild(b);
      };
      if (o.id === plan.recommended && !o.installed) badge('install.best', 'best');
      if (o.installed) badge('install.installed', 'auto');
      const desc = document.createElement('span');
      desc.className = 'desc';
      // Texte court du catalogue si connu, sinon la description du manifeste
      const key = 'model.short.' + m.id;
      const parts = [L.t(key) !== key ? tr(key) : m.description || ''];
      const base = catalog.find((x) => x.id === 'whisper-base');
      const withBase = needsBackup(m) && base && !installedIds.includes(base.id);
      if (withBase && o.usable) parts.push(tr('install.withBackup'));
      if (!o.usable) parts.push(tr('install.reasonGpu'));
      desc.textContent = parts.filter(Boolean).join(' ');
      text.append(name, desc);
      const size = document.createElement('span');
      size.className = 'size';
      const bytes = modelSize(m) + (withBase ? modelSize(base) : 0);
      size.textContent = tr('install.size', { mb: Math.round(bytes / 1e6) });
      label.append(input, text, size);
      box.appendChild(label);
    }
    $('install-back').hidden = !adding;
    $('install-folder').textContent = L.pageFolder();
    $('temp-warning').hidden = !L.openedFromTemp();
    $('install-error').hidden = true;
    updateInstallButton();
    setState('install');
  }

  /** Puces « Détecté sur ce PC » : processeurs logiques, mémoire, carte graphique. */
  function renderHardware(hw) {
    const chips = [];
    if (hw.threads) chips.push(tr('install.threads', { n: hw.threads }));
    if (hw.memory) chips.push(tr('install.memory', { n: hw.memory }));
    chips.push(tr(app.gpuChecked ? (hw.gpu ? 'install.gpuYes' : 'install.gpuNo') : 'install.gpuChecking'));
    $('hw-chips').replaceChildren(
      ...chips.map((c) => {
        const li = document.createElement('li');
        li.textContent = c;
        return li;
      })
    );
  }

  // Modèles à télécharger : le modèle choisi, plus Whisper base avec un modèle processeur
  // (voie rapide de secours), s'il n'est pas déjà installé.
  function installList() {
    const catalog = self.LOWSPER_MANIFEST.catalog;
    const installedIds = (self.LOWSPER_INSTALLED || []).map((m) => m.id);
    const picked = catalog.find((m) => m.id === app.installChoice && !installedIds.includes(m.id));
    if (!picked) return [];
    const list = [picked];
    const fast = catalog.find((m) => m.id === 'whisper-base');
    if (needsBackup(picked) && fast && !installedIds.includes(fast.id)) list.push(fast);
    return list;
  }

  function updateInstallButton() {
    const list = installList();
    const mb = Math.round(list.reduce((n, m) => n + modelSize(m), 0) / 1e6);
    const btn = $('install');
    btn.disabled = !list.length || !!app.installing;
    btn.textContent = list.length ? tr('install.cta', { mb }) : tr('install.nothing');
    $('install-hint').hidden = !list.length;
  }

  async function install() {
    if (app.installing) return;
    const catalog = self.LOWSPER_MANIFEST.catalog;
    const list = installList();
    if (!list.length) return;
    const err = $('install-error');
    err.hidden = true;
    if (!L.canInstall()) {
      err.textContent = L.Browser.folderMessage('model');
      err.hidden = false;
      return;
    }
    let folder;
    try {
      folder = await L.pickLowsperFolder(); // doit suivre immédiatement le clic
    } catch (e) {
      if (e.code !== 'CANCELLED') {
        err.textContent = e.message;
        err.hidden = false;
      }
      return;
    }
    // Le dossier sert aussi à conserver les réglages (sigles...) même si le navigateur les efface
    L.Settings.setFolder(folder)
      .then(() => L.Settings.save({ force: true }))
      .then(renderSaved)
      .catch(() => {});
    app.installing = true;
    $('install').disabled = true;
    document.querySelectorAll('input[name="model-choice"]').forEach((i) => (i.disabled = true));
    $('install').textContent = tr('install.running');
    $('install-progress').hidden = false;
    setEngine('loading', 'engine.downloading');
    const t0 = performance.now();
    try {
      const grand = list.reduce((n, m) => n + m.files.reduce((k, f) => k + f.size, 0), 0);
      let before = 0;
      for (const m of list) {
        await L.installModel(folder, m, (p) => {
          const done = before + p.done;
          $('install-bar').style.width = ((done / grand) * 100).toFixed(1) + '%';
          const secs = (performance.now() - t0) / 1000;
          const speed = done / 1e6 / Math.max(secs, 0.1);
          const left = speed > 0 ? Math.round((grand - done) / 1e6 / speed) : 0;
          $('install-text').textContent =
            tr('install.progress', {
              done: Math.round(done / 1e6),
              total: Math.round(grand / 1e6),
              speed: speed.toFixed(1),
            }) +
            (left > 2 ? tr('install.left', { left: left > 90 ? Math.round(left / 60) + ' min' : left + ' s' }) : '') +
            (list.length > 1 ? ` · ${modelLabel(m)}` : '');
        });
        before += m.files.reduce((k, f) => k + f.size, 0);
      }
      // Modèle utilisé ensuite : celui déjà choisi s'il existe, sinon le premier utilisable sur ce PC
      // (dans l'ordre du catalogue : recommandé d'abord).
      const usable = (m) => m.device !== 'webgpu' || app.gpu;
      const nowInstalled = (self.LOWSPER_INSTALLED || []).map((m) => m.id);
      const current = store.get('lowsper.model');
      if (!current || !nowInstalled.includes(current)) {
        const first =
          catalog.find((m) => nowInstalled.includes(m.id) && usable(m) && m.id !== 'whisper-base') ||
          catalog.find((m) => nowInstalled.includes(m.id) && usable(m));
        if (first) store.set('lowsper.model', first.id);
      }
      $('install-text').textContent = list.length > 1 ? tr('install.doneMany') : tr('install.doneOne');
      app.installing = false;
      setTimeout(() => location.reload(), 400);
    } catch (e) {
      console.error(e);
      app.installing = false;
      $('install').disabled = false;
      showInstall(); // réaffiche les cases (et ce qui a déjà été installé)
      $('install-progress').hidden = true;
      setEngine('error', 'engine.installStopped');
      let msg = e.message || String(e);
      if (e.code === 'NETWORK' || e.code === 'HTTP') msg += tr('install.network');
      err.textContent = msg;
      err.hidden = false;
    }
  }

  function renderModelSelect(installed, current) {
    L.Panel.choices($('model'), {
      options: installed.map((m) => ({ value: m.id, label: modelLabel(m) })),
      value: current,
      onPick: (id) => {
        if (id === app.modelId) return;
        store.set('lowsper.model', id);
        location.reload();
      },
    });
    $('model').hidden = installed.length < 2;
    $('v-model').textContent = modelLabel(installed.find((m) => m.id === current) || installed[0]);
    $('model-current').textContent = tr('set.modelCurrent', {
      current: modelLabel(installed.find((m) => m.id === current) || installed[0]),
      list: installed.map(modelLabel).join(', '),
    });
  }

  // ---------------------------------------------------------------------------
  // Branchements
  // ---------------------------------------------------------------------------

  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
    $('with-others').checked = false;
    $('with-others').disabled = true;
    $('with-others').parentElement.title = tr('set.withOthersUnsupported');
  }

  $('install').addEventListener('click', install);
  $('speed-test').addEventListener('click', () => speedTest(false));
  // Thème clair / sombre : bouton de l'en-tête et réglage « Affichage »
  function renderTheme() {
    const mode = L.Theme.effective();
    const btn = $('theme-toggle');
    btn.dataset.mode = mode;
    btn.setAttribute('aria-label', mode === 'dark' ? tr('theme.toLight') : tr('theme.toDark'));
    L.Panel.choices($('theme'), {
      options: ['auto', 'light', 'dark'].map((v) => ({ value: v, label: tr('set.theme.' + v) })),
      value: L.Theme.stored(),
      onPick: (v) => {
        L.Theme.set(v);
        renderTheme();
      },
    });
    $('v-theme').textContent = tr('set.theme.' + L.Theme.stored());
    if (app.pip) L.Theme.apply(L.Theme.stored(), app.pip.document);
  }
  $('theme-toggle').addEventListener('click', () => {
    L.Theme.toggle();
    renderTheme();
  });
  try {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', renderTheme);
  } catch {
    /* navigateur ancien : le thème suit au prochain lancement */
  }
  renderTheme();

  // Langue de l'interface (i18n.js) : réglage de l'onglet Transcription, choix mémorisé (lowsper.opt.lang)
  function renderUiLang() {
    L.Panel.choices($('ui-lang'), {
      options: ['fr', 'en'].map((v) => ({ value: v, label: LANG_NAMES[v], lang: v })),
      value: L.i18n.lang(),
      onPick: (v) => L.i18n.setLang(v),
    });
    $('v-ui-lang').textContent = LANG_NAMES[L.i18n.lang()];
    $('v-ui-lang').lang = L.i18n.lang();
  }
  /**
   * Réécrit les textes calculés par ce fichier dans la nouvelle langue. Les textes fixes de la
   * page sont déjà traduits par i18n.js. La note d'une réunion garde la langue qu'elle avait au
   * début (meta.noteLang) : seule l'interface change.
   */
  function relabel() {
    renderUiLang();
    renderSettingsValues();
    renderSoundCheck();
    if (app.pip) L.i18n.apply(app.pip.document);
    if (app.engineStatus) setEngine(app.engineStatus.state, app.engineStatus.key, app.engineStatus.vars);
    renderTheme();
    renderSaved();
    renderMemory();
    renderFixes();
    renderVariables();
    renderProfiles();
    renderPrompts();
    renderLocalAI(!!lai.abort);
    if (lai.status) $('lai-status').textContent = tr(lai.status);
    if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia)
      $('with-others').parentElement.title = tr('set.withOthersUnsupported');
    const installed = self.LOWSPER_INSTALLED || [];
    if (installed.length && app.modelId) renderModelSelect(installed, app.modelId);
    else $('model-current').textContent = tr('set.noModel');
    const inUse = installed.find((m) => m.id === app.modelId);
    if (inUse) $('foot-model').textContent = modelLabel(inUse);
    const known = app.modelId && store.get('lowsper.speed.' + app.modelId);
    if (known) {
      try {
        $('speed-result').textContent = tr('speed.last', { pct: Math.round(JSON.parse(known).load * 100) });
      } catch {}
    }
    renderPauseLabels(false);
    if (app.state === 'recording') renderQuickNotes();
    if (app.state === 'install') {
      // Pendant le téléchargement, l'écran n'est pas redessiné : seul le bouton change de langue
      if (app.installing) $('install').textContent = tr('install.running');
      else showInstall();
    }
    if (app.state === 'done' && app.transcript) {
      renderDoneInfo();
      renderExport(app.transcript);
      renderDoneText();
      renderSummaryButton();
      renderSuspects();
      renderGaps();
      renderFinished();
      if (app.draftsDone) app.improvedPending = true;
      renderDrafts();
    }
    if (!$('recover').hidden) renderRecovery();
    updateQueue();
  }
  L.i18n.onChange(relabel);

  // Menu de langue de l'écran de bienvenue (composant commun, menu.js)
  const LANG_NAMES = { fr: 'Français', en: 'English' };
  app.langMenu = L.Menu.attach({
    button: $('lang-btn'),
    menu: $('lang-list'),
    items: () => L.i18n.LANGS.map((l) => ({ value: l, label: LANG_NAMES[l], lang: l, checked: l === L.i18n.lang() })),
    onSelect: (l) => L.i18n.setLang(l),
  });
  function renderLangMenu() {
    const lang = L.i18n.lang();
    $('lang-current').textContent = LANG_NAMES[lang];
    $('lang-current').lang = lang;
  }
  // Appelée aussi par setState(), avant que le menu existe : déclaration de fonction
  function closeLangMenu() {
    if (app.langMenu) app.langMenu.close(false);
  }
  renderLangMenu();
  L.i18n.onChange(renderLangMenu);

  renderUiLang();

  // --- Paramètres : trois onglets, listes groupées, sous-écrans (panel.js, decision.md §30) ---
  // Valeur affichée à droite d'une ligne : le choix actuel, ou un nombre
  function renderSettingsValues() {
    const langs = spokenLanguages();
    $('v-language').textContent =
      langs.length > 2 ? tr('set.selectedCount', { n: langs.length }) : langs.map((c) => tr('lang.' + c)).join(', ');
    const terms = ($('glossary').value || '')
      .split(/[,;\n]+/)
      .map((x) => x.trim())
      .filter(Boolean);
    $('v-glossary').textContent = String(terms.length);
    $('v-fixes').textContent = String(learnedFixes().length);
    const vocab = selectedVocab();
    $('v-vocab').textContent =
      vocab.length > 2
        ? tr('set.selectedCount', { n: vocab.length })
        : vocab.map((id) => L.Vocabulary.label(id)).join(', ') || tr('set.none');
    $('v-people').textContent = store.get('lowsper.opt.people') || tr('set.peopleAuto');
    $('v-power').textContent = tr('power.' + (store.get('lowsper.power') || 'balanced'));
  }

  // Langues parlées : liste à cocher (languages.js). Le moteur reconnaît celle de chaque passage
  // parmi les langues cochées ; il en faut au moins une.
  function renderLanguage() {
    const langs = spokenLanguages();
    L.Panel.checklist($('language'), {
      // Nom dans la langue elle-même (« Español »), et dessous dans celle de l'interface s'il diffère
      options: L.Languages.LIST.map((l) => {
        const label = tr('lang.native.' + l.code);
        const name = tr('lang.' + l.code);
        const sub = l.quality === 'warn' ? tr('set.langWarn', { lang: name }) : name !== label ? name : '';
        return { value: l.code, label, lang: l.code, sub };
      }),
      values: langs,
      onToggle: (code, on) => {
        const set = new Set(spokenLanguages());
        if (on) set.add(code);
        else set.delete(code);
        if (!set.size) toast(tr('set.langKeepOne'), 4000);
        else L.Languages.write((k, v) => store.set(k, v), [...set]);
        renderLanguage();
        renderSettingsValues();
      },
    });
  }
  function renderPower() {
    L.Panel.choices($('power'), {
      options: ['eco', 'balanced', 'max'].map((v) => ({
        value: v,
        label: tr('power.' + v),
        sub: tr('power.' + v + '.sub'),
      })),
      value: store.get('lowsper.power') || 'balanced',
      onPick: (v) => {
        store.set('lowsper.power', v);
        if (app.mainAssets) app.limits = computeLimits(app.mainAssets.device);
        pump();
        renderSettingsValues();
      },
    });
  }
  function renderVocab() {
    L.Panel.checklist($('vocab-list'), {
      options: Object.keys(L.Vocabulary.PRESETS).map((id) => ({ value: id, label: L.Vocabulary.label(id) })),
      values: selectedVocab(),
      onToggle: (id, on) => {
        const set = new Set(selectedVocab());
        if (on) set.add(id);
        else set.delete(id);
        // Ordre du catalogue gardé, comme avant
        store.set(
          'lowsper.vocab',
          Object.keys(L.Vocabulary.PRESETS)
            .filter((x) => set.has(x))
            .join(',')
        );
        renderSettingsValues();
      },
    });
  }
  function renderMemoryDays() {
    L.Panel.choices($('memory-days'), {
      options: ['30', '90', '180'].map((v) => ({ value: v, label: tr('set.memoryDays.' + v) })),
      value: String(app.memory.keepDays),
      onPick: (v) => {
        app.memory.setKeepDays(Number(v));
        renderMemory();
      },
    });
  }

  $('memory-on').addEventListener('change', (e) => {
    if (e.target.checked && !confirm(tr('memory.confirm'))) {
      e.target.checked = false;
      return;
    }
    app.memory.setEnabled(e.target.checked);
    renderMemory();
  });
  $('memory-clear').addEventListener('click', () => {
    if (!confirm(tr('memory.clearConfirm'))) return;
    app.memory.clear();
    renderMemory();
    toast(tr('memory.cleared'));
  });
  renderMemory();
  $('install-back').addEventListener('click', () => setState('idle'));
  $('add-model').addEventListener('click', () => {
    closeSettings();
    if (app.state === 'recording' || app.state === 'finishing') {
      toast(tr('install.busy'));
      return;
    }
    showInstall();
  });

  // Dossier Lowsper accordé (copie des réglages, dossier de notes par défaut) : connu de façon
  // asynchrone (IndexedDB), relu à l'ouverture des paramètres et après l'installation
  app.hasLowsper = false;
  async function refreshLowsper() {
    let dir = null;
    try {
      dir = await L.Settings.folder();
    } catch {}
    const had = app.hasLowsper;
    app.hasLowsper = !!dir;
    if (had !== app.hasLowsper) {
      renderProfiles();
      renderPlace();
    } else renderProfileAccess();
  }
  refreshLowsper();

  const panelTabs = L.Panel.tabs($('set-tabs'));
  const panelPages = L.Panel.pages($('settings'), $('set-main'), (name) => {
    if (name === 'place' || name === 'folder' || name === 'format' || name === 'prompt') renderProfiles();
    if (name === 'prompts') renderPrompts();
    if (name === 'language') renderLanguage();
    if (name === 'power') renderPower();
    if (name === 'vocab') renderVocab();
    if (name === 'memory-days') renderMemoryDays();
    if (name === 'fixes') renderFixes();
  });
  /**
   * Roue crantée : panneau Paramètres, accessible à tout moment. o.tab : onglet à montrer,
   * o.page : sous-écran à ouvrir directement (« Nouvel emplacement… » de l'accueil).
   */
  function openSettings(o) {
    const opt = o && o.tab ? o : {};
    // Emplacement montré : celui choisi sur l'accueil (« Enregistrer la note dans »)
    app.editProfileId = L.Notes.current().id;
    renderProfiles();
    renderPrompts();
    renderMemory();
    renderFixes();
    renderSettingsValues();
    renderSaved();
    refreshLowsper();
    const d = $('settings');
    panelPages.back();
    panelTabs.select(opt.tab || 'transcription');
    if (!d.open) d.showModal();
    if (opt.page) panelPages.show(opt.page);
  }
  function closeSettings() {
    const d = $('settings');
    if (d.open) d.close();
  }
  /*
   * Avant la fenêtre de choix de dossier du navigateur, qui s'ouvre sur Téléchargements sans rien
   * dire : pourquoi Lowsper la demande et quel dossier choisir, chemin compris (decision.md §57).
   * Le navigateur ne peut pas ouvrir sa fenêtre directement sur ce dossier (seulement sur un dossier
   * connu, comme Téléchargements, ou déjà autorisé). « Plus tard » : plus de question avant le
   * prochain lancement ; les réglages restent gardés par le navigateur.
   */
  L.askLowsperFolder = () =>
    new Promise((resolve, reject) => {
      const later = () => Object.assign(new Error(tr('err.cancelled')), { code: 'CANCELLED' });
      if (app.folderLater) return reject(later());
      const d = $('folder-ask');
      const err = $('folder-ask-error');
      $('folder-ask-path').textContent = L.pageFolder();
      err.hidden = true;
      const finish = (fn, v) => {
        $('folder-ask-pick').onclick = null;
        $('folder-ask-later').onclick = null;
        d.oncancel = null;
        if (d.open) d.close();
        fn(v);
      };
      $('folder-ask-pick').onclick = async () => {
        try {
          finish(resolve, await L.pickLowsperFolder()); // doit suivre immédiatement le clic
        } catch (e) {
          if (e.code === 'CANCELLED') return;
          err.textContent = e.message;
          err.hidden = false;
        }
      };
      const giveUp = (e) => {
        if (e) e.preventDefault();
        app.folderLater = true;
        finish(reject, later());
      };
      $('folder-ask-later').onclick = () => giveUp();
      d.oncancel = giveUp;
      d.showModal();
      $('folder-ask-pick').focus();
    });

  // À la fermeture des paramètres (geste de l'utilisateur) : copie des réglages dans le dossier
  // Lowsper si quelque chose a changé. Le dossier est d'ordinaire accordé dès l'installation.
  $('settings').addEventListener('close', () => {
    // Vers l'écran d'installation (« Installer ou ajouter des modèles ») : l'installation demande
    // elle-même le dossier, avec son explication, puis recopie les réglages (§57)
    if (app.state === 'install') return;
    L.Settings.save({ interactive: true })
      .then(renderSaved)
      .then(refreshLowsper)
      .catch((e) => console.warn('Réglages non copiés dans le dossier', e));
  });
  /** Phrase sous la rubrique « Mots » : où sont gardés les réglages. */
  function renderSaved() {
    const st = L.Settings.status();
    const line = $('settings-saved');
    if (typeof window.showDirectoryPicker !== 'function') line.textContent = tr('set.savedBrowser');
    else line.textContent = tr(st.savedAt && !st.dirty ? 'set.savedFolder' : 'set.savedPending');
  }
  renderSaved();
  if (L.Settings.status().restored.length) {
    toast(tr('set.restored'), 7000);
  }
  $('settings-open').addEventListener('click', () => openSettings());
  $('settings-close').addEventListener('click', closeSettings);
  $('settings').addEventListener('click', (e) => {
    if (e.target === $('settings')) closeSettings(); // clic à côté du panneau
  });

  // --- Sauvegarde : exporter et importer, seulement pour déplacer les réglages vers un autre PC ---
  $('settings-export').addEventListener('click', () => {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, '0');
    const name = `lowsper-reglages_${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}.json`;
    download(JSON.stringify(L.Settings.exportData(), null, 2) + '\n', name, 'application/json');
  });
  $('settings-import').addEventListener('click', () => $('settings-import-file').click());
  $('settings-import-file').addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    let data;
    try {
      data = L.Settings.parseImport(await file.text());
    } catch {
      toast(tr('set.importBad', { file: file.name }), 7000);
      return;
    }
    if (!confirm(tr('set.importConfirm', { file: file.name, n: Object.keys(data).length }))) return;
    const n = L.Settings.importData(data);
    // Après rechargement : un message, et la copie dans le dossier Lowsper à la prochaine fermeture
    try {
      sessionStorage.setItem('lowsper.imported', String(n));
    } catch {}
    try {
      await L.Settings.save();
    } catch {}
    location.reload();
  });
  try {
    const n = sessionStorage.getItem('lowsper.imported');
    if (n) {
      sessionStorage.removeItem('lowsper.imported');
      toast(tr('set.imported', { n: Number(n) }), 7000);
    }
  } catch {}

  // Vocabulaires métier intégrés (vocabulary.js) : liste à cocher, mémorisée sur ce poste
  renderVocab();
  // Options : mémorisées comme le reste
  for (const id of ['with-others', 'distinguish', 'autopip', 'highlights']) {
    const v = store.get('lowsper.opt.' + id);
    if (v != null && !$(id).disabled) $(id).checked = v === '1';
    $(id).addEventListener('change', (e) => store.set('lowsper.opt.' + id, e.target.checked ? '1' : '0'));
  }
  // Nombre de personnes (réglage gardé, vide = automatique) : un plafond pour la distinction des voix
  $('people').value = store.get('lowsper.opt.people') || '';
  $('people').addEventListener('input', (e) => {
    const n = parseInt(e.target.value, 10);
    store.set('lowsper.opt.people', n >= 2 && n <= 30 ? String(n) : '');
    renderSettingsValues();
  });
  $('glossary').value = store.get('lowsper.glossary') || '';
  $('glossary').addEventListener('input', (e) => {
    store.set('lowsper.glossary', e.target.value);
    renderSettingsValues();
  });
  $('fix-apply').addEventListener('click', applyFix);
  $('gaps-retry').addEventListener('click', retryGaps);
  // Journal technique : depuis l'écran de fin ou les paramètres (aucun texte de réunion)
  function downloadJournal() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, '0');
    const name = `lowsper-journal_${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}_${pad(d.getHours())}h${pad(d.getMinutes())}.txt`;
    const head = tr('done.journalHead');
    download(head + app.journalLines.join('\n') + '\n', name, 'text/plain');
  }
  $('journal-dl').addEventListener('click', downloadJournal);
  $('set-journal').addEventListener('click', downloadJournal);
  $('set-fix-add').addEventListener('click', addFixFromSettings);
  $('set-fix-right').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') addFixFromSettings();
  });
  $('fix-right').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') applyFix();
  });
  renderFixes();
  renderSettingsValues();
  /**
   * « Démarrer » : la fenêtre « Avant de commencer » explique les trois étapes à venir, sauf si
   * l'utilisateur a coché « Ne plus afficher ». Le clic sur « Continuer » sert de geste de
   * l'utilisateur pour le partage d'écran, que le navigateur exige.
   */
  function askBeforeStart() {
    if (app.state !== 'idle' || $('start').disabled) return;
    if (store.get('lowsper.opt.skipBefore') === '1') return start();
    $('before-skip').checked = false;
    $('before').showModal();
    $('before-continue').focus();
  }
  $('start').addEventListener('click', askBeforeStart);
  $('before-continue').addEventListener('click', () => {
    if ($('before-skip').checked) {
      store.set('lowsper.opt.skipBefore', '1');
      $('show-before').checked = false;
    }
    $('before').close();
    start();
  });
  $('before-cancel').addEventListener('click', () => $('before').close());

  /*
   * Test du son de la réunion (decision.md §56), en dehors de toute réunion. Son du système
   * d'abord : Lowsper joue un signal et vérifie qu'il revient, sans rien demander d'autre. Sinon,
   * le son de toutes les applications, avec un son lancé dans une autre application (ce chemin
   * exclut le son de ce navigateur). Le chemin qui laisse passer le son est retenu pour les
   * réunions, comme quand il est appris pendant une réunion (§55).
   */
  function renderSoundCheck() {
    const verified = store.get('lowsper.sound.verified');
    const can = !!(navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia);
    $('sound-check').hidden = !can || !!verified || !$('with-others').checked;
    $('row-sound-test').hidden = !can;
    $('v-sound-test').textContent = tr(verified === 'apps' ? 'st.vApps' : verified ? 'st.vSystem' : 'st.vNone');
  }

  function soundTestStep(key, actions, vars) {
    $('sound-test-text').textContent = tr(key, vars);
    const box = $('sound-test-actions');
    box.textContent = '';
    for (const [label, run, primary] of actions || []) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn' + (primary ? ' primary' : '');
      b.textContent = tr(label);
      b.addEventListener('click', run);
      box.appendChild(b);
    }
    const first = box.querySelector('button') || $('sound-test-close');
    first.focus();
  }

  function soundTestDone(path) {
    const learned = L.Meeting.soundLearned(path, app.windows11, L.canRestrictOwnAudio());
    store.set('lowsper.share.surface', learned);
    store.set('lowsper.sound.verified', learned);
    journal('test-son', { essai: path, son: 'entendu', retenu: learned });
    renderSoundCheck();
    soundTestStep(path === 'apps' ? 'st.okApps' : 'st.okSystem');
  }

  const stopShare = (stream) => {
    for (const t of [...stream.getTracks(), ...(stream._lowsperVideo || [])]) t.stop();
  };

  async function soundTestRun(path) {
    const T = L.SoundTest;
    const busy = (key) => soundTestStep(key);
    let stream;
    try {
      stream = await L.getSystemAudio(path);
    } catch (err) {
      journal('test-son', { essai: path, erreur: err && (err.code || err.name) });
      if (err && err.name === 'NotAllowedError')
        return soundTestStep('st.cancelled', [['st.retry', () => soundTestRun(path), true]]);
      if (path === 'system' && L.canRestrictOwnAudio())
        return soundTestStep('st.systemError', [['st.tryApps', () => soundTestRun('apps'), true]], {
          error: (err && (err.message || err.name)) || '',
        });
      return soundTestStep('st.none');
    }
    app.soundTestStream = stream;
    try {
      if (path === 'system') {
        busy('st.listening');
        if (await T.probeTone(stream, 4000)) return soundTestDone('system');
        journal('test-son', { essai: 'system', son: 'muet' });
        return L.canRestrictOwnAudio()
          ? soundTestStep('st.systemSilent', [['st.tryApps', () => soundTestRun('apps'), true]])
          : soundTestStep('st.none');
      }
      busy('st.playOther');
      if (await T.waitForSound(stream, 30000, () => !$('sound-test').open)) return soundTestDone('apps');
      journal('test-son', { essai: 'apps', son: 'muet' });
      if ($('sound-test').open) soundTestStep('st.none');
    } finally {
      stopShare(stream);
      app.soundTestStream = null;
    }
  }

  function openSoundTest() {
    if (app.state !== 'idle') return;
    if ($('settings').open) $('settings').close();
    $('sound-test').showModal();
    soundTestStep('st.intro', [['st.start', () => soundTestRun('system'), true]]);
  }
  $('sound-check-btn').addEventListener('click', openSoundTest);
  $('row-sound-test').addEventListener('click', openSoundTest);
  $('sound-test-close').addEventListener('click', () => $('sound-test').close());
  $('sound-test').addEventListener('close', () => {
    if (app.soundTestStream) stopShare(app.soundTestStream);
  });
  $('with-others').addEventListener('change', renderSoundCheck);
  renderSoundCheck();
  // Paramètres : remettre la fenêtre après « Ne plus afficher »
  $('show-before').checked = store.get('lowsper.opt.skipBefore') !== '1';
  $('show-before').addEventListener('change', (e) => store.set('lowsper.opt.skipBefore', e.target.checked ? '0' : '1'));
  // Profils de sortie
  $('export-folder').addEventListener('click', saveToFolder);
  $('export-copy').addEventListener('click', saveCopy);
  // « Enregistrer la note dans » : menu des profils (composant commun, menu.js)
  L.Menu.attach({
    button: $('place-btn'),
    menu: $('place-list'),
    items: () =>
      L.Notes.list().map((p) => ({
        value: p.id,
        label: p.name,
        sub: p.folderName ? tr('home.inFolder', { folder: p.folderName }) : folderLabel(p),
        checked: p.id === L.Notes.current().id,
      })),
    actions: () => [{ id: 'new', label: tr('home.newPlace') }],
    onSelect: (id) => {
      L.Notes.select(id);
      renderPlace();
      renderProfileAccess();
    },
    onAction: () => {
      // Nouvel emplacement : créé tout de suite, sa page s'ouvre dans les paramètres
      openSettings({ tab: 'notes' });
      newPlace();
    },
  });
  $('profile-allow').addEventListener('click', allowProfileFolder);
  function newPlace() {
    const p = L.Notes.newProfile(tr('prof.new'), L.Notes.list());
    L.Notes.saveAll([...L.Notes.list(), p]);
    app.editProfileId = p.id;
    panelPages.show('place', $('prof-new'));
    $('prof-name').focus();
    $('prof-name').select();
  }
  $('prof-new').addEventListener('click', newPlace);
  $('prof-delete').addEventListener('click', async () => {
    const p = L.Notes.list().find((x) => x.id === app.editProfileId);
    if (!p || p.id === L.Notes.DEFAULT_ID || !confirm(tr('prof.deleteConfirm', { name: p.name }))) return;
    await L.Notes.forgetFolder(p.id);
    L.Notes.saveAll(L.Notes.list().filter((x) => x.id !== p.id));
    if (L.Notes.current().id === p.id) L.Notes.select(L.Notes.DEFAULT_ID);
    app.editProfileId = L.Notes.DEFAULT_ID;
    renderProfiles();
  });
  $('prof-folder-pick').addEventListener('click', async () => {
    try {
      const name = await L.Notes.pickFolder(app.editProfileId);
      if (name) updateProfile(app.editProfileId, { folderName: name });
    } catch (e) {
      toast(e.code === 'unsupported' ? e.message : tr('prof.folderError', { error: e.message }), 8000);
    }
    renderProfiles();
  });
  $('prof-folder-clear').addEventListener('click', async () => {
    await L.Notes.forgetFolder(app.editProfileId);
    updateProfile(app.editProfileId, { folderName: '' });
    renderProfiles();
  });
  $('prof-front').addEventListener('change', () => {
    const p = L.Notes.list().find((x) => x.id === app.editProfileId);
    updateProfile(p.id, {
      front: Object.assign(p.front, { enabled: $('prof-front').checked }),
    });
    renderProfiles();
  });
  $('ai-new').addEventListener('click', () => {
    app.editPromptId = L.Notes.newPrompt(tr('ai.new'));
    renderPrompts();
    $('ai-name').select();
  });
  $('ai-remove').addEventListener('click', () => {
    const p = L.Notes.prompts().find((x) => x.id === app.editPromptId);
    if (!p.builtin && !confirm(tr('ai.deleteConfirm', { name: p.name }))) return;
    L.Notes.removePrompt(p.id);
    renderPrompts();
  });
  $('ai-name').addEventListener('input', () => {
    L.Notes.savePrompt(app.editPromptId, {
      name: $('ai-name').value.trim() || tr('ai.fallbackName'),
    });
    fillPromptChoices($('ai-select'), app.editPromptId, (id) => {
      app.editPromptId = id;
      renderPrompts();
    });
  });
  $('ai-text').addEventListener('input', () => {
    L.Notes.savePrompt(app.editPromptId, { text: $('ai-text').value });
    const p = L.Notes.prompts().find((x) => x.id === app.editPromptId);
    $('ai-remove').disabled = p.builtin && !p.modified;
  });
  // --- IA intégrée du navigateur : sonde et essai sur une réunion fictive (decision.md §23) ---
  const lai = { states: [], trials: {}, abort: null };
  function laiReport() {
    return L.LocalAI.report({
      probe: lai.states,
      trials: lai.trials,
      browser: L.Browser.name(),
      userAgent: navigator.userAgent,
      protocol: location.protocol,
      secure: window.isSecureContext,
    });
  }
  function renderLocalAI(busy) {
    const ul = $('lai-states');
    ul.textContent = '';
    for (const s of lai.states) {
      const li = document.createElement('li');
      const b = document.createElement('strong');
      b.textContent = tr('rec.speaker', { name: L.LocalAI.apiName(s.id) }) + ' ';
      li.appendChild(b);
      const explain = L.LocalAI.stateText(s.state);
      li.appendChild(document.createTextNode(explain + (s.detail ? ` (${s.detail})` : '')));
      li.className = L.LocalAI.usable(s.state) ? 'ok' : 'ko';
      ul.appendChild(li);
    }
    const any = lai.states.some((s) => L.LocalAI.usable(s.state));
    $('lai-probe').disabled = !!busy;
    $('lai-trial').hidden = !any;
    $('lai-trial').disabled = !!busy;
    $('lai-stop').hidden = !busy;
    $('lai-copy').hidden = !lai.states.length || !!busy;
    const results = Object.keys(lai.trials).length;
    $('lai-out').hidden = !results;
    if (results) $('lai-out').textContent = laiReport().split('\n').slice(2).join('\n');
  }
  $('lai-probe').addEventListener('click', async () => {
    $('lai-status').textContent = tr('lai.checking');
    lai.trials = {};
    renderLocalAI(true);
    lai.states = await L.LocalAI.probe();
    const any = lai.states.some((s) => L.LocalAI.usable(s.state));
    lai.status = any ? 'lai.usableHere' : 'lai.notUsable';
    $('lai-status').textContent = tr(lai.status);
    renderLocalAI(false);
  });
  $('lai-trial').addEventListener('click', async () => {
    const todo = lai.states.filter((s) => L.LocalAI.usable(s.state));
    if (todo.some((s) => s.state !== 'available') && !confirm(tr('lai.downloadConfirm'))) return;
    lai.abort = new AbortController();
    lai.trials = {};
    renderLocalAI(true);
    for (const s of todo) {
      if (lai.abort.signal.aborted) break;
      $('lai-status').textContent = tr('lai.writing', { name: L.LocalAI.apiName(s.id) });
      try {
        lai.trials[s.id] = await L.LocalAI.trial(s.id, {
          signal: lai.abort.signal,
          onProgress: (f) => {
            $('lai-progress').hidden = f >= 1;
            $('lai-progress').value = f;
            $('lai-status').textContent = tr('lai.downloadPct', { pct: Math.round(f * 100) });
          },
        });
      } catch (e) {
        lai.trials[s.id] = {
          error: (e && (e.name ? e.name + ' : ' : '') + e.message) || String(e),
        };
      }
      $('lai-progress').hidden = true;
      renderLocalAI(true);
    }
    const aborted = lai.abort.signal.aborted;
    lai.abort = null;
    lai.status = aborted ? 'lai.stopped' : 'lai.done';
    $('lai-status').textContent = tr(lai.status);
    renderLocalAI(false);
  });
  $('lai-stop').addEventListener('click', () => lai.abort && lai.abort.abort());
  $('lai-copy').addEventListener('click', () => copy(laiReport()));
  $('prof-links').addEventListener('change', () =>
    updateProfile(app.editProfileId, { links: $('prof-links').checked })
  );
  bindProfileField('prof-name', (p, el) => ({
    name: el.value.trim() || tr('prof.fallbackName'),
  }));
  bindProfileField('prof-filename', (p, el) => ({ fileName: el.value }));
  bindProfileField('prof-template', (p, el) => ({ template: el.value }));
  bindProfileField('prof-tags', (p, el) => ({
    front: Object.assign(p.front, { tags: el.value }),
  }));
  bindProfileField('prof-extra', (p, el) => ({
    front: Object.assign(p.front, { extra: el.value }),
  }));
  $('prof-template-reset').addEventListener('click', () => {
    updateProfile(app.editProfileId, {
      template: L.Notes.DEFAULT_TEMPLATE,
      fileName: L.Notes.DEFAULT_FILENAME,
    });
    renderProfiles();
  });
  function renderVariables() {
    const dl = $('prof-vars');
    dl.replaceChildren();
    for (const [name, desc] of L.Notes.VARIABLES) {
      const dt = document.createElement('dt');
      const code = document.createElement('code');
      code.textContent = `{{${name}}}`;
      dt.appendChild(code);
      const dd = document.createElement('dd');
      dd.textContent = desc();
      dl.append(dt, dd);
    }
  }
  renderVariables();
  renderProfiles();
  renderPrompts();
  // Import : bouton, sélection de fichiers, glisser-déposer (n'importe où dans la page)
  $('import-pick').addEventListener('click', () => $('import-input').click());
  $('import-input').addEventListener('change', () => {
    const files = [...$('import-input').files];
    $('import-input').value = '';
    importFiles(files);
  });
  $('import-cancel').addEventListener('click', () => {
    if (app.importAbort) app.importAbort.abort();
    $('import-text').textContent = tr('import.cancelling');
  });
  const canDrop = () => app.state === 'idle' || app.state === 'done';
  document.addEventListener('dragover', (e) => {
    // Sans cela, le navigateur ouvrirait le fichier déposé à la place de Lowsper
    e.preventDefault();
    if (canDrop()) $('view-idle').classList.add('dragging');
  });
  document.addEventListener('dragleave', (e) => {
    if (!e.relatedTarget) $('view-idle').classList.remove('dragging');
  });
  document.addEventListener('drop', (e) => {
    e.preventDefault();
    $('view-idle').classList.remove('dragging');
    if (canDrop() && e.dataTransfer && e.dataTransfer.files.length) importFiles(e.dataTransfer.files);
  });
  $('pause').addEventListener('click', togglePause);
  $('stop').addEventListener('click', stop);
  $('mini-stop').addEventListener('click', stop);
  $('mini-pause').addEventListener('click', togglePause);
  $('mic-mute').addEventListener('click', () => setMuted(!app.micMuted));
  $('mini-mute').addEventListener('click', () => setMuted(!app.micMuted));
  // « Comment corriger » : l'explication, avec un bouton pour partager de nouveau le son
  $('others-fix').addEventListener('click', () => notice(tr('meet.fixHelp'), 'others'));
  $('others-add').addEventListener('click', addOthers);
  $('others-add').hidden = !(navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia);
  // Nom de la réunion, modifiable pendant la réunion (note et contexte donné à Whisper)
  $('meet-title').addEventListener('input', () => {
    if (!app.transcript || app.state !== 'recording') return;
    app.transcript.meta.title = $('meet-title').value.trim();
    app.transcript.save();
  });
  // Texte en direct derrière un interrupteur, masqué par défaut ; le choix est gardé
  $('show-live').checked = store.get('lowsper.opt.showLive') === '1';
  $('live').hidden = !$('show-live').checked;
  $('show-live').addEventListener('change', (e) => {
    store.set('lowsper.opt.showLive', e.target.checked ? '1' : '0');
    $('live').hidden = !e.target.checked;
    if (e.target.checked) renderLive();
    fitLive();
  });
  /**
   * Texte en direct : il prend la hauteur qui reste dans la fenêtre, et c'est lui qui défile, pas
   * la page (decision.md §52). Plancher de 120 px : une fenêtre très basse défile comme avant.
   */
  function fitLive() {
    const box = $('live');
    if (box.hidden || $('view-rec').hidden) return;
    const top = box.getBoundingClientRect().top + window.scrollY;
    const h = Math.max(120, Math.floor(window.innerHeight - top - 12));
    box.style.height = h + 'px';
    // Marges du bas de page : ce qui dépasse encore est retiré du texte en direct
    const over = document.documentElement.scrollHeight - window.innerHeight;
    if (over > 0) box.style.height = Math.max(120, h - over) + 'px';
  }
  window.addEventListener('resize', fitLive);
  // Ce qui est au-dessus change de hauteur : notes rapides ajoutées, message affiché ou retiré
  const aboveLive = new ResizeObserver(() => fitLive());
  for (const id of ['qn-list', 'rec-notice', 'row-others']) aboveLive.observe($(id));
  $('chain').addEventListener('click', chainNext);
  // Notes rapides : l'heure retenue est celle de la première frappe, Entrée ajoute, Échap efface
  $('qn-input').addEventListener('input', () => {
    if (!$('qn-input').value.trim()) app.qnStart = null;
    else if (app.qnStart == null && app.state === 'recording') app.qnStart = meetingNow();
  });
  $('qn-input').addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !$('qn-input').value) return;
    e.preventDefault();
    e.stopPropagation();
    $('qn-input').value = '';
    app.qnStart = null;
  });
  $('qn-form').addEventListener('submit', (e) => {
    e.preventDefault();
    if (app.state !== 'recording') return;
    const note = flushQuickNote();
    if (note) $('qn-status').textContent = tr('qn.added', { t: L.formatTime(note.t) });
    $('qn-input').focus();
  });
  // Écran de fin : « Et maintenant ? »
  $('download').addEventListener('click', () => {
    const t = app.transcript;
    const n = noteOf(t);
    download(n.content, n.name);
    // Cette copie contient les retouches : plus rien à signaler
    if (t.export && t.export.where === 'telechargements') {
      Object.assign(t.export, { savedAs: n.name, stale: false });
      renderExport(t);
    }
  });
  $('copy').addEventListener('click', () => copy(app.finalMarkdown));
  // « Obtenir un résumé » : consigne choisie (celle du profil par défaut) + note, à coller dans
  // un assistant. Lowsper n'envoie rien : le texte va dans le presse-papiers.
  $('copy-ai').addEventListener('click', async () => {
    if (!app.transcript) return;
    await copy(summaryText());
    app.summaryCopied = true;
    renderSummaryButton();
  });
  L.Menu.attach({
    button: $('ai-choice'),
    menu: $('ai-list'),
    items: () => {
      const current = aiChoice().id;
      return L.Notes.prompts().map((p) => ({
        value: p.id,
        label: p.name + (p.modified ? tr('ai.modified') : ''),
        checked: p.id === current,
      }));
    },
    onSelect: (id) => {
      app.aiChoice = id;
      app.summaryCopied = false;
      renderAiChoice();
      renderSummaryButton();
    },
  });
  $('ai-see').addEventListener('click', () => {
    $('ai-preview').textContent = summaryText();
    $('ai-dialog').showModal();
    $('ai-preview').scrollTop = 0;
  });
  $('copy-cr').addEventListener('click', () => app.transcript && copy(app.transcript.minutes()));
  $('cr-dialog-close').addEventListener('click', () => $('cr-dialog').close());
  $('ai-dialog-close').addEventListener('click', () => $('ai-dialog').close());
  $('fix-open').addEventListener('click', () => {
    renderSuspects();
    $('fix-dialog').showModal();
    $('fix-wrong').focus();
  });
  $('fix-close').addEventListener('click', () => $('fix-dialog').close());
  for (const id of ['fix-wrong', 'fix-right'])
    $(id).addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        applyFix();
      }
    });
  // « Nouvelle réunion » : retour à l'accueil (choix du mainteneur, comme la maquette)
  $('again').addEventListener('click', reset);
  $('pip').addEventListener('click', () => openPip());

  $('title').addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    // Touche consommée : sinon le même appui activerait « Continuer », qui vient de recevoir le focus
    e.preventDefault();
    askBeforeStart();
  });

  checkRecovery();
  L.detectWebGPU().then((gpu) => {
    app.gpu = gpu;
    app.gpuChecked = true;
    if (app.state === 'install' && !app.installing) showInstall();
  });
  bootEngine();
})();
