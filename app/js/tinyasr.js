/*
 * Lowsper : moteur de transcription tinyasr, plus léger et plus rapide que Whisper (decision.md §77).
 *
 * Même interface que Transcriber (engine.js) : ready, transcribe(audio, langue, contexte), bench(),
 * dispose(). Le reste de Lowsper (découpage, voix, glossaire, note) ne voit pas la différence.
 * Le calcul se fait dans un Worker, en WebAssembly, sans aucune requête réseau. Le même fichier sert
 * à la page du PC et à celle du téléphone (telephone/).
 */
(function () {
  'use strict';

  const Lowsper = (window.Lowsper = window.Lowsper || {});
  const tx = (key, vars) => (Lowsper.t ? Lowsper.t(key, vars) : key + (vars ? ' ' + JSON.stringify(vars) : ''));

  /**
   * Mots horodatés -> phrases horodatées. Une phrase finit sur un point, un point d'interrogation ou
   * d'exclamation, ou des points de suspension. join : le mot se colle au précédent.
   */
  function toSentences(words) {
    const out = [];
    let cur = null;
    for (const w of words) {
      const text = String(w.text || '').trim();
      if (!text) continue;
      if (!cur) cur = { from: w.start, to: w.end, text: '' };
      cur.text += (w.join || !cur.text ? '' : ' ') + text;
      cur.to = w.end;
      if (/[.?!…]$/.test(text)) {
        out.push(cur);
        cur = null;
      }
    }
    if (cur) out.push(cur);
    return out;
  }

  /**
   * Langue d'un passage : tinyasr ne la devine pas. Première langue cochée que le modèle connaît,
   * sinon la première du modèle.
   */
  function pickLanguage(wanted, known) {
    const list = Array.isArray(wanted) ? wanted : [wanted || 'fr'];
    return list.find((c) => known.includes(c)) || known[0];
  }

  /** Langues cochées que ce modèle ne transcrit pas (aucune pour Whisper, multilingue). */
  Lowsper.unsupportedLanguages = function (model, langs) {
    if (!model || !model.languages) return [];
    return (langs || []).filter((c) => !model.languages.includes(c));
  };

  function workerMain() {
    // Réglages mesurés (decision.md §77) : largeur de recherche, et poids donné aux termes du glossaire
    const BEAM = 4;
    const CONTEXT_SCORE = 2.5;
    const STEP = 160000; // son donné par morceaux de 10 s
    let x = null;
    let models = 0;
    let queue = Promise.resolve();

    // La mémoire WebAssembly peut grandir à chaque appel : sa vue est toujours relue
    const mem = () => new Uint8Array(x.memory.buffer);
    function str(p) {
      if (!p) return null;
      const m = mem();
      let end = p;
      while (m[end]) end++;
      return new TextDecoder().decode(m.slice(p, end));
    }
    function put(bytes) {
      const p = x.tinyasr_alloc(bytes.length);
      mem().set(bytes, p);
      return { p, n: bytes.length };
    }
    const putText = (s) => put(new TextEncoder().encode(s + '\0'));
    const release = (b) => x.tinyasr_dealloc(b.p, b.n);

    async function gunzip(buffer) {
      const stream = new Blob([buffer]).stream().pipeThrough(new DecompressionStream('gzip'));
      return new Uint8Array(await new Response(stream).arrayBuffer());
    }

    async function init(msg) {
      // Variante rapide (« relaxed SIMD ») si le navigateur la connaît, sinon la variante courante
      const code = WebAssembly.validate(msg.wasm) ? msg.wasm : msg.wasmPlain;
      const { instance } = await WebAssembly.instantiate(code, { env: { now: () => performance.now() / 1000 } });
      x = instance.exports;
      const asr = put(await gunzip(msg.model));
      const vad = put(await gunzip(msg.vad));
      const err = put(new Uint8Array(512));
      models = x.tinyasr_load(asr.p, asr.n, vad.p, vad.n, err.p, err.n);
      const reason = str(err.p);
      release(asr);
      release(vad);
      release(err);
      if (!models) throw new Error(reason || 'tinyasr_load');
    }

    function transcribe(msg) {
      const t0 = performance.now();
      const lang = putText(msg.language);
      const err = put(new Uint8Array(512));
      const file = x.tinyasr_file_new(models, lang.p, BEAM, err.p, err.n);
      const reason = file ? '' : str(err.p);
      release(lang);
      release(err);
      if (!file) throw new Error(reason || 'tinyasr_file_new');
      const words = [];
      try {
        if (msg.prompt) {
          // Trois textes, du plus important au moins important (Lowsper.promptBuilder)
          const texts = [0, 1, 2].map((i) => putText(msg.prompt[i] || ''));
          x.tinyasr_file_set_context(file, texts[0].p, texts[1].p, texts[2].p, CONTEXT_SCORE);
          texts.forEach(release);
        }
        const drain = () => {
          for (let r = x.tinyasr_file_next(file); r; r = x.tinyasr_file_next(file)) words.push(...JSON.parse(str(r)));
        };
        for (let i = 0; i < msg.audio.length; i += STEP) {
          const part = msg.audio.subarray(i, i + STEP);
          const p = x.tinyasr_alloc(part.length * 4);
          new Float32Array(x.memory.buffer, p, part.length).set(part);
          x.tinyasr_file_push(file, p, part.length);
          x.tinyasr_dealloc(p, part.length * 4);
          drain();
        }
        x.tinyasr_file_finish(file);
        drain();
      } finally {
        x.tinyasr_file_free(file);
      }
      return { words, ms: performance.now() - t0 };
    }

    self.onmessage = (e) => {
      const msg = e.data;
      queue = queue.then(async () => {
        try {
          const r = msg.type === 'init' ? await init(msg) : transcribe(msg);
          self.postMessage({ id: msg.id, ok: true, ...r });
        } catch (err) {
          self.postMessage({ id: msg.id, ok: false, error: String((err && err.stack) || err) });
        }
      });
    };
  }

  class TinyTranscriber {
    /** assets.tiny : { wasm, wasmPlain, vad, model (ces deux derniers compressés), languages, sample } */
    constructor(assets) {
      this.languages = assets.tiny.languages;
      this.sample = assets.tiny.sample;
      this.url = URL.createObjectURL(new Blob(['(' + workerMain.toString() + ')();'], { type: 'text/javascript' }));
      this.worker = new Worker(this.url);
      this.pending = new Map();
      this.nextId = 1;
      this.worker.onmessage = (e) => {
        const p = this.pending.get(e.data.id);
        if (!p) return;
        this.pending.delete(e.data.id);
        e.data.ok ? p.resolve(e.data) : p.reject(new Error(e.data.error));
      };
      this.worker.onerror = (e) => {
        const err = new Error(tx('err.engine', { error: e.message || tx('err.unknown') }));
        for (const p of this.pending.values()) p.reject(err);
        this.pending.clear();
      };
      const { wasm, wasmPlain, vad, model } = assets.tiny;
      this.ready = this.call({ type: 'init', wasm, wasmPlain, vad, model });
    }

    call(msg, transfer) {
      const id = this.nextId++;
      return new Promise((resolve, reject) => {
        this.pending.set(id, { resolve, reject });
        this.worker.postMessage({ ...msg, id }, transfer || []);
      });
    }

    async transcribe(audio, language, prompt) {
      await this.ready;
      const lang = pickLanguage(language, this.languages);
      const own = prompt && typeof prompt === 'object' && !Array.isArray(prompt) ? prompt[lang] : prompt;
      const text = own ? [].concat(own) : null;
      const r = await this.call({ type: 'transcribe', audio, language: lang, prompt: text }, [audio.buffer]);
      const chunks = toSentences(r.words);
      return {
        chunks,
        text: chunks.map((c) => c.text).join(' '),
        language: lang,
        ms: r.ms,
        capped: false,
        retried: false,
      };
    }

    /** Vitesse sur ce PC : part du temps réel prise par un extrait de parole fictive. */
    async bench() {
      const pcm = new Int16Array(this.sample.slice(0));
      const audio = Float32Array.from(pcm, (v) => v / 32768);
      const seconds = audio.length / 16000;
      const r = await this.transcribe(audio, this.languages[0], '');
      return { load: r.ms / 1000 / seconds };
    }

    dispose() {
      this.worker.terminate();
      URL.revokeObjectURL(this.url);
    }
  }

  Lowsper.Tinyasr = { toSentences, pickLanguage };
  Lowsper.TinyTranscriber = TinyTranscriber;

  /**
   * Contexte d'un passage, selon le moteur. Whisper lit un seul texte, le plus important à la fin
   * (vocabulary.js). tinyasr classe lui-même 32 expressions au plus : mêlés en un seul texte, les
   * vocabulaires chassent le glossaire de l'utilisateur et font perdre des mots (decision.md §77).
   */
  Lowsper.promptBuilder = (assets) =>
    assets && assets.tiny
      ? ({ glossary, title, vocab }) => [glossary || '', title || '', vocab || '']
      : Lowsper.Vocabulary.prompt;

  /** Moteur qui correspond au modèle chargé (loadAssets, engine.js). */
  Lowsper.createTranscriber = (assets) => (assets.tiny ? new TinyTranscriber(assets) : new Lowsper.Transcriber(assets));
})();
