import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import sharp from 'sharp';
import { checkReadme, screenshotFingerprint } from './check-readme.mjs';

const readme = `<img src="docs/logo.png" alt="">
<h1>Fixture</h1>

<a href="#installation">Install</a>

[![Actual view](docs/images/view.png)](docs/guide.md#usage)

## Installation

[Guide](docs/guide.md)

\`\`\`sh
make plan
make
\`\`\`

## Everyday use

[Guide](docs/guide.md)
`;

async function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'readme-contract-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const write = (path, data) => {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), data);
  };
  const image = (width) => sharp({ create: { width, height: 240, channels: 3, background: '#0d1513' } }).png().toBuffer();
  write('README.md', readme);
  write('docs/guide.md', '# Guide\n\n## Usage\n');
  write('docs/logo.png', await image(64));
  write('docs/images/view.png', await image(800));
  write('ui/view.lua', 'render()');
  const view = { id: 'view', image: 'docs/images/view.png', section: 'intro', guide: 'docs/guide.md#usage', inputs: ['ui/*.lua'] };
  view.reviewed = screenshotFingerprint(root, view);
  const contract = {
    title: 'Fixture', logo: 'docs/logo.png', sections: ['installation', 'everyday-use'], navigation: ['#installation'],
    sectionLinks: { installation: ['docs/guide.md'] }, installationCommands: ['make plan', 'make'], minScreenshotWidth: 780, views: [view],
  };
  return { root, write, image, contract, view, check: () => checkReadme(root, contract) };
}

test('current contract passes and unrelated edits do not invalidate capture', async (t) => {
  const f = await fixture(t);
  assert.deepEqual(await f.check(), []);
  f.write('unrelated.txt', 'new content');
  assert.deepEqual(await f.check(), []);
});

test('section order, navigation and install command order are enforced', async (t) => {
  const f = await fixture(t);
  f.write('README.md', readme.replace('## Installation', '## Everyday use').replace(/## Everyday use\n\n\[Guide\]\(docs\/guide.md\)\n$/, '## Installation\n'));
  assert.match((await f.check()).join('\n'), /Expected section order/);
  f.write('README.md', readme.replace('<a href="#installation">Install</a>', '').replace('make plan\nmake', 'make\nmake plan'));
  const errors = (await f.check()).join('\n');
  assert.match(errors, /Missing introductory navigation/);
  assert.match(errors, /out-of-order command/);
});

test('undeclared, missing or misplaced views and empty alt text fail', async (t) => {
  const f = await fixture(t);
  for (const changed of [
    readme.replace('[![Actual view](docs/images/view.png)](docs/guide.md#usage)', ''),
    readme + '\n![Duplicate](docs/images/view.png)\n',
    readme.replace('![Actual view]', '![]'),
    readme.replace('docs/guide.md#usage', 'docs/guide.md'),
    readme.replace('[![Actual view](docs/images/view.png)](docs/guide.md#usage)', '') + '\n[![Actual view](docs/images/view.png)](docs/guide.md#usage)\n',
  ]) {
    f.write('README.md', changed);
    assert.notEqual((await f.check()).length, 0);
  }
});

test('broken links and anchors fail', async (t) => {
  const f = await fixture(t);
  f.write('docs/guide.md', '# Guide\n');
  assert.match((await f.check()).join('\n'), /Broken local anchor/);
  rmSync(join(f.root, 'docs/guide.md'));
  assert.match((await f.check()).join('\n'), /Broken local link/);
});

test('unreadable and undersized images fail even after recording review', async (t) => {
  const f = await fixture(t);
  f.write('docs/images/view.png', await f.image(300));
  f.view.reviewed = screenshotFingerprint(f.root, f.view);
  assert.match((await f.check()).join('\n'), /at least 780px/);
  f.write('docs/images/view.png', readFileSync(join(f.root, 'docs/images/view.png')).subarray(0, 40));
  f.view.reviewed = screenshotFingerprint(f.root, f.view);
  assert.notEqual((await f.check()).length, 0);
});

test('changed, added or removed UI inputs invalidate the capture until reviewed', async (t) => {
  const f = await fixture(t);
  f.write('ui/view.lua', 'renderUpdated()');
  assert.match((await f.check()).join('\n'), /capture or its inputs changed/);
  f.view.reviewed = screenshotFingerprint(f.root, f.view);
  assert.deepEqual(await f.check(), []);
  f.write('docs/images/view.png', await f.image(900));
  assert.match((await f.check()).join('\n'), /capture or its inputs changed/);
  f.view.reviewed = screenshotFingerprint(f.root, f.view);
  f.write('ui/new.lua', 'newComponent()');
  assert.match((await f.check()).join('\n'), /capture or its inputs changed/);
  f.view.reviewed = screenshotFingerprint(f.root, f.view);
  rmSync(join(f.root, 'ui/new.lua'));
  assert.match((await f.check()).join('\n'), /capture or its inputs changed/);
});

test('path filters cover README links and screenshot inputs without unrelated paths', async (t) => {
  const f = await fixture(t);
  const triggerPaths = [
    'README.md', 'docs/readme-contract.json', 'docs/readme-spec.md', '.github/workflows/readme-contract.yml',
    'website/package.json', 'website/package-lock.json', 'website/scripts/check-readme.mjs',
    'website/scripts/check-readme.test.mjs', 'docs/logo.png', 'docs/images/view.png', 'docs/guide.md', 'ui/*.lua',
  ];
  assert.deepEqual(await checkReadme(f.root, f.contract, { triggerPaths }), []);
  const errors = await checkReadme(f.root, f.contract, {
    triggerPaths: triggerPaths.filter((path) => path !== 'ui/*.lua').concat('docs/**'),
  });
  assert.match(errors.join('\n'), /missing path filter: ui\/\*\.lua/);
  assert.match(errors.join('\n'), /unrelated path filter: docs\/\*\*/);
});
