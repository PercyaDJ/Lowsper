// Liste des fichiers de la page téléphone à garder sur l'appareil (telephone/fichiers.js), avec leur
// empreinte et une version calculée sur leur contenu : sans elle, un téléphone garderait l'ancienne page.
// Lancé par npm run build ; à relancer seul après tout changement dans app/ ou telephone/.
// Usage : node telephone.mjs [--check]   (--check : échoue si la liste n'est pas à jour)
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const tel = join(root, 'telephone');

/** Contenu attendu de telephone/fichiers.js. */
export async function precache() {
  const html = await readFile(join(tel, 'index.html'), 'utf8');
  const manifest = JSON.parse(
    (await readFile(join(root, 'app', 'manifest.js'), 'utf8')).replace(/^[\s\S]*?=\s*/, '').replace(/;\s*$/, '')
  );
  const cpu = manifest.runtimes.cpu;
  const engine = [
    cpu.src,
    manifest.speaker.config,
    ...[cpu.wasm, manifest.vad, ...Object.values(manifest.speaker.files), ...Object.values(manifest.tinyasr)].flatMap(
      (parts) => parts.map((p) => p.src)
    ),
  ].map((src) => '../app/' + src);
  const page = [...html.matchAll(/(?:src|href)="([^"]+)"/g)].map((m) => m[1]);
  const files = [...new Set([...page, 'icone-512.png', ...engine])];
  // Fins de ligne du dépôt (LF) : ce que sert l'hébergeur, quel que soit le système qui lance ce script
  const sha256 = async (f) => {
    const data = await readFile(join(tel, f));
    const sent = /\.png$/.test(f) ? data : data.toString('utf8').replace(/\r\n/g, '\n');
    return createHash('sha256').update(sent).digest('hex');
  };
  const list = { './': await sha256('index.html') };
  for (const f of files) list[f] = await sha256(f);
  const version = createHash('sha256')
    .update(JSON.stringify(list) + (await sha256('sw.js')))
    .digest('hex');
  return `// Généré par tools/telephone.mjs : ne pas modifier à la main.\nself.LOWSPER_TELEPHONE = ${JSON.stringify({ version: version.slice(0, 16), files: list }, null, 2)};\n`;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const out = join(tel, 'fichiers.js');
  const wanted = await precache();
  const current = await readFile(out, 'utf8').catch(() => '');
  if (process.argv.includes('--check')) {
    if (current.replace(/\r\n/g, '\n') !== wanted) {
      console.error(`${relative(root, out)} n'est pas à jour : lancez « npm run telephone » dans tools/.`);
      process.exit(1);
    }
    console.log('Page téléphone : liste des fichiers à jour.');
  } else {
    await writeFile(out, wanted);
    console.log(`Page téléphone : ${relative(root, out)} écrit.`);
  }
}
