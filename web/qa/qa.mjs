// Browser checks and screenshots. Usage: node qa/qa.mjs [baseUrl]
// Uses the installed Microsoft Edge; downloads nothing.
import { chromium } from 'playwright-core';
import AxeBuilder from '@axe-core/playwright';

const base = process.argv[2] ?? 'http://localhost:4321';
const shots = new URL('../../docs/screenshots/', import.meta.url).pathname.replace(/^\/([A-Z]:)/i, '$1');
const pages = {
  landing: '/',
  overview: '/donor-trust-graph/',
  'evidence-index': '/donor-trust-graph/evidence/',
  journey: '/donor-trust-graph/evidence/one-study/',
  experiments: '/donor-trust-graph/experiments/',
  findings: '/donor-trust-graph/findings/',
  method: '/donor-trust-graph/method/',
};
// The Experiment Lab is built only when an assessment is released (or in the private preview).
const hasLab = (await fetch(base + pages.experiments)).status === 200;
if (!hasLab) delete pages.experiments;
// Screenshots of a private preview contain unapproved material: keep them under an ignored name.
const isPreview = hasLab && (await (await fetch(base + pages.experiments)).text()).includes('PRIVATE PREVIEW');
const prefix = isPreview ? 'private-preview-' : '';
const failures = [];
const check = (ok, message) => { console.log(`${ok ? 'PASS' : 'FAIL'}  ${message}`); if (!ok) failures.push(message); };

const browser = await chromium.launch({ channel: 'msedge' });

async function open(width, height, path, options = {}) {
  const context = await browser.newContext({ viewport: { width, height }, ...options });
  const page = await context.newPage();
  const errors = [];
  const external = [];
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  page.on('pageerror', (e) => errors.push(e.message));
  // Antivirus software on a test machine can inject its own script; that is not the app.
  page.on('request', (r) => !r.url().startsWith(base) && !r.url().startsWith('data:')
    && !r.url().includes('kaspersky-labs.com') && external.push(r.url()));
  const response = await page.goto(base + path, { waitUntil: 'networkidle' });
  return { context, page, errors, external, status: response.status() };
}

// Every page, three widths: loads, no errors, no sideways scroll, no third-party requests, axe.
for (const [name, path] of Object.entries(pages)) {
  for (const width of [360, 768, 1440]) {
    const { context, page, errors, external, status } = await open(width, 900, path);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
    const axe = violations.map((v) => `${v.id}(${v.nodes.length}: ${v.nodes[0].target})`).join(', ');
    check(status === 200 && !errors.length && overflow <= 0 && !external.length && !violations.length,
      `${name} @${width}: status ${status}, errors ${errors.length} ${errors.join(' | ')}, overflow ${overflow}px, external ${external.length}, axe ${axe || 'clean'}`);
    await context.close();
  }
}

// Internal links resolve.
{
  const links = new Set();
  for (const path of Object.values(pages)) {
    const { context, page } = await open(1440, 900, path);
    for (const href of await page.$$eval('a[href^="/"]', (a) => a.map((x) => x.getAttribute('href')))) links.add(href);
    await context.close();
  }
  const broken = [];
  for (const href of links) if ((await fetch(base + href)).status !== 200) broken.push(href);
  check(!broken.length, `${links.size} internal links resolve ${broken.join(' ')}`);
}

// Layout measurements shared by the map checks.
const mapProblems = (page) => page.evaluate(() => {
  const canvas = document.querySelector('.graph-canvas').getBoundingClientRect();
  const boxes = [...document.querySelectorAll('.graph-node, .graph-link')].map((el) => [el.textContent, el.getBoundingClientRect()]);
  const clipped = boxes.filter(([, r]) => r.left < canvas.left - 1 || r.right > canvas.right + 1 || r.top < canvas.top - 1 || r.bottom > canvas.bottom + 1).map(([t]) => t);
  const overlaps = [];
  boxes.forEach(([a, r], i) => boxes.slice(i + 1).forEach(([b, s]) => {
    if (r.left < s.right - 1 && s.left < r.right - 1 && r.top < s.bottom - 1 && s.top < r.bottom - 1) overlaps.push(`${a} / ${b}`);
  }));
  const zoom = new DOMMatrix(getComputedStyle(document.querySelector('.react-flow__viewport')).transform).a;
  const gap = Math.round(Math.min(...boxes.flatMap(([, r]) => [r.left - canvas.left, canvas.right - r.right, r.top - canvas.top, canvas.bottom - r.bottom])));
  return { clipped, overlaps, zoom, gap };
});
const axeNow = async (page) => (await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze())
  .violations.map((v) => `${v.id}: ${v.nodes[0].target}`).join(', ');

