import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import test from 'node:test';
import sharp from 'sharp';
import { checkReadme } from './check-readme.mjs';

const { prose } = JSON.parse(readFileSync(new URL('../../docs/readme-contract.json', import.meta.url)));
const readme = `<img src="docs/brand/dotfiles-logo.png" alt="">
<h1>Fixture</h1>

[![Actual view](docs/images/view.png)](docs/guide.md#usage)

## Installation

[Guide](docs/guide.md)

\`\`\`sh
make plan
make
\`\`\`

## Everyday use

| Command | Purpose |
| --- | --- |
| make | Update |
`;

async function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'readme-contract-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const write = (path, data) => {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), data);
  };
  const png = await sharp({ create: { width: 800, height: 240, channels: 3, background: '#0d1513' } }).png().toBuffer();
  write('README.md', readme);
  write('docs/guide.md', '# Guide\n\n## Usage\n');
  write('docs/brand/dotfiles-logo.png', png);
  write('docs/images/view.png', png);
  const contract = { prose, sections: ['installation', 'everyday-use'], maxWords: 30, maxScreenshots: 1 };
  return { root, write, png, contract, check: () => checkReadme(root, contract) };
}

test('a valid README and equivalent screenshot replacement pass without a review receipt', async (t) => {
  const f = await fixture(t);
  const result = await f.check();
  assert.deepEqual(result.errors, []);
  assert.equal(result.screenshots, 1);
  f.write('docs/images/replacement.png', f.png);
  f.write('README.md', readme.replace('docs/images/view.png', 'docs/images/replacement.png'));
  assert.deepEqual((await f.check()).errors, []);
  f.write('ui/render.lua', 'unrelated UI source change');
  assert.deepEqual((await f.check()).errors, []);
});

test('appended content exceeds the budget; replacement stays within it', async (t) => {
  const f = await fixture(t);
  f.contract.maxWords = (await f.check()).words;
  f.write('README.md', readme + '\nA newly implemented feature with an extensive explanation.\n');
  assert.match((await f.check()).errors.join('\n'), /word budget exceeded/);
  f.write('README.md', readme.replace('make | Update', 'make | Refresh'));
  assert.deepEqual((await f.check()).errors, []);
});

test('new or reordered sections fail', async (t) => {
  const f = await fixture(t);
  f.write('README.md', readme + '\n## Feature changelog\nNew feature.\n');
  assert.match((await f.check()).errors.join('\n'), /Preserve section order/);
  f.write('README.md', readme.replace('## Installation', '## Everyday use').replace(/## Everyday use\n\n\| Command/, '## Installation\n\n| Command'));
  assert.match((await f.check()).errors.join('\n'), /Preserve section order/);
});

test('additional Markdown or HTML screenshots exceed the budget; missing alt fails', async (t) => {
  const f = await fixture(t);
  for (const markup of ['![Extra](docs/images/view.png)', '<img src="docs/images/view.png" alt="Extra">']) {
    f.write('README.md', readme + '\n' + markup + '\n');
    assert.match((await f.check()).errors.join('\n'), /screenshot budget exceeded/);
  }
  f.write('README.md', readme.replace('![Actual view]', '![]'));
  assert.match((await f.check()).errors.join('\n'), /descriptive alt text/);
});

test('broken local links and anchors fail', async (t) => {
  const f = await fixture(t);
  f.write('docs/guide.md', '# Guide\n');
  assert.match((await f.check()).errors.join('\n'), /Broken local anchor/);
  rmSync(join(f.root, 'docs/guide.md'));
  assert.match((await f.check()).errors.join('\n'), /Broken local link/);
});

test('corrupt screenshots fail', async (t) => {
  const f = await fixture(t);
  f.write('docs/images/view.png', f.png.subarray(0, 40));
  assert.match((await f.check()).errors.join('\n'), /Unreadable image/);
});

test('prose limits accept the boundary and reject one more word', async (t) => {
  const f = await fixture(t);
  f.contract.maxWords = 800;
  const words = (n) => 'word '.repeat(n).trim();
  const image = '![Preview](docs/images/view.png)';
  const command = '\n\n```sh\nmake plan\n```';
  const cases = [
    ['before first screenshot', 50, (n) => words(25) + '\n\n' + words(n - 25) + '\n\n' + image],
    ['screenshot introduction', 35, (n) => '**Find** ' + words(n - 1) + '\n\n' + image],
    ['paragraph', 60, words],
    ['between artifacts', 150, (n) => [image, words(50), words(50), words(n - 100), command].join('\n\n')],
    ['before first installation command', 40, (n) => '## Installation\n\n' + words(20) + '\n\n### Setup\n\n' + words(n - 20) + command],
  ];
  for (const [label, limit, render] of cases) {
    for (const n of [limit, limit + 1]) {
      f.write('README.md', render(n) + (label.startsWith('before first installation') ? '' : '\n\n## Installation') + '\n\n## Everyday use');
      const { errors } = await f.check();
      assert.equal(errors.length, Number(n > limit), label + ': ' + errors);
      if (n > limit) assert.ok(errors[0].includes(label + ': ' + n + '/' + limit), errors[0]);
    }
  }
});

test('tables and code count globally but do not inflate prose limits', async (t) => {
  const f = await fixture(t);
  f.contract.maxWords = 800;
  const long = 'word '.repeat(160);
  f.write('README.md', '| A |\n|---|\n| ' + long + ' |\n\n```text\n' + long + '\n```\n\n' + readme);
  const result = await f.check();
  assert.deepEqual(result.errors, []);
  assert.ok(result.words >= 320);
});
