import { existsSync, readFileSync } from 'node:fs';
import { dirname, relative, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import GithubSlugger from 'github-slugger';
import { unified } from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import { visit, SKIP } from 'unist-util-visit';
import sharp from 'sharp';

const parser = unified().use(remarkParse).use(remarkGfm);
const parse = (text) => parser.parse(text);
const textOf = (node) => node.value ?? node.children?.map(textOf).join('') ?? '';
const logo = 'docs/brand/dotfiles-logo.png';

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
  const full = resolve(root, path);
  const rel = relative(root, full);
  if (rel === '..' || rel.startsWith('../')) throw new Error(`Path escapes repository: ${path}`);
  return full;
}

function countWords(tree) {
  let count = 0;
  visit(tree, (node) => {
    if (!['text', 'code', 'inlineCode', 'html'].includes(node.type)) return;
    const value = node.type === 'html'
      ? node.value.replace(/<!--[\s\S]*?-->|<[^>]*>/g, ' ')
      : node.value;
    count += (value.match(/\S+/g) ?? []).filter((word) => /[\p{L}\p{N}]/u.test(word)).length;
  });
  return count;
}

// Count prose in reading order. Formatting and links do not interrupt a lead-in.
function scanErrors(tree, limits, definitions) {
  const errors = [];
  let beforeFirst = 0, gap = 0, previous = 0, install = null;
  let seenScreen = false, seenArtifact = false;
  function check(node, label, count, limit) {
    if (count > limit) errors.push(`README.md:${node.position.start.line} ${label}: ${count}/${limit} words`);
  }
  function artifact(node, screen = false) {
    if (screen) {
      if (!seenScreen) check(node, 'before first screenshot', beforeFirst, limits.beforeFirstScreenshot);
      check(node, 'screenshot introduction', previous, limits.screenshotIntro);
      seenScreen = true;
    }
    if (seenArtifact) check(node, 'between artifacts', gap, limits.betweenArtifacts);
    seenArtifact = true;
    gap = previous = 0;
  }
  function prose(node, words) {
    if (!words) return;
    check(node, 'paragraph', words, limits.paragraph);
    previous = words;
    gap += words;
    beforeFirst += words;
    if (install !== null) install += words;
  }
  visit(tree, (node) => {
    if (node.type === 'heading') {
      previous = 0;
      if (node.depth === 2) install = textOf(node).trim().toLowerCase() === 'installation' ? 0 : null;
    } else if (node.type === 'code' || node.type === 'table') {
      if (install !== null && node.type === 'code' && /^(sh|bash|shell|zsh)$/.test(node.lang)) {
        check(node, 'before first installation command', install, limits.beforeInstallCommand);
        install = null;
      }
      artifact(node);
      return SKIP;
    } else if (node.type === 'paragraph' || node.type === 'html') {
      let words = 0;
      visit(node, (part) => {
        if (part.type === 'image' || part.type === 'imageReference') {
          if ((part.url ?? definitions.get(part.identifier)) !== logo) {
            prose(node, words);
            words = 0;
            artifact(part, true);
          }
        } else if (part.type === 'html') {
          const html = part.value.replace(/<!--[\s\S]*?-->|<h[1-6]\b[^>]*>[\s\S]*?<\/h[1-6]>/gi, '');
          for (const chunk of html.split(/(<img\b[^>]*>)/gi)) {
            if (/^<img\b/i.test(chunk)) {
              if (chunk.match(/\bsrc=["']([^"']+)["']/i)?.[1] !== logo) {
                prose(node, words);
                words = 0;
                artifact(part, true);
              }
            } else if (chunk.replace(/<a\b[^>]*>[\s\S]*?<\/a>|<[^>]*>/gi, '').match(/[\p{L}\p{N}]/u)) {
              words += countWords({ type: 'html', value: chunk });
            }
          }
        } else if (part.type === 'text' || part.type === 'inlineCode') words += countWords(part);
      });
      prose(node, words);
      return SKIP;
    }
  });
  return errors;
}

