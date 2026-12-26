import { readFile } from 'node:fs/promises';
import { test, expect } from '@playwright/test';

test('look up generated theme tokens and inspect Sage tokens on a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('./design-system/');
  await page.getByRole('link', { name: 'token reference', exact: true }).last().click();
  await expect(page.getByRole('heading', { name: 'Theme token reference' })).toBeVisible();
  await expect(page.locator('[aria-labelledby="palette-sage"]')).toContainText('Default preset');

  const search = page.getByRole('searchbox', { name: 'Find a token or color' });
  await search.fill('syntax.string');
  const role = page.locator('[id="color-roles-syntax.string"]');
  await expect(role.getByRole('cell').locator('code')).toHaveText('#B7CB91');
  await expect(page.locator('[aria-labelledby="palettes"]')).toBeHidden();

  await search.fill('access.approved');
  const state = page.locator('[id="semantic-states-access.approved"]');
  await expect(state).toContainText('ASCII');
  await expect(state.getByLabel('Octicon ').first()).toBeVisible();
  await state.getByRole('link', { name: '@accent', exact: true }).click();
  await expect(search).toHaveValue('');
  await expect(page.locator('[id="color-roles-accent"]')).toBeInViewport();
  await search.fill('access.approved');
  await state.getByRole('link', { name: '@accent', exact: true }).click();
  await expect(search).toHaveValue('');
  await expect(page.locator('[id="color-roles-accent"]')).toBeInViewport();

  await search.fill('symbol.git.summary.branch');
  await expect(page.locator('[id="presentation-tokens-symbol.git.summary.branch"]')).toContainText('');
  await search.fill('statusline.mode.fill');
  const mode = page.locator('[id="presentation-tokens-statusline.mode.fill"]');
  const sage = mode.getByRole('cell');
  await expect(mode.getByRole('rowheader')).toContainText('statusline.mode.fill');
  await expect(sage).toContainText('Sage');
  await expect(sage.getByText('NORMAL')).toHaveCSS('background-color', 'rgb(23, 35, 30)');
  await expect(sage.locator('.literal')).toContainText('false');
  await expect(sage.locator('.literal')).toHaveCSS('color', 'rgb(196, 178, 217)');
  await expect(sage.locator('.setting-mark')).toHaveText('○');
  await search.fill('U+F467');
  const diagnostic = page.locator('[id="presentation-tokens-symbol.diagnostic.error"]');
  const error = diagnostic.getByRole('cell').first();
  await expect(error.getByText('Error', { exact: true })).toHaveCSS('color', 'rgb(241, 140, 150)');
  await expect(error.locator('.glyph')).toHaveCSS('font-family', /Dotfiles Symbols/);
  await expect(error).toContainText('U+F467');
  await search.fill('no-such-token');
  await expect(page.getByText('No matching tokens or colors.')).toBeVisible();
  await page.getByRole('button', { name: 'Clear' }).click();
  await expect(search).toBeFocused();
  await expect(page.locator('[aria-labelledby="palettes"]')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test('follow a color group to its swatches and roles', async ({ page }) => {
  await page.goto('./design-system/sage/');
  await page.getByRole('link', { name: 'Pacific Dusk', exact: true }).click();
  const search = page.getByRole('searchbox', { name: 'Find a token or color' });
  await expect(search).toHaveValue('Pacific Dusk');
  const palette = page.locator('[aria-labelledby="palette-sage"]');
  await expect(palette.getByRole('heading', { level: 4 })).toHaveText(['Pacific Dusk']);
  await expect(palette.locator('dt:visible')).toHaveCount(8);
  await expect(page.locator('[id="color-roles-syntax.function.imported"]')).toBeVisible();
  const number = page.locator('[id="color-roles-syntax.number"]');
  await expect(number).toBeHidden();
  await search.fill('understory');
  await expect(number).toBeVisible();
  await expect(palette.getByRole('heading', { level: 4 })).toHaveText(['Understory']);
});

test('find a named shade and follow it to its current roles', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('./design-system/sage/');
  const swatch = page.locator('[data-palette-slot="periwinkle.variant"]');
  await expect(swatch).toContainText('Deep Periwinkle');
  await expect(swatch).toContainText('syntax.variant');
  await expect(swatch.locator('.swatch')).toHaveCSS('background-color', 'rgb(164, 165, 235)');
  await expect(page.locator('[data-palette-slot]')).toHaveCount(32);
  await expect(page.locator('[data-palette-slot="slate"]')).toContainText('syntax.module');
  await expect(page.locator('[data-palette-slot="cyan.variant"]')).toContainText('syntax.function.imported');
  await expect(page.locator('section[aria-labelledby="preset-palette"]')).not.toContainText('Unassigned');
  await swatch.click();
  const search = page.getByRole('searchbox', { name: 'Find a token or color' });
  await expect(search).toHaveValue('#A4A5EB');
  await expect(page.locator('[id="color-roles-syntax.variant"]')).toContainText('Deep Periwinkle');
  await expect(page.locator('[id="color-roles-syntax.type"]')).toBeHidden();
  await search.fill('deep teal');
  await expect(page.locator('[id="color-roles-syntax.number"]')).toBeVisible();
  await expect(page.locator('[id="color-roles-syntax.member"]')).toBeHidden();
  await expect(page.locator('[aria-labelledby="palette-sage"]')).toContainText('teal.variant');
  await search.fill('Fern');
  await expect(page.locator('[id="color-roles-status.success"]')).toBeVisible();
  await expect(page.locator('[id="color-roles-status.success"]')).toContainText('Fern');
});

test('inspect native theme examples and follow atomic composition', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('./design-system/');
  await expect(page.getByRole('heading', { name: 'Terminal design system', exact: true })).toBeVisible();
  await expect(page.locator('#theme-roles')).toContainText('Resolved theme roles');
  await expect(page.locator('section[aria-labelledby="theme-roles"] strong')).toHaveText('sage');
  const visibleGitStyle = page.locator('#git-style-git-file-modified');
  await expect(visibleGitStyle).toBeVisible();
  const dimPreview = page.locator('#git-style-git-file-stashed .token-value');
  await expect(dimPreview).toHaveCSS('color', 'rgb(154, 162, 158)');
  await expect(dimPreview).toHaveCSS('opacity', '1');
  const headingToken = page.locator('#token-emphasis-heading');
  await page.locator('details').filter({ has: headingToken }).locator('summary').click();
  await headingToken.getByRole('link', { name: 'components', exact: true }).click();
  await expect(page.locator('#component-heading')).toBeVisible();
  const gitToken = page.locator('#token-symbol-git-file-modified');
  await page.locator('details').filter({ has: gitToken }).locator('summary').click();
  await expect(gitToken).toContainText('components');
  await expect(gitToken).toContainText('string');
  await expect(gitToken).toContainText('symbol.diff.change');
  await expect(gitToken).toContainText('U+F459');
  await expect(gitToken).toContainText('ASCII');
  const peerTokens = page.locator('details').filter({ has: gitToken }).locator('.token');
  expect((await peerTokens.nth(0).boundingBox())?.y).toBe((await peerTokens.nth(1).boundingBox())?.y);
  expect(await page.evaluate(async () => (await document.fonts.load('16px "Dotfiles Symbols"', '')).length)).toBeGreaterThan(0);
  await gitToken.getByRole('link', { name: 'components', exact: true }).click();
  const gitStyle = page.locator('#git-style-git-file-modified');
  await expect(gitStyle).toBeVisible();
  await expect(gitStyle).toContainText('@git.file.modified');
  await gitStyle.getByRole('link', { name: 'eza', exact: true }).click();
  await expect(page.locator('#integration-eza')).toBeVisible();
  await expect(page.locator('#component-status')).toContainText('Diagnostic*');
  await page.locator('details').filter({ has: page.locator('#component-tab-label') }).locator('summary').click();
  await page.locator('#component-tab-label').getByRole('link', { name: 'status', exact: true }).click();
  await expect(page).toHaveURL(/#component-status$/);
  await expect(page.locator('#component-status').getByRole('link', { name: 'metadata-row', exact: true })).toBeVisible();
  await expect(page.locator('#integration-external-color-owners')).toContainText('interactive audits');
  await page.setViewportSize({ width: 390, height: 844 });
  await gitToken.scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.locator('#component-status').scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const source = page.locator('#component-status .sources a');
  await source.focus();
  await expect(source).toBeFocused();
});

test('Sage shows the workspace preview', async ({ page }) => {
  await page.goto('./design-system/');
  await page.getByRole('link', { name: 'Headland preset', exact: true }).first().click();
  await expect(page).toHaveURL(/\/design-system\/sage\/$/);
  await expect(page.getByRole('heading', { name: 'Headland preset', exact: true })).toBeVisible();
  await expect(page.locator('section[aria-labelledby="preset-palette"]')).toContainText('#ACC8B7');
  const sage = page.locator('[data-preset-preview="sage"]');
  await expect(sage).toHaveCSS('background-color', 'rgb(13, 21, 19)');
  await expect(sage.locator('.tabs')).toHaveCSS('background-color', 'rgb(23, 35, 30)');
  await expect(sage.locator('.selected')).toHaveCSS('background-color', 'rgb(38, 53, 45)');
  await expect(sage.getByText('Failed', { exact: true })).toHaveCSS('color', 'rgb(241, 140, 150)');
  await expect(sage.locator('.tab-error')).toHaveCSS('color', 'rgb(241, 140, 150)');
  await expect(sage.locator('.tab-error')).toHaveCSS('background-color', 'rgb(13, 21, 19)');
  await expect(sage.locator('.selected')).toHaveCSS('box-shadow', 'rgb(172, 200, 183) 3px 0px 0px 0px inset');
  await page.setViewportSize({ width: 390, height: 844 });
  await sage.scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('Sage exposes all semantic token families with distinct meanings', async ({ page }) => {
  await page.goto('./design-system/sage/');
  const catalog = page.locator('[data-semantic-catalog="sage"]');
  await expect(catalog.locator('[data-semantic-family]')).toHaveCount(8);
  await expect(catalog.locator('[data-semantic-state]')).toHaveCount(39);
  for (const [id, color] of [
    ['configuration.on', 'rgb(172, 200, 183)'],
    ['configuration.off', 'rgb(144, 159, 149)'],
    ['severity.trace', 'rgb(144, 159, 149)'],
    ['severity.debug', 'rgb(163, 177, 167)'],
    ['severity.info', 'rgb(140, 197, 204)'],
    ['severity.warning', 'rgb(232, 200, 139)'],
    ['severity.error', 'rgb(241, 140, 150)'],
    ['execution.input', 'rgb(221, 167, 131)'],
    ['execution.succeeded', 'rgb(166, 205, 130)'],
    ['health.unknown', 'rgb(163, 177, 167)'],
    ['execution.paused', 'rgb(163, 177, 167)'],
    ['execution.retrying', 'rgb(232, 200, 139)'],
    ['execution.skipped', 'rgb(144, 159, 149)'],
    ['interaction.focused', 'rgb(196, 178, 217)'],
    ['interaction.selected', 'rgb(172, 200, 183)'],
    ['interaction.disabled', 'rgb(144, 159, 149)'],
    ['connectivity.connecting', 'rgb(140, 197, 204)'],
    ['connectivity.connected', 'rgb(143, 185, 168)'],
    ['connectivity.disconnected', 'rgb(144, 159, 149)'],
    ['connectivity.reconnecting', 'rgb(232, 200, 139)'],
    ['connectivity.lost', 'rgb(241, 140, 150)'],
    ['data.fresh', 'rgb(143, 185, 168)'],
    ['data.stale', 'rgb(232, 200, 139)'],
    ['data.missing', 'rgb(163, 177, 167)'],
    ['data.invalid', 'rgb(241, 140, 150)'],
    ['access.readwrite', 'rgb(172, 200, 183)'],
    ['access.readonly', 'rgb(163, 177, 167)'],
    ['access.approval', 'rgb(221, 167, 131)'],
    ['access.approved', 'rgb(172, 200, 183)'],
    ['access.denied', 'rgb(241, 140, 150)'],
  ]) {
    await expect(catalog.locator(`[data-semantic-state="${id}"] .state-label`)).toHaveCSS('color', color);
  }
  await expect(catalog.locator('[data-semantic-state="severity.fatal"] .state-label')).toHaveCSS('font-weight', '700');
  await expect(catalog.locator('[data-semantic-state="access.approval"] .state-label')).toHaveCSS('font-weight', '700');
  await expect(catalog.locator('[data-semantic-state="access.approved"] .glyph')).toHaveText('✓');
  await expect(catalog.getByText('connectivity.connected', { exact: true })).toBeVisible();
  await expect(catalog.locator('[data-semantic-state="connectivity.connecting"] .glyph')).toHaveText('◐');
  await expect(catalog.locator('[data-semantic-state="configuration.off"]')).toHaveCSS('box-shadow', 'rgb(172, 200, 183) 3px 0px 0px 0px inset');
  await page.setViewportSize({ width: 390, height: 844 });
  await catalog.scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});


test('Go members and shell references keep their native colors in the gallery', async ({ page }) => {
  await page.goto('./design-system/gallery/');
  const gallery = page.locator('[data-native-theme-gallery]');
  const teal = 'rgb(143, 185, 168)';
  const method = 'rgb(140, 197, 204)';
  const keyword = 'rgb(172, 200, 183)';

  for (const language of ['Go', 'Bash', 'Zsh']) {
    await gallery.getByRole('tab', { name: language, exact: true }).click();
    const panel = gallery.getByRole('tabpanel', { name: language, exact: true });
    await expect(panel).toContainText('Neovim + Tree-sitter');
    const code = panel.locator('.capture-code code');
    const colors = (word: string) => code.getByText(word, { exact: true })
      .evaluateAll(spans => spans.map(span => getComputedStyle(span).color));

    if (language === 'Go') {
      // Declaration, keyed literals and field reads must all survive rendering.
      expect(await colors('DelayMS'), 'DelayMS declaration, literal and field read').toEqual([teal, teal, teal]);
      expect(await colors('Retry'), 'Retry declaration, literals and field read').toEqual([teal, teal, teal, teal]);
      expect(await colors('Delay'), 'Delay interface method and call').toEqual([method, method]);
    } else {
      expect(await colors('local'), `${language} local declarations`).toEqual([keyword, keyword, keyword, keyword]);
      // The binding and both arithmetic operands precede the array subscript.
      expect((await colors('attempt')).slice(0, 3), `${language} attempt binding and arithmetic`).toEqual([teal, teal, teal]);
    }
  }
});

test('Sage gallery switches languages in one panel and keeps the original code lines', async ({ page }) => {
  await page.goto('./design-system/gallery/');
  await expect(page.getByRole('heading', { name: 'Native theme gallery', exact: true })).toBeVisible();
  const gallery = page.locator('[data-native-theme-gallery]');
  await expect(gallery).toHaveAttribute('data-source-commit', /^[a-f0-9]{40}$/);
  const tabs = gallery.getByRole('tab');
  const languages = ['Rust', 'Go', 'TypeScript', 'Python', 'Ruby', 'Lua', 'Bash', 'Zsh', 'JSON', 'TOML', 'YAML', 'Markdown'];
  await expect(tabs).toHaveText(languages);
  await expect(gallery.getByRole('tablist')).toHaveCount(1);
  await expect(gallery.getByRole('tab', { name: 'Rust', selected: true })).toBeVisible();

  const semantic = gallery.locator('[data-gallery-sample="rust-lsp"]');
  const rust = semantic.locator('.capture-code code');
  await expect(semantic).toContainText('rust-analyzer');
  await expect(semantic).toContainText('Tree-sitter');
  await expect(rust.getByText('PackError', { exact: true }).first()).toHaveCSS('color', 'rgb(183, 189, 227)');
  await expect(rust.getByText('NoSolution', { exact: true }).first()).toHaveCSS('color', 'rgb(164, 165, 235)');
  await expect(rust.getByText('panic!', { exact: true })).toHaveCSS('color', 'rgb(241, 140, 150)');
  await expect(rust.getByText('1000', { exact: true })).toHaveCSS('color', 'rgb(82, 176, 150)');
  const { captures, source_commit } = JSON.parse(await readFile(new URL('../theme-gallery-source.json', import.meta.url), 'utf8'));
  const sources = new Map<string, { text: string; url: string }>();
  for (const { id, language, fixture } of captures) {
    if (id === 'rust-sage') continue; // The Rust tab shows the semantic capture.
    sources.set(language, {
      text: await readFile(new URL('../../' + fixture, import.meta.url), 'utf8'),
      url: `https://github.com/lanej/dotfiles/blob/${source_commit}/${fixture}`,
    });
  }

  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    for (const language of languages) {
      const tab = gallery.getByRole('tab', { name: language, exact: true });
      await tab.click();
      await expect(tab).toHaveAttribute('aria-selected', 'true');
      await expect(gallery.getByRole('tabpanel')).toHaveCount(1);
      const panel = gallery.getByRole('tabpanel', { name: language, exact: true });
      const code = panel.locator('.capture-code code');
      await expect(code).toBeVisible();
      const source = sources.get(language)!;
      expect(await code.textContent(), `${language} source at ${width}px`).toBe(source.text);
      const { height, sourceHeight, fontSize } = await code.evaluate(element => {
        const style = getComputedStyle(element);
        return {
          height: element.getBoundingClientRect().height,
          sourceHeight: (element.textContent!.split('\n').length - 1) * parseFloat(style.lineHeight),
          fontSize: style.fontSize,
        };
      });
      expect(Math.abs(height - sourceHeight), `${language} wraps source lines at ${width}px`).toBeLessThanOrEqual(1);
      expect(fontSize).toBe('14px');
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
        `document overflow in ${language} at ${width}px`).toBeLessThanOrEqual(1);
      await expect(panel.getByRole('link', { name: 'Full-resolution capture' })).toHaveAttribute('href', /\/theme-gallery\/[^/]+\.png$/);
      await expect(panel.getByRole('link', { name: 'Source fixture' })).toHaveAttribute('href', source.url);
    }
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await gallery.getByRole('tab', { name: 'Markdown', exact: true }).focus();
  await page.keyboard.press('ArrowLeft');
  await expect(gallery.getByRole('tab', { name: 'YAML', selected: true })).toBeFocused();
  await expect(gallery.getByRole('tabpanel', { name: 'YAML' }).locator('pre')).toContainText('service: &defaults');
  await page.keyboard.press('Home');
  await expect(gallery.getByRole('tab', { name: 'Rust', selected: true })).toBeFocused();
  const scroller = semantic.locator('pre.capture-code');
  await expect(scroller).toHaveAttribute('tabindex', '0');
  await scroller.focus();
  await expect(scroller).toBeFocused();
  await page.keyboard.press('ArrowRight');
  await expect.poll(() => scroller.evaluate(element => element.scrollLeft)).toBeGreaterThan(0);
  expect(await page.evaluate(() => window.scrollX)).toBe(0);

  const original = semantic.getByRole('link', { name: 'Full-resolution capture' });
  await expect(original).toHaveAttribute('target', '_blank');
  const [fullResolution] = await Promise.all([page.waitForEvent('popup'), original.click()]);
  await expect(fullResolution).toHaveURL(/\/theme-gallery\/rust-lsp-native\.png$/);
  await expect.poll(() => fullResolution.locator('img').evaluate((image: HTMLImageElement) => image.naturalWidth))
    .toBeGreaterThan(1800);
});
