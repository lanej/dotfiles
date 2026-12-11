import test from 'node:test';
import assert from 'node:assert/strict';
import { tmpdir } from 'node:os';
import { mkdtemp, readFile, rm, writeFile, mkdir, copyFile, cp } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { pngDimensions, prepareThemeGallery } from './prepare-theme-gallery.mjs';

const site = fileURLToPath(new URL('../', import.meta.url));

test('gallery includes native Sage captures for all review languages and links to their sources', async () => {
  const samples = await prepareThemeGallery();
  assert.deepEqual([...new Set(samples.map(sample => sample.language))].sort(),
    ['Bash', 'Go', 'JSON', 'Lua', 'Markdown', 'Python', 'Ruby', 'Rust', 'TOML', 'TypeScript', 'YAML', 'Zsh']);
  assert.equal(samples.length, 13);
  assert.deepEqual(new Set(samples.map(sample => sample.id)).size, 13);
  assert.deepEqual(new Set(samples.map(sample => sample.image)).size, 13);
  assert.equal(samples.filter(sample => sample.engine.includes('rust-analyzer')).length, 1);
  for (const sample of samples) {
    assert.match(sample.src, /^\/dotfiles\/theme-gallery\/.+\.png$/);
    assert.ok(sample.width >= 700 && sample.height >= 250);
    assert.ok(sample.code.lines.length >= 13);
    assert.match(sample.code.background, /^#[a-f0-9]{6}$/i);
    assert.match(sample.source_url, /^https:\/\/github\.com\/lanej\/dotfiles\/blob\/[a-f0-9]{40}\//);
  }
  const report = JSON.parse(await readFile(resolve(site, 'src/generated-theme-gallery/gallery.json'), 'utf8'));
  assert.equal(report.samples.length, 13);
  assert.equal(report.samples.find(sample => sample.id === 'rust-lsp').preset, 'sage');
});

test('reject malformed PNGs or implausibly tiny captures', () => {
  const valid = Buffer.alloc(80);
  Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]).copy(valid);
  valid.write('IHDR', 12, 'ascii');
  valid.writeUInt32BE(1024, 16);
  valid.writeUInt32BE(640, 20);
  assert.deepEqual(pngDimensions(valid, 'example.png'), { width: 1024, height: 640 });
  assert.throws(() => pngDimensions(Buffer.alloc(80), 'fake.png'), /not a PNG/);
  valid.writeUInt32BE(2, 16);
  assert.throws(() => pngDimensions(valid, 'tiny.png'), /unexpected dimensions/);
});

test('fail closed on a malformed capture record instead of emitting placeholder images', async () => {
  const root = await mkdtemp(resolve(tmpdir(), 'native-gallery-'));
  try {
    const fakeSite = resolve(root, 'website');
    await mkdir(fakeSite, { recursive: true });
    const existing = JSON.parse(await readFile(resolve(site, 'theme-gallery-source.json'), 'utf8'));
    existing.captures[0].image = '../../unrelated.png';
    await writeFile(resolve(fakeSite, 'theme-gallery-source.json'), JSON.stringify(existing));
    await assert.rejects(prepareThemeGallery({site: fakeSite, repo: root}), /Invalid gallery entry/);
  } finally {
    await rm(root, {recursive: true, force: true});
  }
});

test('reject a plain-text or screenshot change that no longer matches the observed code', async () => {
  const temp = await mkdtemp(resolve(tmpdir(), 'native-gallery-proof-'));
  try {
    const repo = resolve(site, '..');
    await mkdir(resolve(temp, 'public'), { recursive: true });
    await cp(resolve(site, 'public/theme-gallery'), resolve(temp, 'public/theme-gallery'), { recursive: true });
    await copyFile(resolve(site, 'theme-gallery-source.json'), resolve(temp, 'theme-gallery-source.json'));
    const sidecar = resolve(temp, 'theme-gallery-code.json');
    const original = await readFile(resolve(site, 'theme-gallery-code.json'), 'utf8');
    const edited = JSON.parse(original);
    edited.samples['rust-lsp'].lines[0][0].text += '!';
    await writeFile(sidecar, JSON.stringify(edited));
    await assert.rejects(prepareThemeGallery({ site: temp, repo }), /rust-lsp does not match/);
    await writeFile(sidecar, original);
    const capture = resolve(temp, 'public/theme-gallery/rust-lsp-native.png');
    await writeFile(capture, Buffer.concat([await readFile(capture), Buffer.from([0])]));
    await assert.rejects(prepareThemeGallery({ site: temp, repo }), /rust-lsp does not match/);
  } finally {
    await rm(temp, { recursive: true, force: true });
  }
});