// Desktop explorer: guided tour, then free exploration, at two common laptop sizes.
for (const [width, height] of [[1440, 900], [1280, 720]]) {
  const { context, page, errors } = await open(width, height, pages.journey);
  const nodes = page.locator('.graph-node');
  const lines = page.locator('.graph-link');
  const panel = page.locator('.panel');
  await lines.nth(4).waitFor();
  await page.waitForTimeout(600);
  const size = `@${width}x${height}`;
  check(await nodes.count() === 6 && await lines.count() === 5, `${size} insight visible at once: 5 documents and 1 study`);
  check((await panel.innerText()).includes('653'), `${size} detail panel has default evidence`);
  const top = await page.locator('.graph-canvas').evaluate((el) => Math.round(el.getBoundingClientRect().top));
  check(top < height - 250, `${size} map starts in the first screen (top ${top}px)`);
  const bottom = await page.locator('.graph-canvas').evaluate((el) => Math.round(el.getBoundingClientRect().bottom));
  if (width === 1440) check(bottom <= height, `${size} whole map is in the first screen (bottom ${bottom}px)`);
  await page.screenshot({ path: `${shots}${prefix}explorer-${width}-first-screen.png` });

  for (let step = 1; step <= 4; step++) {
    if (step > 1) await page.getByRole('button', { name: 'Next step' }).click();
    await page.waitForTimeout(600);
    const { clipped, overlaps, zoom, gap } = await mapProblems(page);
    check(!clipped.length && !overlaps.length && zoom >= 0.75 && gap >= 12,
      `${size} step ${step}: clipped ${clipped.join('; ') || 0}, overlaps ${overlaps.join('; ') || 0}, zoom ${zoom.toFixed(2)}, edge gap ${gap}px`);
    const axe = await axeNow(page);
    check(!axe, `${size} step ${step} axe ${axe || 'clean'}`);
    if (width === 1440) await page.locator('.explorer').screenshot({ path: `${shots}${prefix}explorer-step${step}.png` });
  }
  check(await nodes.count() === 9 && await page.locator('.implications li').count() === 3, `${size} last step: 9 items, 3 implications`);

  await page.getByRole('button', { name: 'Explore freely' }).first().click();
  await page.waitForTimeout(500);
  check(await page.locator('.stepper').count() === 0, `${size} free mode has no tour steps`);
  await page.locator('button.chip', { hasText: 'Document' }).click();
  check(await page.locator('.graph-node[data-state=muted]').count() === 4, `${size} highlight by type mutes the rest`);
  const mutedAxe = await axeNow(page);
  check(!mutedAxe, `${size} muted state axe ${mutedAxe || 'clean'}`);
  await nodes.filter({ hasText: 'Paul Niehaus' }).click();
  await page.waitForFunction(() => document.querySelectorAll('.react-flow__edge-path.link.on').length === 2, null, { timeout: 5000 }).catch(() => {});
  check(await page.locator('.graph-node[data-state=selected]').count() === 1
    && await page.locator('.react-flow__edge-path.link.on').count() === 2, `${size} selection highlights node and its 2 relationships`);
  check((await panel.innerText()).includes('co-founder') && await panel.locator('figcaption a[target=_blank]').count() === 1,
    `${size} selection shows quotation and source link`);
  if (width === 1440) await page.locator('.explorer').screenshot({ path: `${shots}${prefix}explorer-free-selected.png` });
  await panel.locator('.connections button').first().click();
  check((await panel.innerText()).includes('Check both ends'), `${size} connection opens relationship`);
  await lines.filter({ hasText: 'registers' }).click();
  await page.locator('.react-flow__edge-path.link.selected').waitFor({ state: 'attached', timeout: 5000 }).catch(() => {});
  check((await panel.innerText()).includes('same trial ID')
    && await page.locator('.react-flow__edge-path.link.selected').count() === 1, `${size} relationship click explains and highlights`);
  await page.keyboard.press('Escape');
  check((await panel.innerText()).toLowerCase().includes('where to begin'), `${size} Escape returns to the summary`);
  const before = (await mapProblems(page)).zoom;
  await page.getByRole('button', { name: 'Zoom in' }).click();
  await page.waitForTimeout(400);
  const zoomed = (await mapProblems(page)).zoom;
  await page.getByRole('button', { name: 'Fit', exact: true }).click();
  await page.waitForTimeout(400);
  const fitted = (await mapProblems(page)).zoom;
  check(zoomed > before && Math.abs(fitted - before) < 0.01, `${size} zoom in and fit work`);
  await page.getByRole('button', { name: 'Guided tour' }).click();
  await page.getByRole('button', { name: 'Reset' }).click();
  await page.waitForTimeout(400);
  check(await nodes.count() === 6, `${size} Reset returns to step 1`);
  await page.getByRole('button', { name: 'List', exact: true }).click();
  check(await page.locator('.evidence-list > li').count() === 6, `${size} list view carries the same items`);
  check(!errors.length, `${size} no console errors ${errors.join(' | ')}`);
  await context.close();
}

