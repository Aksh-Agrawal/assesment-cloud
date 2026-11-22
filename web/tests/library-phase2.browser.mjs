// Rendered Phase 2 UI contract. Start a LOCAL web server first; APIs are fixtures.
// LIBRARY_TEST_URL=http://localhost:3100 node tests/library-phase2.browser.mjs
// This complements backend authorization tests; it does not certify a deployed API.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { BrowserEvidence } from './browser-evidence.mjs';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const origin = process.env.LIBRARY_TEST_URL || 'http://localhost:3100';
assert.ok(['localhost', '127.0.0.1'].includes(new URL(origin).hostname), 'Only a local fixture server is allowed');
const output = resolve(process.env.LIBRARY_SCREENSHOTS || '../output/library-phase2');
mkdirSync(output, { recursive: true });
const evidence = new BrowserEvidence(output);
const profiles = [{ id: 'p1', name: 'JEE learner', exam_context: 'JEE Main', status: 'active' }, { id: 'p2', name: 'IAT learner', exam_context: 'IAT', status: 'active' }];
const packs = [
  { set_id: 'motion', title: 'Motion practice', subject: 'JEE Main Chemistry', display_subject: 'Chemistry', chapter: 'General Organic Chemistry', exam: 'JEE Main', source: 'Published question bank' },
  { set_id: 'iat', title: 'IAT biology practice', subject: 'IAT Biology', display_subject: 'Biology', chapter: 'Cells', exam: 'IAT', source: 'Published question bank' },
  { set_id: 'upload', title: 'My revision questions', subject: 'Chemistry', display_subject: 'Chemistry', chapter: 'Atoms', exam: 'Other', source: 'My upload' },
  ...Array.from({ length: 25 }, (_, i) => ({ set_id: `extra-${i}`, title: `Revision ${String(i).padStart(2, '0')}`, subject: 'JEE Main Chemistry', display_subject: 'Chemistry', chapter: 'General Organic Chemistry', exam: 'JEE Main', source: 'Published question bank' })),
].map(p => ({ ...p, version: 1, question_count: 20, size_bytes: 2000, availability: 'available', web_practice: 'available' }));
let browser;
try {
  browser = await chromium.launch({ channel: 'msedge', executablePath: process.env.BROWSER_EXECUTABLE, headless: true });
  for (const [width, height] of [[1440, 1000], [1024, 900], [390, 844]]) {
    const page = await browser.newPage({ viewport: { width, height } });
    await evidence.watch(page, `library-${width}`);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const saved = new Set(), selected = new Map();
    let failCatalog = false, slowCatalog = false;
    await page.route('**/api/student/**', async route => {
      const request = route.request(), url = new URL(request.url());
      const path = url.pathname.replace('/api/student/', ''), params = url.searchParams;
      const profile = params.get('profile_id') || 'p1';
      const view = p => ({ ...p, saved: saved.has(p.set_id), selection_id: selected.get(profile)?.has(p.set_id) ? `selection-${p.set_id}` : null });
      const respond = (body, status = 200) => route.fulfill({ status, json: body });
      if (path === 'me') return respond({ id: 'a', email: 'fixture@example.test', display_name: 'Library learner' });
      if (path === 'profiles') return respond(profiles);
      if (path === 'resources' || path === 'resource-collections' || /^profiles\/p[12]\/imports$/.test(path)) return respond({ items: [], next_offset: null });
      if (path === 'library/facets') {
        let items = packs.map(view).filter(p => !params.get('collection') || p.source === 'My upload' || p.saved);
        if (params.get('search')) items = items.filter(p => `${p.title} ${p.chapter}`.toLowerCase().includes(params.get('search').toLowerCase()));
        for (const key of ['source']) if (params.get(key)) items = items.filter(p => p[key] === params.get(key));
        if (params.get('saved')) items = items.filter(p => p.saved === (params.get('saved') === 'true'));
        if (params.get('selected')) items = items.filter(p => !!p.selection_id === (params.get('selected') === 'true'));
        const groups = new Map();
        for (const p of items) {
          const key = [p.exam, p.display_subject, p.chapter, p.source].join('|');
          const f = groups.get(key) || { exam: p.exam, subject: p.display_subject, chapter: p.chapter, source: p.source, sets: 0, questions: 0 };
          f.sets++; f.questions += p.question_count; groups.set(key, f);
        }
        return respond({ items: [...groups.values()], next_offset: null });
      }
      if (path === 'library') {
        if (slowCatalog) await new Promise(r => setTimeout(r, 600));
        if (failCatalog) {
          evidence.expectFailure(request.url());
          return respond({ detail: 'Library unavailable. Please retry.' }, 503);
        }
        let items = packs.map(view).filter(p => !params.get('collection') || p.source === 'My upload' || p.saved);
        for (const key of ['exam', 'chapter', 'source']) if (params.get(key)) items = items.filter(p => p[key] === params.get(key));
        if (params.get('subject')) items = items.filter(p => p.display_subject === params.get('subject'));
        if (params.get('search')) items = items.filter(p => `${p.title} ${p.chapter}`.toLowerCase().includes(params.get('search').toLowerCase()));
        if (params.get('saved')) items = items.filter(p => p.saved === (params.get('saved') === 'true'));
        if (params.get('selected')) items = items.filter(p => !!p.selection_id === (params.get('selected') === 'true'));
        const offset = Number(params.get('offset') || 0), limit = Number(params.get('limit') || 24);
        return respond({ items: items.slice(offset, offset + limit), next_offset: offset + limit < items.length ? offset + limit : null });
      }
      if (path.startsWith('collection/')) { const id = path.split('/')[1]; request.method() === 'PUT' ? saved.add(id) : saved.delete(id); return respond({ saved: saved.has(id) }); }
      if (path.startsWith('library/')) {
        const p = packs.find(p => p.set_id === path.split('/')[1]);
        return respond(path.endsWith('/versions') ? [p] : { ...view(p), topics: { Motion: 20 }, difficulties: { 1: 20 }, marking: { correct: 4, wrong: -1, skip: 0 }, pi_compatible: true, can_edit: p.source === 'My upload' });
      }
      const selectionPath = path.match(/^profiles\/(p[12])\/library$/);
      if (selectionPath) {
        const id = selectionPath[1];
        if (request.method() === 'POST') {
          const body = request.postDataJSON();
          if (!selected.has(id)) selected.set(id, new Set());
          selected.get(id).add(body.set_id);
          return respond({ id: `selection-${body.set_id}` }, 201);
        }
        return respond(packs.filter(p => selected.get(id)?.has(p.set_id)).map(p => ({ id: `selection-${p.set_id}`, set_id: p.set_id, status: 'active', pack: p, deliveries: [] })));
      }
      if (path === 'uploads' || path.endsWith('/links')) return respond([]);
      if (path.includes('/practice')) return respond([]);
      return respond([]);
    });
    await page.goto(origin + '/library/p1');
    const library = page.getByRole('region', { name: 'Library', exact: true });
    await library.getByRole('button', { name: 'Open Chemistry folder', exact: true }).click();
    await library.getByRole('button', { name: 'Open General Organic Chemistry folder', exact: true }).click();
    await library.getByText('Motion practice', { exact: true }).waitFor();
    assert.equal(await library.locator('article').count(), 24);
    await library.getByRole('button', { name: 'Next page', exact: true }).click();
    await library.getByRole('button', { name: 'Previous page' }).click();
    await library.locator('.library-pack-filters > summary').click();
    await library.getByLabel('Exam', { exact: true }).selectOption('JEE Main');
    await library.getByLabel('Subject', { exact: true }).selectOption('Chemistry');
    await library.getByRole('button', { name: 'Open General Organic Chemistry folder', exact: true }).click();
    await library.getByText('Motion practice', { exact: true }).waitFor();
    const motion = library.locator('article').filter({ has: page.getByRole('heading', { name: 'Motion practice', exact: true }) });
    await motion.getByRole('button', { name: 'View details' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('heading', { name: 'Topics', exact: true }).waitFor();
    await dialog.getByRole('button', { name: 'Save to My Library', exact: true }).click();
    await dialog.getByRole('button', { name: 'Unsave', exact: true }).waitFor();
    await dialog.getByRole('button', { name: 'Add to Practice', exact: true }).click();
    await dialog.getByRole('link', { name: 'Open Practice', exact: true }).waitFor();
    await page.keyboard.press('Escape');
    await library.getByRole('button', { name: 'My Library', exact: true }).click();
    await library.getByRole('button', { name: 'Open Chemistry folder', exact: true }).click();
    await library.getByRole('button', { name: 'Open Atoms folder', exact: true }).click();
    await library.getByText('My revision questions', { exact: true }).waitFor();
    assert.equal(await library.locator('article').count(), 1);
    await library.getByRole('button', { name: 'Create or Import', exact: true }).click();
    await library.getByRole('region', { name: 'Create or Import', exact: true }).waitFor();
    await library.getByRole('button', { name: 'Back to My Library' }).click();
    await library.getByLabel('Study profile', { exact: true }).selectOption('p2');
    await library.getByRole('button', { name: 'Open Chemistry folder', exact: true }).click();
    await library.getByRole('button', { name: 'Open General Organic Chemistry folder', exact: true }).click();
    await library.getByText('Motion practice', { exact: true }).waitFor();
    assert.equal(await library.getByRole('link', { name: 'Open Practice', exact: true }).count(), 0);
    await library.getByRole('button', { name: 'Explore', exact: true }).click();
    await library.locator('.library-pack-filters > summary').click();
    await library.getByLabel('Exam', { exact: true }).selectOption('IAT');
    assert.equal(await library.getByRole('button', { name: 'Open Biology folder', exact: true }).isDisabled(), true);
    await library.getByLabel('Search question sets').fill('nothing matches');
    await library.getByRole('button', { name: 'Search', exact: true }).click();
    await library.getByText('No question sets match this view.', { exact: true }).waitFor();
    failCatalog = true;
    await library.getByRole('button', { name: 'Clear filters', exact: true }).first().click();
    await library.getByText('Library unavailable. Please retry.', { exact: true }).waitFor();
    failCatalog = false; slowCatalog = true;
    await library.getByRole('button', { name: 'Retry', exact: true }).click();
    await library.getByRole('status', { name: 'Loading question sets' }).waitFor();
    await library.getByRole('button', { name: 'Open Chemistry folder', exact: true }).click();
    await library.getByRole('button', { name: 'Open General Organic Chemistry folder', exact: true }).click();
    await library.getByText('Motion practice', { exact: true }).waitFor();
    slowCatalog = false;
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
    const violations = await page.evaluate(async () => (await window.axe.run({ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'] } })).violations);
    assert.deepEqual(violations.map(v => ({ id: v.id, nodes: v.nodes.map(n => n.target) })), []);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (width === 390) assert.deepEqual(await library.locator('button, a, input, select, summary').evaluateAll(elements => elements.filter(e => e.getClientRects().length && (e.getBoundingClientRect().width < 48 || e.getBoundingClientRect().height < 48)).map(e => e.outerHTML)), []);
    assert.deepEqual(errors, []);
    evidence.assertClean(page);
    await page.screenshot({ path: resolve(output, `library-${width}.png`), fullPage: true });
    await evidence.finish(page); await page.close();
    console.log(`PASS ${width}px: navigation, filters, pagination, details, save, selection, profile isolation, uploads, recovery, axe, overflow`);
  }
} finally { try { await evidence.finishAll(); } finally { await browser?.close(); } }
