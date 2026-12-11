import { createHash } from 'node:crypto';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { base } from '../site.config.mjs';

const localSite = fileURLToPath(new URL('../', import.meta.url));
const PNG_SIGNATURE = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
const commitPattern = /^[a-f0-9]{40}$/;
const imagePattern = /^[a-z0-9][a-z0-9-]*\.png$/;
const archivedRustCapture = '5dae908003e51b870bc55c96c30174c0eeff3dca';
const languages = ['rust', 'go', 'typescript', 'python', 'ruby', 'lua', 'bash', 'zsh', 'json', 'toml', 'yaml', 'markdown'];

export function pngDimensions(bytes, name) {
  if (bytes.length < 64 || !bytes.subarray(0, 8).equals(PNG_SIGNATURE)
      || bytes.toString('ascii', 12, 16) !== 'IHDR') {
    throw new Error(`Gallery capture ${name} is not a PNG`);
  }
  const width = bytes.readUInt32BE(16);
  const height = bytes.readUInt32BE(20);
  if (width < 700 || height < 250 || width > 8192 || height > 8192) {
    throw new Error(`Gallery capture ${name} has unexpected dimensions ${width}x${height}`);
  }
  return { width, height };
}

export async function prepareThemeGallery({ site = localSite, repo = resolve(site, '..') } = {}) {
  const definition = JSON.parse(await readFile(resolve(site, 'theme-gallery-source.json'), 'utf8'));
  if (definition.schema_version !== 1 || !commitPattern.test(definition.source_commit)
      || !/^https:\/\/github\.com\/lanej\/dotfiles\/actions\/runs\/[0-9]+$/.test(definition.ci_run)) {
    throw new Error('Gallery evidence must identify a verified Git commit and CI run');
  }
  if (!Array.isArray(definition.captures) || definition.captures.length !== languages.length + 1) {
    throw new Error('Gallery requires Sage captures for the current review languages and Rust semantic tokens');
  }
  const ids = new Set();
  const images = new Set();
  const samples = [];
  const fixtureById = new Map();
  for (const item of definition.captures) {
    if (!/^[a-z0-9-]+$/.test(item.id) || ids.has(item.id)
        || !imagePattern.test(item.image) || images.has(item.image)
        || item.preset !== 'sage'
        || typeof item.language !== 'string' || !languages.includes(item.language.toLowerCase())
        || (item.id === 'rust-lsp' ? item.language !== 'Rust' :
          item.id !== `${item.language.toLowerCase()}-sage` || item.image !== `neovim-code-${item.id}.png`)
        || typeof item.title !== 'string' || !item.title
        || typeof item.description !== 'string' || !item.description
        || typeof item.engine !== 'string' || !item.engine.startsWith('Neovim')
        || !/^design-system\/fixtures\/[a-zA-Z0-9/_.-]+$/.test(item.fixture)
        || !Array.isArray(item.roles)) {
      throw new Error(`Invalid gallery entry ${item.id ?? '(missing id)'}`);
    }
    ids.add(item.id);
    images.add(item.image);
    const bytes = await readFile(resolve(site, 'public/theme-gallery', item.image));
    const dimensions = pngDimensions(bytes, item.image);
    // The semantic capture predates the live Rust preview fixture.
    const fixturePath = item.id === 'rust-lsp' && definition.source_commit === archivedRustCapture
      ? 'website/theme-gallery-fixtures/rust-lsp.rs' : item.fixture;
    const fixture = await readFile(resolve(repo, fixturePath), 'utf8');
    fixtureById.set(item.id, { fixture, pngDigest: createHash('sha256').update(bytes).digest('hex') });
    samples.push({
      ...item,
      ...dimensions,
      src: `${base}/theme-gallery/${item.image}`,
      source_url: `https://github.com/lanej/dotfiles/blob/${definition.source_commit}/${item.fixture}`,
    });
  }
  const expectedImages = ['rust-lsp-native.png', ...languages.map(lang => `neovim-code-${lang}-sage.png`)];
  if (expectedImages.some(name => !images.has(name)) || images.size !== expectedImages.length) {
    throw new Error('Gallery image set must match the verified native source captures exactly');
  }
  if (samples.find(item => item.id === 'rust-lsp')?.engine !== 'Neovim + rust-analyzer + Tree-sitter') {
    throw new Error('Semantic token capture cannot be represented as syntax-only rendering');
  }
  const observed = JSON.parse(await readFile(resolve(site, 'theme-gallery-code.json'), 'utf8'));
  if (observed.source_commit !== definition.source_commit || observed.ci_run !== definition.ci_run
      || !observed.samples || Object.keys(observed.samples).length !== samples.length) {
    throw new Error('Gallery code and captures must identify the same verified source');
  }
  const hex = value => typeof value === 'string' && /^#[a-f0-9]{6}$/i.test(value);
  for (const sample of samples) {
    const code = observed.samples[sample.id];
    const { fixture, pngDigest } = fixtureById.get(sample.id);
    if (!code || code.png_sha256 !== pngDigest || !hex(code.background) || !Array.isArray(code.lines)
        || !code.lines.every(line => Array.isArray(line) && line.every(segment =>
          segment && typeof segment.text === 'string' && segment.text !== '' && !/[\r\n]/.test(segment.text)
          && hex(segment.color) && (segment.background === undefined || hex(segment.background))
          && ['bold', 'italic', 'underline'].every(flag => segment[flag] === undefined || segment[flag] === true)))
        || code.lines.map(line => line.map(segment => segment.text).join('')).join('\n') + '\n' !== fixture) {
      throw new Error(`Gallery code for ${sample.id} does not match its captured image or source fixture`);
    }
    sample.code = { background: code.background, lines: code.lines };
  }
  const output = resolve(site, 'src/generated-theme-gallery/gallery.json');
  await mkdir(dirname(output), { recursive: true });
  await writeFile(output, JSON.stringify({
    source_commit: definition.source_commit,
    ci_run: definition.ci_run,
    samples,
  }, null, 2) + '\n');
  return samples;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const samples = await prepareThemeGallery();
  console.log(`Verified ${samples.length} native theme gallery screenshots.`);
}
