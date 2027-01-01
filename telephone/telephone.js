/*
 * Lowsper sur téléphone : contrôleur de la page (decision.md §78).
 *
 * Même chaîne que sur PC (app/js) : détection de parole, tinyasr, voix, glossaire, compte rendu.
 * Ici, une seule file et un seul moteur, un passage à la fois. Le modèle est gardé dans le stockage
 * du navigateur (Cache Storage) ; le son reste en mémoire et disparaît une fois transcrit.
 */
(function () {
  'use strict';

  const L = window.Lowsper;
  const tr = L.t;
  const $ = (id) => document.getElementById(id);
  L.assetBase = '../app/';

  const MODEL = 'tinyasr-fr';
  const MODEL_CACHE = 'lowsper-modele';
  const FILE_AHEAD = 4; // passages d'avance au plus pendant la lecture d'un fichier
  // Micro posé sur une table, plusieurs personnes : l'anti-écho et la réduction de bruit sont faits
  // pour une voix proche du téléphone, ils ne sont pas demandés. Seul le gain automatique l'est.
  const MIC = { echoCancellation: false, noiseSuppression: false, autoGainControl: true, channelCount: 1 };

  const entry = self.LOWSPER_MANIFEST.catalog.find((m) => m.id === MODEL);
  const app = {
    state: 'boot',
    queue: [],
    busy: false,
    transcript: null,
    capture: null,
    failed: [], // passages en échec, gardés pour un dernier essai à la fin
    voicing: [], // passages transcrits dont les voix sont en cours de calcul
    seq: 0,
    assets: null,
    worker: null,
  };
  window.LowsperTel = app;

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
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // ---------------------------------------------------------------------------
  // Affichage
  // ---------------------------------------------------------------------------
  const VIEWS = {
    setup: 'view-setup',
    idle: 'view-idle',
    recording: 'view-rec',
    working: 'view-work',
    done: 'view-done',
  };

  function setState(state) {
    app.state = state;
    for (const [s, id] of Object.entries(VIEWS)) $(id).hidden = s !== state;
    $('recover').hidden = state !== 'idle' || !app.unfinished;
    window.scrollTo(0, 0);
  }

  function setEngine(state, key, vars) {
    app.engine = [state, key, vars];
    $('engine').dataset.state = state;
    $('engine-text').textContent = tr(key, vars);
  }

  function notice(text) {
    $('notice').textContent = text || '';
    $('notice').hidden = !text;
  }

  function el(tag, text, parent) {
    const e = document.createElement(tag);
    if (text != null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }

  function renderLines(box, paragraphs) {
    const t = app.transcript;
    box.replaceChildren();
    for (const p of paragraphs) {
      const line = el('p', null, box);
      el('b', `${L.formatTime(p.start)} · ${t.speakerName(p)}`, line);
      el('span', p.text, line);
    }
  }

  // ---------------------------------------------------------------------------
  // Modèle : téléchargement vérifié, puis lecture depuis le téléphone
  // ---------------------------------------------------------------------------
  const modelKey = (f) => new URL(`modele/${entry.id}/${entry.revision}/${f.path}`, location.href).href;

  /** Taille de la préparation : le modèle, et les fichiers de la page gardés sur le téléphone. */
  function setupBytes() {
    const m = self.LOWSPER_MANIFEST;
    const parts = [m.runtimes.cpu.wasm, m.vad, ...Object.values(m.speaker.files), ...Object.values(m.tinyasr)].flat();
    return entry.files.reduce((n, f) => n + f.size, 0) + parts.reduce((n, p) => n + p.bytes, m.runtimes.cpu.bytes);
  }

  /** Modèle d'une révision précédente, encore utilisable tant que le nouveau n'est pas téléchargé. */
  async function olderModel() {
    const cache = await caches.open(MODEL_CACHE);
    const old = (await cache.keys()).filter((r) => r.url.includes(`/modele/${entry.id}/`));
    if (entry.files.length !== 1 || !old.length) return null;
    return [await (await cache.match(old[0])).arrayBuffer()];
  }

  async function savedModel() {
    const cache = await caches.open(MODEL_CACHE);
    const files = [];
    for (const f of entry.files) {
      const hit = await cache.match(modelKey(f));
      if (!hit) return null;
      const bytes = await hit.arrayBuffer();
      if (bytes.byteLength !== f.size) return null;
      files.push(bytes);
    }
    return files;
  }

  async function downloadModel(onRatio) {
    const cache = await caches.open(MODEL_CACHE);
    const total = entry.files.reduce((n, f) => n + f.size, 0);
    let done = 0;
    for (const f of entry.files) {
      const bytes = await L.downloadModelFile(entry, f, (n) => onRatio((done += n) / total));
      await cache.put(modelKey(f), new Response(bytes));
    }
    // Version précédente du modèle : sa place est rendue
    const keep = entry.files.map(modelKey);
    for (const req of await cache.keys()) if (!keep.includes(req.url)) await cache.delete(req);
  }

  /** La page elle-même, gardée sur le téléphone. Retourne false si elle aura besoin du réseau. */
  async function keepPage() {
    if (!navigator.serviceWorker) return false;
    try {
      const reg = await navigator.serviceWorker.register('sw.js');
      if (reg.active) return true;
      const sw = reg.installing || reg.waiting;
      return await new Promise((resolve) => {
        const check = () => {
          if (sw.state === 'activated') resolve(true);
          else if (sw.state === 'redundant') resolve(false);
        };
        sw.addEventListener('statechange', check);
        check();
      });
    } catch (e) {
      console.warn('Page non gardée sur le téléphone', e);
      return false;
    }
  }

  async function setup() {
    $('setup').disabled = true;
    $('setup-progress').hidden = false;
    notice('');
    try {
      $('setup-bar').removeAttribute('value');
      $('setup-step').textContent = tr('tel.stepPage');
      const offline = await keepPage();
      await downloadModel((r) => {
        $('setup-bar').value = r;
        $('setup-step').textContent = tr('tel.stepModel', { pct: Math.round(r * 100) });
      });
      // Demande au navigateur de ne pas faire de ménage dans le modèle
      if (navigator.storage && navigator.storage.persist) await navigator.storage.persist().catch(() => false);
      await boot();
      if (!offline) notice(tr('tel.noOffline'));
    } catch (e) {
      console.error(e);
      notice(tr('tel.setupFailed', { error: e.message }));
    } finally {
      $('setup').disabled = false;
      $('setup-progress').hidden = true;
    }
  }

  /** Ce que le navigateur doit savoir faire ; sinon, autant le dire avant de télécharger. */
  function unsupported() {
    const ok =
      window.isSecureContext &&
      typeof WebAssembly === 'object' &&
      typeof DecompressionStream === 'function' &&
      typeof caches === 'object' &&
      typeof Worker === 'function' &&
      navigator.mediaDevices &&
      (window.AudioContext || window.webkitAudioContext);
    return ok ? '' : tr('tel.unsupported');
  }

  async function boot(older) {
    const problem = unsupported();
    if (problem) {
      setEngine('error', 'tel.engineOff');
      notice(problem);
      return;
    }
    const files = older || (await savedModel());
    if (!files) {
      app.older = await olderModel();
      $('setup-older').hidden = !app.older;
      setEngine('idle', 'tel.engineSetup');
      setState('setup');
      return;
    }
    setState('idle');
    $('start').disabled = $('pick').disabled = true;
    try {
      self.LOWSPER_INSTALLED = [{ ...entry, read: async () => ({ texts: {}, files: { modele: files[0] } }) }];
      app.assets = await L.loadAssets(
        (r) => setEngine('loading', 'engine.preparingPct', { pct: Math.round(r * 100) }),
        entry.id
      );
      setEngine('loading', 'engine.starting');
      app.worker = L.createTranscriber(app.assets);
      await app.worker.ready;
      // Deux analyseurs, comme sur PC : la détection de parole n'attend jamais les empreintes de voix
      app.analyzer = new L.Analyzer({ ...app.assets.analysis, speaker: null });
      app.voices = new L.Analyzer(app.assets.analysis);
      await app.analyzer.ready;
      await app.voices.ready.catch(() => (app.voices = null));
      setEngine('ready', 'engine.ready');
      $('start').disabled = $('pick').disabled = false;
      if (!showSpeed()) await measureSpeed();
    } catch (e) {
      console.error(e);
      setEngine('error', 'engine.unavailable');
      notice(tr('start.engineDown', { error: e.message }));
    }
  }

  // ---------------------------------------------------------------------------
  // Vitesse : part du temps réel prise par la transcription (0,2 : 12 s de calcul par minute)
  // ---------------------------------------------------------------------------
  function showSpeed() {
    const load = parseFloat(store.get('lowsper.tel.speed'));
    if (!(load > 0)) return false;
    const key = load <= 0.6 ? 'tel.speedGood' : load <= 1 ? 'tel.speedTight' : 'tel.speedSlow';
    $('speed').textContent = tr('tel.speedResult', { s: Math.max(1, Math.round(load * 60)) }) + ' ' + tr(key);
    return true;
  }

  async function measureSpeed() {
    if (app.busy || app.state !== 'idle') return;
    $('speed').textContent = tr('speed.measuring');
    $('speed-test').disabled = true;
    try {
      // Comme pendant une réunion : transcription et voix calculées en même temps
      const audio = toFloat(new Int16Array(app.worker.sample.slice(0)));
      const t0 = performance.now();
      await Promise.all([
        app.worker.transcribe(audio.slice(), $('lang').value, null),
        app.voices ? new L.SpeakerTracker(app.voices).label(audio, [], null) : null,
      ]);
      store.set('lowsper.tel.speed', String(((performance.now() - t0) / 1000) * (L.AUDIO_RATE / audio.length)));
      showSpeed();
    } catch (e) {
      $('speed').textContent = tr('speed.failed', { error: e.message });
    } finally {
      $('speed-test').disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // File : un passage à la fois
  // ---------------------------------------------------------------------------
  function enqueue(t, seg) {
    seg.id = ++app.seq;
    // En attente, le son tient deux fois moins de place en 16 bits
    const pcm = Int16Array.from(seg.audio, (v) => Math.max(-32768, Math.min(32767, Math.round(v * 32768))));
    seg.audio = { length: pcm.length };
    app.queue.push({ t, seg, pcm, tries: 0 });
    t.markQueued('others', seg);
    pump();
  }

  const toFloat = (pcm) => Float32Array.from(pcm, (v) => v / 32768);
  const pendingFor = (t) =>
    app.queue.filter((j) => j.t === t).length +
    app.voicing.filter((j) => j.t === t).length +
    (app.busy && app.busy.t === t ? 1 : 0);
  const secondsOf = (jobs) => jobs.reduce((n, j) => n + j.pcm.length / L.AUDIO_RATE, 0);

  function promptFor(t) {
    const lang = t.spokenLanguages()[0];
    return L.promptBuilder(app.assets)({ vocab: t.promptVocab(lang), title: t.meta.title, glossary: t.meta.glossary });
  }

  async function pump() {
    // Voix en retard de deux passages : la transcription les attend, la mémoire reste bornée
    if (app.busy || app.hurry || !app.queue.length || app.voicing.length > 1) return;
    const job = app.queue.shift();
    const { t, seg } = job;
    app.busy = job;
    const audio = toFloat(job.pcm);
    let timer;
    try {
      const late = new Promise((_, reject) => {
        const limit = Math.max(60, (audio.length / L.AUDIO_RATE) * 15) * 1000;
        timer = setTimeout(() => reject(new Error(tr('err.notResponding'))), limit);
      });
      const res = await Promise.race([app.worker.transcribe(audio.slice(), t.meta.language, promptFor(t)), late]);
      addVoices(job, audio, res);
    } catch (e) {
      console.warn('Passage en échec', e);
      // Moteur neuf et un second essai ; ensuite, le son est gardé pour un dernier essai à la fin
      app.worker.dispose();
      app.worker = L.createTranscriber(app.assets);
      app.worker.ready.catch(() => {});
      if (t.dropped) return;
      if (++job.tries < 2) app.queue.unshift(job);
      else if (job.last) t.markGap('others', seg);
      else {
        app.failed.push(job);
        notice(tr('tel.engineTrouble'));
      }
    } finally {
      clearTimeout(timer);
      app.busy = null;
      pump();
    }
  }

  /** Voix d'un passage, pendant que le moteur passe au suivant. Dans l'ordre : chaque voix dépend des précédentes. */
  let voicesTurn = Promise.resolve();
  function addVoices(job, audio, res) {
    const { t, seg } = job;
    app.voicing.push(job);
    voicesTurn = voicesTurn.then(async () => {
      try {
        let voices = null;
        if (t.tracker && !t.dropped)
          voices = await t.tracker.label(audio, res.chunks, seg).catch((e) => {
            console.warn('Distinction des voix impossible pour ce passage', e);
            return null;
          });
        if (t.dropped) return; // import annulé : rien n'en est gardé
        t.addSegment('others', seg, res, voices, { block: seg.id });
        t.markDone('others', seg);
      } catch (e) {
        console.warn('Passage non ajouté', e);
        if (!t.dropped) t.markGap('others', seg);
      } finally {
        app.voicing = app.voicing.filter((j) => j !== job);
        pump();
      }
    });
  }

  /** Attend la fin des passages d'une réunion, puis retente une fois ceux en échec. */
  async function settle(t, { signal, onTick } = {}) {
    for (let last = false; ; last = true) {
      while (pendingFor(t)) {
        if (signal && signal.aborted) throw Object.assign(new Error(tr('import.aborted')), { code: 'ABORT' });
        if (app.hurry) for (const j of app.queue.splice(0)) t.markGap('others', j.seg);
        if (onTick) onTick();
        await sleep(150);
      }
      const again = app.failed.splice(0);
      if (app.hurry || last) again.forEach((j) => t.markGap('others', j.seg));
      if (app.hurry || last || !again.length) return;
      for (const j of again) app.queue.push({ ...j, tries: 0, last: true });
      pump();
    }
  }

  function createTranscript(title, more) {
    const t = new L.Transcript({
      title,
      language: [$('lang').value],
      glossary: $('glossary').value.trim(),
      vocab: pickedVocab(),
      model: entry.label,
      sources: ['others'],
      noteLang: L.i18n.lang(),
      room: true, // toutes les personnes passent par le même micro : pas de « Vous »
      ...more,
    });
    L.Transcript.current = t;
    t.onChange(watchStorage);
    if (app.voices) {
      t.tracker = new L.SpeakerTracker(app.voices);
      const people = parseInt($('people').value, 10);
      if (people >= 1) t.tracker.expected = t.meta.people = Math.min(30, people);
    }
    return t;
  }

  function finish(t) {
    try {
      if (t.tracker) t.applyVoiceMap(t.tracker.finalize());
    } catch (e) {
      console.warn('Regroupement final des voix impossible', e);
    }
    t.markUnsaved();
    showDone(t);
  }

  // ---------------------------------------------------------------------------
  // Écran allumé, et coupures (appel, écran verrouillé, autre application)
  // ---------------------------------------------------------------------------
  let wake = null;
  async function keepAwake() {
    if (!['recording', 'working'].includes(app.state) || document.hidden || (wake && !wake.released)) return;
    if (app.waking) return;
    app.waking = true;
    try {
      wake = await navigator.wakeLock.request('screen');
    } catch {
      // Dit une fois par réunion : le message ne doit pas cacher une coupure signalée ensuite
      if (app.state === 'recording' && !app.wakeTold) notice(tr('tel.noWake'));
      app.wakeTold = true;
    } finally {
      app.waking = false;
    }
  }
  function letSleep() {
    if (wake) wake.release().catch(() => {});
    wake = null;
  }

  /** Son perdu, à cet instant de la réunion : écrit dans la note, et dit à l'écran. */
  function addCut(seconds) {
    const now = app.capture.now();
    let cut = app.cut;
    if (!cut || now - app.cutEnd > 1) cut = app.cut = { at: now, seconds: 0 };
    const before = Math.floor(cut.seconds);
    cut.seconds += seconds;
    app.cutEnd = now;
    if (Math.floor(cut.seconds) === before) return; // moins d'une seconde de plus : rien à redire
    const cuts = (app.transcript.meta.cuts = app.transcript.meta.cuts || []);
    if (!cuts.includes(cut)) cuts.push(cut);
    app.transcript.emit();
    if (!app.micDown) notice(tr('tel.cut', { s: Math.round(cut.seconds) }));
  }

  const micOff = () => {
    const track = app.mic.getAudioTracks()[0];
    return !track || track.readyState === 'ended' || track.muted;
  };

  /**
   * Deux façons de perdre le son. Le téléphone suspend la page : l'horloge de la capture s'arrête,
   * pas celle du téléphone, et l'écart est le son perdu. Ou il coupe le micro seul (appel, autre
   * application) : l'horloge continue, sur du silence.
   */
  function watchCuts() {
    const c = app.capture;
    const now = c.now();
    const lost = (Date.now() - app.transcript.meta.startedAt) / 1000 - now - app.drift;
    const same = app.cut && now - app.cutEnd < 1; // la coupure signalée dure encore
    if (lost >= (same ? 0.2 : 2)) {
      app.drift += lost;
      if (!c.paused) addCut(lost);
    } else if (lost > 0) app.drift += Math.min(lost, 0.001); // léger retard de la carte son : absorbé
    const off = micOff();
    if (app.lostFrom == null && off) app.lostFrom = now;
    if (app.lostFrom == null) return;
    if (!c.paused && now > app.lostFrom) addCut(now - app.lostFrom);
    app.lostFrom = off ? now : null;
  }

  /** Le son reprend, avec un micro rouvert si le téléphone l'a fermé. Retenté tant qu'il le faut. */
  async function resume() {
    keepAwake();
    if (app.state !== 'recording' || document.hidden || app.resuming) return;
    const c = app.capture;
    const stopped = c.ctx.state !== 'running';
    if (!stopped && app.mic.getAudioTracks()[0].readyState !== 'ended') return;
    app.resuming = true;
    app.resumedAt = Date.now();
    let mic = null;
    try {
      // Peut ne jamais répondre tant que l'appel dure : sans limite, plus aucun essai ne suivrait
      if (stopped) await Promise.race([c.ctx.resume(), sleep(2000)]);
      if (app.mic.getAudioTracks()[0].readyState === 'ended') {
        mic = await openMic();
        if (app.capture !== c || app.state !== 'recording') throw new Error('réunion terminée');
        watchCuts();
        app.mic = mic;
        c.attach('others', mic);
      }
      app.micDown = false;
    } catch (e) {
      console.warn('Reprise du micro impossible', e);
      if (mic && app.mic !== mic) mic.getTracks().forEach((x) => x.stop());
      if (app.state === 'recording') {
        app.micDown = true;
        notice(tr('tel.micLost'));
      }
    } finally {
      app.resuming = false;
    }
  }

  async function openMic() {
    const mic = await L.getMicrophone(null, MIC);
    const track = mic.getAudioTracks()[0];
    const lost = () => {
      if (app.state === 'recording' && app.mic === mic && app.lostFrom == null) app.lostFrom = app.capture.now();
    };
    track.addEventListener('mute', lost);
    track.addEventListener('ended', () => {
      lost();
      resume();
    });
    return mic;
  }

  // ---------------------------------------------------------------------------
  // Réunion
  // ---------------------------------------------------------------------------
  async function start() {
    if (app.state !== 'idle' || $('start').disabled || !canForget()) return;
    $('start').disabled = true;
    notice('');
    try {
      app.mic = await openMic();
    } catch (e) {
      const denied = e && e.name === 'NotAllowedError';
      notice(denied ? tr('tel.micDenied') : tr('tel.micFailed', { error: e.message }));
      $('start').disabled = false;
      return;
    }
    try {
      app.capture = new L.Capture((source, seg) => enqueue(app.transcript, seg), {
        analyzer: app.analyzer,
        emitEarly: () => !app.busy && !app.queue.length,
        vadTimeout: null, // la détection de parole est attendue : aucun passage n'est jugé au volume
      });
      await app.capture.init();
      app.transcript = createTranscript($('title').value.trim() || tr('tel.untitled'));
      app.capture.attach('others', app.mic);
      // Même instant de départ pour les deux horloges (watchCuts)
      app.transcript.meta.startedAt = Date.now() - app.capture.now() * 1000;
    } catch (e) {
      app.mic.getTracks().forEach((x) => x.stop());
      notice(tr('tel.micFailed', { error: e.message }));
      $('start').disabled = false;
      return;
    }
    app.unfinished = null;
    app.hurry = false;
    app.failed = [];
    app.drift = 0;
    app.cut = app.lostFrom = null;
    app.micDown = app.wakeTold = false;
    app.pausedAt = null;
    app.transcript.onChange(renderLive);
    setState('recording');
    renderLive();
    renderRec();
    keepAwake();
    app.timer = setInterval(renderRec, 200);
  }

  function renderRec() {
    const c = app.capture;
    if (!c) return;
    watchCuts();
    // Son arrêté alors que la page est à l'écran : nouvel essai toutes les 3 secondes
    if (Date.now() - (app.resumedAt || 0) > 3000) resume();
    // Filet de sécurité de la capture du PC, inutile ici : le son déjà découpé est oublié
    const rec = c.recorders.others;
    if (rec) rec.trim(c.now() - 5);
    $('clock').textContent = L.formatTime(c.now());
    $('meter').style.transform = `scaleX(${c.level('others')})`;
    $('pause').textContent = tr(c.paused ? 'tel.resume' : 'tel.pause');
    const waiting = secondsOf(app.queue);
    $('rec-state').textContent = c.paused
      ? tr('tel.paused')
      : micOff() || (c.ctx && c.ctx.state !== 'running')
        ? tr('tel.micOff')
        : waiting > 45
          ? tr('tel.behind', { s: Math.round(waiting) })
          : tr('tel.recording');
  }

  function renderLive() {
    if (app.state !== 'recording') return;
    renderLines($('live'), app.transcript.paragraphs().slice(-6).reverse());
    if (!app.transcript.lines.length) el('p', tr('tel.liveEmpty'), $('live')).className = 'fine';
  }

  function togglePause() {
    const c = app.capture;
    c.setPaused(!c.paused);
    if (c.paused) app.pausedAt = c.now();
    else endPause();
    resume(); // un geste de l'utilisateur : certains téléphones ne rendent le son qu'à ce moment
    renderRec();
  }

  function endPause() {
    if (app.pausedAt != null) app.transcript.addPause(app.pausedAt, app.capture.now());
    app.pausedAt = null;
  }

  async function stop() {
    if (app.state !== 'recording') return;
    const t = app.transcript;
    clearInterval(app.timer);
    watchCuts();
    endPause();
    t.meta.endedAt = Date.now();
    t.markUnsaved();
    setState('working');
    $('work-title').textContent = tr('tel.finishing');
    $('work-bar').removeAttribute('value');
    $('work-text').textContent = tr('tel.finishingText');
    $('work-cancel').hidden = true;
    $('work-cancel').textContent = tr('tel.finishNow');
    notice('');
    await app.capture.stop().catch((e) => console.warn('Arrêt de la capture', e));
    app.capture = null;
    let most = 0;
    const onTick = () => {
      const left = secondsOf([...app.queue, ...app.voicing, ...(app.busy ? [app.busy] : [])]);
      most = Math.max(most, left);
      $('work-bar').value = 1 - left / most;
      $('work-text').textContent = tr('tel.finishingLeft', { t: L.formatTime(left) });
      $('work-cancel').hidden = app.hurry || !app.queue.length;
    };
    await settle(t, { onTick });
    letSleep();
    $('start').disabled = false;
    finish(t);
  }

  // ---------------------------------------------------------------------------
  // Enregistrement du dictaphone
  // ---------------------------------------------------------------------------
  async function importFile(file) {
    if (!file || app.state !== 'idle' || $('pick').disabled || !canForget()) return;
    notice('');
    app.unfinished = null;
    app.hurry = false;
    app.failed = [];
    const abort = (app.abort = new AbortController());
    const signal = abort.signal;
    const t = (app.transcript = createTranscript($('title').value.trim() || file.name.replace(/\.[^.]+$/, ''), {
      startedAt: Date.now(),
      file: { name: file.name, size: file.size, modifiedAt: file.lastModified || null, recordedAt: null, duration: 0 },
    }));
    setState('working');
    $('work-title').textContent = tr('tel.importing', { name: file.name });
    $('work-bar').value = 0;
    $('work-text').textContent = tr('tel.importingText');
    $('work-cancel').hidden = false;
    $('work-cancel').textContent = tr('tel.cancel');
    keepAwake();
    const ID = 'fichier';
    try {
      await app.analyzer.reset(ID);
      const segmenter = new L.Segmenter((seg) => enqueue(t, seg), {
        vad: { run: (samples) => app.analyzer.vad(ID, samples) },
        vadTimeout: null,
      });
      const opts = {
        signal,
        onInfo: (m) => m.recordedAt && (t.meta.file.recordedAt = m.recordedAt),
        onProgress: (r) => {
          $('work-bar').value = r;
          $('work-text').textContent = tr('tel.importingPct', { pct: Math.round(r * 100) });
        },
      };
      for await (const chunk of L.AudioFile.decode(file, opts)) {
        await segmenter.push(chunk, false);
        t.meta.file.duration += chunk.length / L.AUDIO_RATE;
        // Mémoire bornée : la lecture attend que la transcription rattrape son retard
        while (pendingFor(t) > FILE_AHEAD && !signal.aborted) await sleep(100);
      }
      await segmenter.flush();
      await settle(t, { signal });
      t.meta.endedAt = Date.now();
      finish(t);
    } catch (e) {
      // Le passage en cours finira son calcul : il ne doit plus rien écrire
      t.dropped = true;
      app.queue = app.queue.filter((j) => j.t !== t);
      app.failed = [];
      L.Transcript.clearSaved(t);
      setState('idle');
      if (e.code !== 'ABORT') notice(tr('tel.importFailed', { name: file.name, error: e.message }));
    } finally {
      app.abort = null;
      letSleep();
    }
  }

  // ---------------------------------------------------------------------------
  // Fin : voix, compte rendu, note
  // ---------------------------------------------------------------------------
  function showDone(t) {
    app.transcript = t;
    setState('done');
    $('done-title').value = t.meta.title;
    $('done-status').textContent = '';
    const cov = t.coverageSummary();
    const seconds = t.meta.file ? t.meta.file.duration : ((t.meta.endedAt || Date.now()) - t.meta.startedAt) / 1000;
    $('done-info').textContent =
      tr('tel.doneInfo', { dur: L.formatTime(seconds) }) +
      (cov.missing >= 1 ? ' ' + tr('tel.doneMissing', { s: Math.round(cov.missing) }) : '');
    renderVoices();
    renderNote();
    if (t.saveFailed) notice(tr('tel.storageFull'));
  }

  function renderVoices() {
    const t = app.transcript;
    const box = $('voices');
    box.replaceChildren();
    const voices = t.voiceSummary();
    $('voices-card').hidden = !voices.length;
    for (const v of voices) {
      const label = el('label', null, box);
      label.className = 'tel-field';
      el('span', `${v.label} : « ${v.sample.slice(0, 90)} »`, label);
      const input = el('input', null, label);
      input.type = 'text';
      input.autocomplete = 'off';
      input.enterKeyHint = 'done';
      input.placeholder = tr('tel.voiceName');
      input.value = (t.meta.names && t.meta.names[v.voice]) || '';
      input.addEventListener('change', () => {
        t.nameVoice(v.voice, input.value);
        t.markUnsaved();
        renderNote();
      });
    }
  }

  function renderNote() {
    const t = app.transcript;
    renderLines($('done-lines'), t.paragraphs());
    if (!t.lines.length) el('p', tr('tel.nothing'), $('done-lines')).className = 'fine';
    const box = $('summary');
    box.replaceChildren();
    const found = t.highlights();
    if (!found.length) el('p', tr('tel.summaryNone'), box).className = 'fine';
    for (const kind of L.Extract.KINDS) {
      const list = found.filter((f) => f.kind === kind);
      if (!list.length) continue;
      el('h3', tr('tel.kind.' + kind), box);
      for (const f of list) {
        const p = el('p', null, box);
        el('b', `${L.formatTime(f.start)} · ${f.speaker}`, p);
        el('span', f.text, p);
      }
    }
  }

  /** Copie de secours impossible (stockage plein) : dit une fois pendant la réunion, puis à la fin. */
  function watchStorage(t) {
    if (t.saveFailed && !t.saveTold) notice(tr('tel.storageFull'));
    if (t.saveFailed) t.saveTold = true;
  }

  function saved(key) {
    app.transcript.markSaved();
    $('done-status').textContent = tr(key);
  }

  async function share() {
    const t = app.transcript;
    const text = t.toMarkdown();
    // Les navigateurs ne partagent que certains types : .txt est accepté partout où .md ne l'est pas
    const files = [
      new File([text], t.fileName(), { type: 'text/markdown' }),
      new File([text], t.fileName().replace(/\.md$/, '.txt'), { type: 'text/plain' }),
    ];
    const can = (data) => !!navigator.canShare && navigator.canShare(data);
    const file = files.find((f) => can({ files: [f] }));
    const data = file ? { files: [file], title: t.meta.title } : { title: t.meta.title, text };
    if (!navigator.share) return download();
    try {
      await navigator.share(data);
      saved('tel.shared');
    } catch (e) {
      if (e.name !== 'AbortError') $('done-status').textContent = tr('tel.shareFailed');
    }
  }

  function download() {
    const t = app.transcript;
    const url = URL.createObjectURL(new Blob([t.toMarkdown()], { type: 'text/markdown' }));
    const a = el('a', null, document.body);
    a.href = url;
    a.download = t.fileName();
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    // Le navigateur ne dit pas si le fichier est arrivé : la réunion reste gardée jusqu'à confirmation
    if (t.meta.unsaved) {
      t.meta.downloaded = true;
      t.markUnsaved();
    }
    $('done-status').textContent = tr('tel.downloaded');
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(app.transcript.toMarkdown());
      saved('tel.copied');
    } catch {
      $('done-status').textContent = tr('tel.copyFailed');
    }
  }

  const forgetKey = (t) => (t.meta.downloaded ? 'tel.confirmDownloaded' : 'tel.confirmForget');

  /** Une note jamais sortie de Lowsper ne s'efface pas sans accord. */
  function canForget() {
    const t = app.state === 'done' ? app.transcript : app.unfinished;
    if (!t || !t.meta.unsaved) return true;
    return window.confirm(tr(forgetKey(t), { title: t.meta.title }));
  }

  function again() {
    if (!canForget()) return;
    L.Transcript.clearSaved();
    app.transcript = app.unfinished = null;
    $('title').value = '';
    notice('');
    setState('idle');
  }

  // ---------------------------------------------------------------------------
  // Réglages
  // ---------------------------------------------------------------------------
  const pickedVocab = () => [...document.querySelectorAll('#vocab input:checked')].map((i) => i.value);

  function renderOptions() {
    const lang = store.get('lowsper.tel.lang') || entry.languages[0];
    $('lang').replaceChildren();
    for (const code of entry.languages) {
      const o = el('option', tr('lang.' + code), $('lang'));
      o.value = code;
      o.selected = code === lang;
    }
    const picked = app.vocabReady ? pickedVocab() : (store.get('lowsper.tel.vocab') || '').split(',');
    app.vocabReady = true;
    $('vocab').replaceChildren();
    for (const id of Object.keys(L.Vocabulary.PRESETS)) {
      const label = el('label', null, $('vocab'));
      label.className = 'tel-check';
      const box = el('input', null, label);
      box.type = 'checkbox';
      box.value = id;
      box.checked = picked.includes(id);
      el('span', L.Vocabulary.label(id, L.i18n.lang()), label);
    }
    $('ui-lang').value = L.i18n.lang();
    // iPhone, page ouverte dans Safari : l'icône de l'écran d'accueil a son propre stockage
    $('ios-first').hidden = navigator.standalone !== false;
    $('setup').textContent = tr('tel.setup', {
      mb: Math.round(setupBytes() / 1e6),
    });
    showSpeed();
    if (app.engine) setEngine(...app.engine);
    renderRecover();
    if (app.state === 'done') {
      renderVoices();
      renderNote();
    }
  }

  function renderRecover() {
    const t = app.unfinished;
    if (t)
      $('recover-text').textContent = tr('tel.recoverText', {
        title: t.meta.title,
        date: new Date(t.meta.startedAt).toLocaleString(L.i18n.locale(), { dateStyle: 'long', timeStyle: 'short' }),
      });
  }

  $('setup').addEventListener('click', setup);
  $('setup-later').addEventListener('click', () => boot(app.older));
  $('start').addEventListener('click', start);
  $('pause').addEventListener('click', togglePause);
  $('stop').addEventListener('click', stop);
  $('pick').addEventListener('click', () => $('file').click());
  $('file').addEventListener('change', () => {
    const file = $('file').files[0];
    importFile(file);
    $('file').value = '';
  });
  $('work-cancel').addEventListener('click', () => {
    if (app.abort) return app.abort.abort();
    // Réunion au micro : le texte obtenu est gardé, le reste est signalé manquant dans la note
    if (window.confirm(tr('tel.finishNowConfirm'))) app.hurry = true;
  });
  $('share').addEventListener('click', share);
  $('download').addEventListener('click', download);
  $('copy').addEventListener('click', copy);
  $('again').addEventListener('click', again);
  $('done-title').addEventListener('change', () => {
    app.transcript.meta.title = $('done-title').value.trim() || tr('tel.untitled');
    app.transcript.markUnsaved();
  });
  $('recover-open').addEventListener('click', () => {
    const t = app.unfinished;
    if (!t.meta.endedAt) {
      t.meta.interrupted = true;
      const last = t.lines[t.lines.length - 1];
      t.meta.endedAt = t.meta.startedAt + last.end * 1000;
    }
    L.Transcript.current = t;
    app.unfinished = null;
    t.markUnsaved();
    showDone(t);
  });
  $('recover-drop').addEventListener('click', () => {
    if (!window.confirm(tr(forgetKey(app.unfinished), { title: app.unfinished.meta.title }))) return;
    L.Transcript.clearSaved(app.unfinished);
    app.unfinished = null;
    $('recover').hidden = true;
  });
  $('glossary').value = store.get('lowsper.tel.glossary') || '';
  $('glossary').addEventListener('change', () => store.set('lowsper.tel.glossary', $('glossary').value.trim()));
  $('lang').addEventListener('change', () => store.set('lowsper.tel.lang', $('lang').value));
  $('vocab').addEventListener('change', () => store.set('lowsper.tel.vocab', pickedVocab().join(',')));
  $('speed-test').addEventListener('click', measureSpeed);
  $('ui-lang').addEventListener('change', () => L.i18n.setLang($('ui-lang').value));
  L.i18n.onChange(renderOptions);
  document.addEventListener('visibilitychange', resume);
  window.addEventListener('beforeunload', (e) => {
    if (app.state === 'recording' || app.state === 'working') e.preventDefault();
  });

  app.unfinished = L.Transcript.loadUnfinished();
  renderOptions();
  boot().then(() => {
    // Page déjà installée : cherche une nouvelle version, qui servira au prochain démarrage
    if (app.worker) keepPage();
  });
})();