export async function checkReadme(root, contract) {
  const errors = [];
  const tree = parse(readFileSync(resolve(root, 'README.md'), 'utf8'));
  const words = countWords(tree);
  const slugger = new GithubSlugger();
  const sections = [];
  const definitions = new Map();
  const links = [];
  const images = [];
  visit(tree, 'definition', (node) => definitions.set(node.identifier, node.url));
  errors.push(...scanErrors(tree, contract.prose, definitions));
  const urlOf = (node) => node.url ?? definitions.get(node.identifier);
  visit(tree, (node) => {
    if (node.type === 'heading' && node.depth === 2) sections.push(slugger.slug(textOf(node)));
    if (['link', 'linkReference'].includes(node.type)) links.push(urlOf(node));
    if (['image', 'imageReference'].includes(node.type)) images.push({ url: urlOf(node), alt: node.alt });
    if (node.type === 'html') {
      // GitHub's introductory header is raw HTML.
      for (const match of node.value.matchAll(/<a\b[^>]*\bhref=["']([^"']+)["']/gi)) links.push(match[1]);
      for (const match of node.value.matchAll(/<img\b[^>]*>/gi)) {
        const src = match[0].match(/\bsrc=["']([^"']+)["']/i);
        const alt = match[0].match(/\balt=["']([^"']*)["']/i);
        if (src) images.push({ url: src[1], alt: alt?.[1] });
        else errors.push('Image is missing a quoted src');
      }
    }
  });
  const screenshots = images.length - Number(images.some((image) => image.url === logo));
  if (JSON.stringify(sections) !== JSON.stringify(contract.sections)) {
    errors.push(`Preserve section order: ${contract.sections.join(' → ')}`);
  }
  if (words > contract.maxWords) errors.push(`README word budget exceeded: ${words}/${contract.maxWords}. Replace or move detail to a guide.`);
  if (screenshots > contract.maxScreenshots) errors.push(`README screenshot budget exceeded: ${screenshots}/${contract.maxScreenshots}. Replace a view or move it to a guide.`);

  const anchorCache = new Map([['README.md', anchors(tree)]]);
  for (const url of [...links, ...images.map((image) => image.url)]) {
    if (!url || /^[a-z][a-z0-9+.-]*:/i.test(url)) continue;
    try {
      if (url.startsWith('/') || url.includes('\\')) throw new Error(`Expected repository-relative link: ${url}`);
      const [rawPath, fragment] = url.split('#');
      const path = decodeURIComponent(rawPath || 'README.md');
      const full = localPath(root, path);
      if (!existsSync(full)) throw new Error(`Broken local link: ${url}`);
      if (fragment && /\.mdx?$/.test(path)) {
        if (!anchorCache.has(path)) anchorCache.set(path, anchors(parse(readFileSync(full, 'utf8'))));
        if (!anchorCache.get(path).has(decodeURIComponent(fragment))) throw new Error(`Broken local anchor: ${url}`);
      }
    } catch (error) { errors.push(error.message); }
  }
  for (const { url, alt } of images) {
    if (url !== logo && (!url?.startsWith('docs/images/') || !alt?.trim())) {
      errors.push(`Screenshot must be local under docs/images/ with descriptive alt text: ${url}`);
      continue;
    }
    try {
      await sharp(localPath(root, url), { failOn: 'warning' }).raw().toBuffer();
    } catch (error) { errors.push(`Unreadable image: ${url}: ${error.message}`); }
  }
  return { errors: [...new Set(errors)], words, screenshots };
}

async function main() {
  const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
  const contract = JSON.parse(readFileSync(resolve(root, 'docs/readme-contract.json'), 'utf8'));
  const { errors, words, screenshots } = await checkReadme(root, contract);
  if (errors.length) throw new Error(errors.join('\n'));
  console.log(`README contract passed: ${words}/${contract.maxWords} words, ${screenshots}/${contract.maxScreenshots} screenshots.`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch((error) => { console.error(error.message); process.exitCode = 1; });
}