// Insight links open the journey at the right step.
{
  const { context, page } = await open(1440, 900, pages.overview);
  await page.locator('.insights a').nth(2).click();
  await page.locator('.stepper [aria-current=step]').filter({ hasText: 'Evidence accuracy' }).waitFor();
  check(true, 'insight card deep-links to its step');
  await context.close();
}

// Keyboard only.
{
  const { context, page } = await open(1440, 900, pages.journey);
  await page.locator('.graph-node').first().waitFor();
  async function tabTo(predicate) {
    for (let i = 0; i < 60; i++) {
      await page.keyboard.press('Tab');
      if (await page.evaluate(predicate)) return true;
    }
    return false;
  }
  check(await tabTo(() => document.activeElement.textContent.trim() === 'Next step'), 'keyboard reaches Next step');
  await page.keyboard.press('Enter');
  check(await tabTo(() => document.activeElement.classList.contains('graph-node')), 'keyboard reaches a map node');
  await page.keyboard.press('Enter');
  check(await page.locator('.panel .panel-close').count() === 1, 'Enter opens the node detail');
  await context.close();
}

// Phone: list by default.
{
  const { context, page } = await open(390, 844, pages.journey, { hasTouch: true, isMobile: true, reducedMotion: 'reduce' });
  await page.locator('.evidence-list').waitFor();
  check(await page.locator('.graph-canvas').count() === 0, 'phone defaults to the list');
  await page.screenshot({ path: `${shots}${prefix}explorer-mobile-first-screen.png` });
  await page.locator('.list-item', { hasText: 'Journal article' }).tap();
  check(await page.locator('.evidence-list blockquote').count() === 1, 'tapping an item expands it inline');
  const axe = await axeNow(page);
  check(!axe, `phone expanded axe ${axe || 'clean'}`);
  await page.screenshot({ path: `${shots}${prefix}explorer-mobile.png`, fullPage: true });
  await page.getByRole('button', { name: 'Map', exact: true }).tap();
  await page.locator('.graph-node').first().waitFor();
  await page.waitForTimeout(500);
  await page.locator('.graph-node').first().tap();
  check(await page.locator('.panel .panel-close').count() === 1, 'phone map is available and tappable');
  await context.close();
}

for (const [name, path] of [['landing', pages.landing], ['overview', pages.overview]]) {
  for (const [device, width, height] of [['desktop', 1440, 900], ['mobile', 390, 844]]) {
    const { context, page } = await open(width, height, path);
    await page.screenshot({ path: `${shots}${prefix}${name}-${device}-first-screen.png` });
    await page.screenshot({ path: `${shots}${prefix}${name}-${device}.png`, fullPage: true });
    if (name === 'overview') {
      const bottom = await page.locator('.hero .button').first().evaluate((el) => el.getBoundingClientRect().bottom);
      check(bottom <= height, `${device} overview: primary action in the first screen (${Math.round(bottom)}px)`);
    }
    await context.close();
  }
}

// Experiment Lab: present with references when released, otherwise absent from the site.
{
  const { context, page } = await open(1440, 900, pages.overview);
  const links = await page.locator('a[href="/donor-trust-graph/experiments"]').count();
  check(hasLab ? links > 0 : links === 0, hasLab ? 'lab is linked' : 'lab is hidden: no page and no link');
  await context.close();
}
if (hasLab) {
  const { context, page } = await open(1440, 900, pages.experiments);
  check((await page.locator('article.item').first().innerText()).includes('not citations given by the assistant'), 'lab references are marked as researcher-added');
  await page.screenshot({ path: `${shots}${prefix}lab.png`, fullPage: true });
  await context.close();
}

for (const name of ['findings', 'method']) {
  for (const [device, width, height] of [['desktop', 1440, 900], ['mobile', 390, 844]]) {
    const { context, page } = await open(width, height, pages[name]);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    check(overflow <= 0, `${name} ${device} no sideways scroll`);
    await page.screenshot({ path: `${shots}${prefix}${name}-${device}.png`, fullPage: true });
    await context.close();
  }
}

await browser.close();
console.log(failures.length ? `\n${failures.length} check(s) failed` : '\nAll browser checks passed');
process.exitCode = failures.length ? 1 : 0;
