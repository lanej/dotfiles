import { createHash } from 'node:crypto';
import { existsSync, globSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { dirname, relative, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import GithubSlugger from 'github-slugger';
import { unified } from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import { visit } from 'unist-util-visit';
import sharp from 'sharp';
import { parse as parseYaml } from 'yaml';

const parser = unified().use(remarkParse).use(remarkGfm);
const parse = (text) => parser.parse(text);
const textOf = (node) => node.value ?? node.children?.map(textOf).join('') ?? '';
const contractPath = 'docs/readme-contract.json';
const workflowPath = '.github/workflows/readme-contract.yml';
const checkerPaths = [
  'README.md', contractPath, 'docs/readme-spec.md', workflowPath,
  'website/package.json', 'website/package-lock.json',
  'website/scripts/check-readme.mjs', 'website/scripts/check-readme.test.mjs',
];

function anchors(tree) {
  const slugger = new GithubSlugger();
  const ids = new Set();
  visit(tree, 'heading', (node) => ids.add(slugger.slug(textOf(node))));
  visit(tree, 'html', (node) => {
    for (const match of node.value.matchAll(/\b(?:id|name)=["']([^"']+)["']/g)) ids.add(match[1]);
  });
  return ids;
}

function localPath(root, path) {
  const fullPath = resolve(root, path);
  const rel = relative(root, fullPath);
  if (rel === '..' || rel.startsWith('../')) throw new Error(`Path escapes repository: ${path}`);
  return fullPath;
}

export function screenshotFingerprint(root, view) {
  const paths = new Set([view.image]);
  for (const pattern of view.inputs) {
    const matches = globSync(pattern, { cwd: root, exclude: ['**/*_test.go'] })
      .filter((path) => statSync(localPath(root, path)).isFile());
    if (!matches.length) throw new Error(`${view.id}: no inputs match ${pattern}`);
    for (const path of matches) paths.add(path);
  }
  const hash = createHash('sha256');
  for (const path of [...paths].sort()) {
    const bytes = readFileSync(localPath(root, path));
    hash.update(JSON.stringify([path, bytes.length])).update(bytes);
  }
  return hash.digest('hex');
}

export async function checkReadme(root, contract, { checkFreshness = true, triggerPaths } = {}) {
  const errors = [];
  const requiredTriggers = new Set([...checkerPaths, contract.logo, ...contract.views.flatMap((view) => [view.image, ...view.inputs])]);
  if (requiredTriggers.has('tools/directory-picker/*.go')) requiredTriggers.add('!tools/directory-picker/*_test.go');
  for (const [name, values] of [
    ['section IDs', contract.sections],
    ['view IDs', contract.views.map((view) => view.id)],
    ['view images', contract.views.map((view) => view.image)],
  ]) {
    if (new Set(values).size !== values.length) errors.push(`Duplicate ${name} in README contract`);
  }
  for (const view of contract.views) {
    if (!view.inputs.length || !['intro', ...contract.sections].includes(view.section)) errors.push(`${view.id}: invalid screenshot inputs or section`);
    if (!view.image.startsWith('docs/images/') || !view.image.endsWith('.png')) errors.push(`${view.id}: screenshot must be a local PNG under docs/images/`);
  }
  const tree = parse(readFileSync(resolve(root, 'README.md'), 'utf8'));
  const definitions = new Map();
  visit(tree, 'definition', (node) => definitions.set(node.identifier, node.url));
  const urlOf = (node) => node.url ?? definitions.get(node.identifier);
  const sections = [];
  const links = [];
  const images = [];
  const logos = [];
  const titles = [];
  const commands = [];
  const slugger = new GithubSlugger();
  let section = 'intro';
  for (const child of tree.children) {
    if (child.type === 'heading') {
      const id = slugger.slug(textOf(child));
      if (child.depth === 1) titles.push({ text: textOf(child), section });
      if (child.depth === 2) {
        section = id;
        sections.push(id);
      }
      if (child.depth === 3 && sections.length === 0) errors.push('Subheading before first section');
    }
    if (section === 'installation' && child.type === 'code' && ['sh', 'bash'].includes(child.lang)) {
      commands.push(...child.value.split('\n').map((line) => line.trim()).filter(Boolean));
    }
    visit(child, (node, _index, parent) => {
      if (['link', 'linkReference'].includes(node.type)) links.push({ url: urlOf(node), section });
      if (['image', 'imageReference'].includes(node.type)) {
        images.push({ url: urlOf(node), alt: node.alt, guide: urlOf(parent ?? {}), section });
      }
      if (node.type === 'html') {
        // GitHub's introductory centered header is raw HTML, not Markdown links.
        for (const match of node.value.matchAll(/<h1\b[^>]*>([^<]+)<\/h1>/gi)) titles.push({ text: match[1].trim(), section });
        for (const match of node.value.matchAll(/<a\b[^>]*\bhref=["']([^"']+)["']/gi)) links.push({ url: match[1], section });
        for (const match of node.value.matchAll(/<img\b[^>]*\bsrc=["']([^"']+)["']/gi)) logos.push({ url: match[1], section });
      }
    });
  }
  if (JSON.stringify(sections) !== JSON.stringify(contract.sections)) {
    errors.push(`Expected section order: ${contract.sections.join(' → ')}; got ${sections.join(' → ')}`);
  }
  if (titles.length !== 1 || titles[0].text !== contract.title || titles[0].section !== 'intro') errors.push('Expected one project title in the introduction');
  if (logos.length !== 1 || logos[0].url !== contract.logo || logos[0].section !== 'intro') errors.push('Expected the established logo in the introduction');
  for (const url of contract.navigation) if (!links.some((link) => link.section === 'intro' && link.url === url)) errors.push(`Missing introductory navigation: ${url}`);
  for (const [id, required] of Object.entries(contract.sectionLinks)) {
    for (const url of required) {
      if (!links.some((link) => link.section === id && link.url?.split('#')[0] === url.split('#')[0] && (!url.includes('#') || link.url === url))) {
        errors.push(`${id}: missing guide link ${url}`);
      }
    }
  }
  let cursor = 0;
  for (const command of contract.installationCommands) {
    const index = commands.indexOf(command, cursor);
    if (index < 0) errors.push(`Installation: missing or out-of-order command: ${command}`);
    else cursor = index + 1;
  }
  const expectedImages = contract.views.map((view) => view.image);
  if (JSON.stringify(images.map((image) => image.url)) !== JSON.stringify(expectedImages)) {
    errors.push(`Expected exactly these screenshot slots in order: ${expectedImages.join(', ')}`);
  }
  const anchorCache = new Map([['README.md', anchors(tree)]]);
  for (const { url } of [...links, ...images, ...logos]) {
    if (!url || /^[a-z][a-z0-9+.-]*:/i.test(url)) continue;
    try {
      if (url.startsWith('/') || url.includes('\\')) throw new Error(`Expected repository-relative link: ${url}`);
      const [rawPath, fragment] = url.split('#');
      const path = decodeURIComponent(rawPath || 'README.md');
      requiredTriggers.add(relative(root, localPath(root, path)));
      const full = localPath(root, path);
      if (!existsSync(full)) throw new Error(`Broken local link: ${url}`);
      if (fragment && /\.mdx?$/.test(path)) {
        if (!anchorCache.has(path)) anchorCache.set(path, anchors(parse(readFileSync(full, 'utf8'))));
        if (!anchorCache.get(path).has(decodeURIComponent(fragment))) throw new Error(`Broken local anchor: ${url}`);
      }
    } catch (error) { errors.push(error.message); }
  }
  try {
    const logo = sharp(localPath(root, contract.logo), { failOn: 'warning' });
    await logo.raw().toBuffer();
  } catch (error) { errors.push(`Logo: ${error.message}`); }
  for (const view of contract.views) {
    const image = images.find((item) => item.url === view.image);
    if (!image || image.section !== view.section || image.guide !== view.guide || !image.alt?.trim()) {
      errors.push(`${view.id}: screenshot must be in ${view.section}, have descriptive alt text and link to ${view.guide}`);
    }
    try {
      const asset = sharp(localPath(root, view.image), { failOn: 'warning' });
      const { format, width } = await asset.metadata();
      if (format !== 'png' || width < contract.minScreenshotWidth) {
        errors.push(`${view.id}: expected a native PNG at least ${contract.minScreenshotWidth}px wide; got ${format} ${width}px`);
      }
      await asset.raw().toBuffer(); // Decode the complete image rather than trusting its header.
      if (checkFreshness && screenshotFingerprint(root, view) !== view.reviewed) {
        errors.push(`${view.id}: capture or its inputs changed; review the rendered view, refresh if needed, then run bun run --cwd website readme:review -- ${view.id}`);
      }
    } catch (error) { errors.push(`${view.id}: ${error.message}`); }
  }
  if (triggerPaths) {
    for (const path of requiredTriggers) if (!triggerPaths.includes(path)) errors.push(`README workflow missing path filter: ${path}`);
    for (const path of triggerPaths) if (!requiredTriggers.has(path)) errors.push(`README workflow has unrelated path filter: ${path}`);
  }
  return [...new Set(errors)];
}

async function main() {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
  const path = resolve(root, contractPath);
  const contract = JSON.parse(readFileSync(path, 'utf8'));
  const workflow = parseYaml(readFileSync(resolve(root, workflowPath), 'utf8'));
  const triggerPaths = workflow.on.pull_request.paths;
  if (!Array.isArray(triggerPaths) || JSON.stringify(triggerPaths) !== JSON.stringify(workflow.on.push.paths)) {
    throw new Error('README workflow must use the same scoped path filters for pull requests and pushes');
  }
  const [mode, ...ids] = process.argv.slice(2);
  if (mode === '--review') {
    if (!ids.length || ids.some((id) => !contract.views.some((view) => view.id === id))) throw new Error('Name one or more reviewed view IDs');
    const errors = await checkReadme(root, contract, { checkFreshness: false, triggerPaths });
    if (errors.length) throw new Error(errors.join('\n'));
    for (const id of ids) {
      const view = contract.views.find((view) => view.id === id);
      view.reviewed = screenshotFingerprint(root, view);
    }
    writeFileSync(path, JSON.stringify(contract, null, 2) + '\n');
    console.log(`Recorded review of ${ids.join(', ')}; commit the manifest with the change.`);
    return;
  }
  if (mode) throw new Error(`Unknown argument: ${mode}`);
  const errors = await checkReadme(root, contract, { triggerPaths });
  if (errors.length) throw new Error(errors.join('\n'));
  console.log('README contract passed.');
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch((error) => { console.error(error.message); process.exitCode = 1; });
}
