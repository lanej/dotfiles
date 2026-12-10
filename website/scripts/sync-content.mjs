import { readFile, writeFile, mkdir, cp, rm } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import { dirname, resolve, relative } from 'node:path';
import { fileURLToPath } from 'node:url';
import { unified } from 'unified';
import remarkParse from 'remark-parse';
import remarkGfm from 'remark-gfm';
import remarkMdx from 'remark-mdx';
import remarkStringify from 'remark-stringify';
import { parse, stringify } from 'yaml';
import { visit } from 'unist-util-visit';
import { generateRadar } from './generate-radar.mjs';
import { prepareThemeGallery } from './prepare-theme-gallery.mjs';
import { base } from '../site.config.mjs';
import { zellijPages } from '../zellij.config.mjs';

const site = fileURLToPath(new URL('../', import.meta.url));
const repo = resolve(site, '..');
// Project authored TOML to machine-readable website inputs using the standard library.
const themeInputs = resolve(site, 'src/generated-theme-inputs');
await rm(themeInputs, { recursive: true, force: true });
await mkdir(resolve(themeInputs, 'themes'), { recursive: true });
execFileSync('python3', ['-c', `import json, pathlib, sys
source, target = map(pathlib.Path, sys.argv[1:])
sys.path.insert(0, str(source.parent / "scripts"))
from theme import read, compile_theme
for p in source.glob("themes/*.toml"):
    data = read(p)
    compiled = compile_theme(source, p.stem)
    colors = json.loads(compiled["colors.json"])
    data["resolved_palette"] = colors["palette"]
    data["resolved_roles"] = colors["roles"]
    data["resolved_ansi"] = colors["ansi"]
    data["resolved_tokens"] = json.loads(compiled["tokens.json"])
    (target / p.relative_to(source).with_suffix(".json")).write_text(json.dumps(data, ensure_ascii=False))
selection = read(source / "config.toml")
(target / "selection.json").write_text(json.dumps(selection))
for name in ("catalog", "integrations", "semantic-states", "semantic-matrix"):
    (target / (name + ".json")).write_text(json.dumps(read(source / (name + ".toml")), ensure_ascii=False))
`, resolve(repo, 'design-system'), themeInputs]);
const github = 'https://github.com/lanej/dotfiles';
// All authored content lives in README.md and docs/. This is a route map, not a second manual.
const pages = [
  { file: 'docs/index.mdx', slug: '' },
  { file: 'docs/studio-toolchain.mdx', slug: 'studio' },
  { file: 'docs/architecture.mdx', slug: 'architecture' },
  { file: 'docs/components.mdx', slug: 'components' },
  { file: 'docs/design-system.mdx', slug: 'design-system' },
  { file: 'docs/design-system/tokens.mdx', slug: 'design-system/tokens' },
  { file: 'docs/design-system/coding.mdx', slug: 'design-system/coding' },
  { file: 'docs/design-system/gallery.mdx', slug: 'design-system/gallery' },
  { file: 'docs/design-system/nord.mdx', slug: 'design-system/nord' },
  { file: 'docs/design-system/sage.mdx', slug: 'design-system/sage' },
  { file: 'docs/terminal-workflows.mdx', slug: 'terminal' },
  { file: 'docs/intent-ssh.md', slug: 'reference/intent-ssh', title: 'Mac approval over SSH' },
  { file: 'docs/keylease-ssh.md', slug: 'reference/keylease-ssh', title: 'Keylease and SSH approval' },
  { file: 'docs/directory-picker.md', slug: 'reference/directory-picker', title: 'Directory and worktree jumps' },
  { file: 'docs/radar.md', slug: 'reference/radar', title: 'Tech Radar', radar: true },
  { file: 'docs/builder.mdx', slug: 'reference/builder' },
  { file: 'docs/documentation-site.mdx', slug: 'maintaining' },
  { file: 'docs/conventional-code-comments.md', slug: 'contributing/code-comments', title: 'Conventional code comments' },
  { file: 'docs/conventional-pull-requests.md', slug: 'contributing/pull-requests', title: 'Conventional pull requests' },
  { file: 'docs/install.md', slug: 'reference/install', title: 'Install & set up' },
  { file: 'docs/configuration.md', slug: 'reference/configuration', title: 'Configuration composition' },
  { file: 'docs/zellij.md', slug: 'reference/zellij', title: 'Zellij' },
  { file: 'docs/zellij-keybinds.mdx', slug: 'reference/zellij-keybinds' },
  ...zellijPages,
  { file: 'docs/tmux.md', slug: 'reference/tmux', title: 'tmux sessions' },
  { file: 'docs/treehouse-launchers.md', slug: 'reference/treehouse', title: 'Treehouse agent worktrees' },
  { file: 'docs/git-worktree-policy.md', slug: 'reference/worktree-policy', title: 'Worktree tracking and budgets' },
  { file: 'docs/git-worktree-hooks.md', slug: 'reference/worktree-hooks', title: 'Patched Git installation' },
  { file: 'docs/stack-darwin.md', slug: 'reference/macos', title: 'macOS stack' },
  { file: 'docs/stack-linux.md', slug: 'reference/linux', title: 'Linux stack' },
  { file: 'docs/rust.md', slug: 'reference/rust', title: 'Rust' },
  { file: 'docs/go-style.md', slug: 'reference/go-style', title: 'Go style guide' },
  { file: 'docs/typescript-style.md', slug: 'reference/typescript-style', title: 'TypeScript style guide' },
  { file: 'docs/repository-bootstrap.md', slug: 'reference/repository-bootstrap', title: 'Repository bootstrap' },
  { file: 'docs/source-code-skills.md', slug: 'reference/source-code-skills', title: 'Project skill rendering' },
];
const headingId = (text) => text.toLowerCase().replaceAll(' ', '-');
const radar = await generateRadar();
const output = resolve(site, 'src/content/docs');
const imageOutput = resolve(site, 'public/source');
await rm(output, { recursive: true, force: true });
await rm(imageOutput, { recursive: true, force: true });
await mkdir(output, { recursive: true });
// Starlight's favicon uses the existing repository logo as a public asset.
await mkdir(resolve(imageOutput, 'docs/brand'), { recursive: true });
await cp(resolve(repo, 'docs/brand/dotfiles-logo.png'), resolve(imageOutput, 'docs/brand/dotfiles-logo.png'));
for (const page of pages) {
  const mdx = page.file.endsWith('.mdx');
  const destination = resolve(output, `${page.slug || 'index'}.${mdx || page.radar ? 'mdx' : 'md'}`);
  const processor = unified().use(remarkParse).use(remarkGfm).use(remarkStringify);
  if (mdx) processor.use(remarkMdx);
  let source = await readFile(resolve(repo, page.file), 'utf8');
  let metadata = { title: page.title };
  if (mdx) {
    const frontmatter = source.match(/^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/);
    if (!frontmatter) throw new Error(`Missing MDX frontmatter: ${page.file}`);
    metadata = parse(frontmatter[1]);
    source = source.slice(frontmatter[0].length);
  } else if (page.section) {
    const heading = `## ${page.section}\n`;
    const start = source.indexOf(heading);
    if (start === -1) throw new Error(`Missing source section: ${page.section}`);
    source = source.slice(start + heading.length).split('\n## ')[0];
  } else {
    source = source.replace(/^# .*\n/, '');
  }
  const images = new Set();
  function link(url, image = false) {
    if (/^(?:[a-z]+:|\/)/i.test(url)) return url;
    const [path, fragment] = url.split('#');
    const target = path ? relative(repo, resolve(repo, dirname(page.file), path)) : page.file;
    if (image) {
      images.add(target);
      return `${base}/source/${target}`;
    }
    const mapped = pages.find((entry) => entry.file === target && (!entry.section || headingId(entry.section) === fragment));
    if (mapped) return `${base}${mapped.slug ? `/${mapped.slug}/` : '/'}${fragment && !mapped.section ? `#${fragment}` : ''}`;
    if (!path && !page.section) return `#${fragment}`;
    return `${github}/blob/master/${target}${fragment ? `#${fragment}` : ''}`;
  }
  for (const action of metadata.hero?.actions ?? []) action.link = link(action.link);
  for (const key of ['file', 'dark', 'light']) {
    const image = metadata.hero?.image?.[key];
    if (image) metadata.hero.image[key] = relative(dirname(destination), resolve(repo, dirname(page.file), image));
  }
  const tree = processor.parse(source);
  visit(tree, (node) => {
    // Extracted README sections become pages, so their subsections start at h2.
    if (page.section && node.type === 'heading') node.depth -= 1;
    if (['link', 'image', 'definition'].includes(node.type) && node.url) node.url = link(node.url, node.type === 'image');
    // Keep repository-relative links usable inside MDX components as well as prose.
    for (const attribute of node.attributes ?? []) {
      if (attribute.type === 'mdxJsxAttribute' && attribute.name === 'href' && typeof attribute.value === 'string') attribute.value = link(attribute.value);
    }
  });
  for (const image of images) {
    const dest = resolve(imageOutput, image);
    await mkdir(dirname(dest), { recursive: true });
    await cp(resolve(repo, image), dest);
  }
  let presentation = '';
  if (page.radar) {
    tree.children = tree.children.filter((node) => node.type !== 'html' || !node.value.startsWith('<!--'));
    const decisions = radar.rings.flatMap((ring) => ring.entries);
    let decisionIndex = 0;
    visit(tree, 'heading', (node) => {
      if (node.depth !== 3) return;
      const entry = decisions[decisionIndex++];
      // rationale: Separator text before the title would change its generated anchor.
      node.children.unshift({ type: 'image', url: `${base}/radar/${entry.icon}`, alt: '' });
    });
    presentation = `import TechRadar from '../../../components/TechRadar.astro';\n\n<TechRadar rings={${JSON.stringify(radar.rings)}} />\n\n`;
  }
  const content = page.radar ? processor().use(remarkMdx).stringify(tree) : processor.stringify(tree);
  metadata.editUrl = `${github}/edit/master/${page.radar ? 'docs/radar.yaml' : page.file}`;
  await mkdir(dirname(destination), { recursive: true });
  await writeFile(destination, `---\n${stringify(metadata)}---\n\n${presentation}${content}`);
}
await prepareThemeGallery({ site, repo });
console.log(`Prepared ${pages.length} pages from shared repository Markdown and MDX, plus verified native gallery captures.`);
