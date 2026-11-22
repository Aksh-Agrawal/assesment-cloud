// Local fixtures only. Run with the web dev server at localhost:3100.
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { BrowserEvidence } from './browser-evidence.mjs';
const require = createRequire(import.meta.url);
const origin = 'http://localhost:3100';
const evidence = new BrowserEvidence(resolve('../output/library-folders'));
const packs = [
  ...Array.from({ length: 28 }, (_, i) => ({ set_id: `cell-${i}`, title: `Cells pack ${String(i + 1).padStart(2, '0')}`, subject: 'IAT Biology', display_subject: 'Biology', chapter: 'Cells' })),
  { set_id: 'genes', title: 'Genetics pack', subject: 'Biology', display_subject: 'Biology', chapter: 'Genetics' },
  { set_id: 'general', title: 'Mixed biology', subject: 'Biology', display_subject: 'Biology', chapter: '' },
  { set_id: 'motion', title: 'Motion pack', subject: 'JEE Main Physics', display_subject: 'Physics', chapter: 'Mechanics' },
  ...Array.from({ length: 101 }, (_, i) => ({ set_id: `chem-${i}`, title: `Chemistry pack ${i}`, subject: 'Chemistry', display_subject: 'Chemistry', chapter: `Chapter ${i}` })),
].map(p => ({ ...p, exam: p.subject.startsWith('IAT') ? 'IAT' : 'Other', source: 'Published question bank', version: 1, question_count: 20, size_bytes: 2000, availability: 'available' }));
const browser = await chromium.launch({ channel: 'msedge', headless: true });
try {
  for (const [width, height] of [[1440, 1000], [1024, 900], [390, 844]]) {
    const page = await browser.newPage({ viewport: { width, height } });
    await evidence.watch(page, `folders-${width}`);
    const saved = new Set(), selected = new Set(['cell-0', 'cell-1', 'motion']);
    const facetOffsets = [];
    let failFacets = false;
    await page.route('**/api/student/**', async route => {
      const request = route.request(), url = new URL(request.url());
      const path = url.pathname.replace('/api/student/', ''), q = url.searchParams;
      const respond = (body, status = 200) => route.fulfill({ status, json: body });
      const view = p => ({ ...p, saved: saved.has(p.set_id), selection_id: selected.has(p.set_id) ? `s-${p.set_id}` : null });
      if (path === 'me') return respond({ id: 'account', email: 'fixture@example.test', display_name: 'Learner' });
      if (path === 'profiles') return respond([{ id: 'p1', name: 'Main profile', status: 'active', exam_context: 'IAT' }, { id: 'p2', name: 'Empty profile', status: 'active', exam_context: 'JEE Main' }]);
      if (path === 'library' || path === 'library/facets') {
        if (path.endsWith('facets') && failFacets) { evidence.expectFailure(request.url()); return respond({ detail: 'Folders unavailable. Please retry.' }, 503); }
        let items = packs.map(view).filter(p => !q.has('collection') || p.saved);
        for (const key of ['exam', 'chapter', 'source']) if (q.has(key)) items = items.filter(p => (p[key] || '') === q.get(key));
        if (q.has('subject')) items = items.filter(p => p.display_subject === q.get('subject'));
        if (q.get('search')) items = items.filter(p => `${p.title} ${p.chapter}`.toLowerCase().includes(q.get('search').toLowerCase()));
        if (q.has('saved')) items = items.filter(p => p.saved === (q.get('saved') === 'true'));
        if (q.has('selected')) items = items.filter(p => !!p.selection_id === (q.get('selected') === 'true'));
        if (path.endsWith('facets')) {
          const groups = new Map();
          for (const p of items) {
            const key = [p.exam, p.display_subject, p.chapter, p.source].join('|');
            const f = groups.get(key) || { exam: p.exam, subject: p.display_subject, chapter: p.chapter, source: p.source, sets: 0, questions: 0 };
            f.sets++; f.questions += p.question_count; groups.set(key, f);
          }
          items = [...groups.values()]; facetOffsets.push(Number(q.get('offset') || 0));
        }
        const offset = Number(q.get('offset') || 0), limit = Number(q.get('limit') || (path.endsWith('facets') ? 100 : 24));
        return respond({ items: items.slice(offset, offset + limit), next_offset: offset + limit < items.length ? offset + limit : null });
      }
      if (path.startsWith('collection/')) { const id = path.split('/')[1]; request.method() === 'PUT' ? saved.add(id) : saved.delete(id); return respond({ saved: saved.has(id) }); }
      if (path.startsWith('library/')) {
        const pack = packs.find(p => p.set_id === path.split('/')[1]);
        return respond({ ...view(pack), topics: { Cells: 20 }, web_practice: 'available', pi_compatible: true });
      }
      if (/^profiles\/p[12]\/library$/.test(path)) {
        if (request.method() === 'POST') { const id = request.postDataJSON().set_id; selected.add(id); return respond({ id: `s-${id}` }, 201); }
        return respond(path.includes('/p2/') ? [] : packs.filter(p => selected.has(p.set_id)).map(p => ({ id: `s-${p.set_id}`, set_id: p.set_id, status: 'active', pack: p, deliveries: [] })));
      }
      if (/\/library\/s-/.test(path)) { if (request.method() === 'DELETE') selected.delete(path.split('/s-')[1]); return respond({}); }
      if (path === 'resources' || path === 'resource-collections' || path.endsWith('/imports')) return respond({ items: [], next_offset: null });
      return respond([]);
    });
    const open = name => page.getByRole('button', { name: `Open ${name} folder`, exact: true }).click();
    const noOverflow = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `overflow at ${width}`);
    const axe = async () => {
      await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
      const violations = await page.evaluate(async () => (await window.axe.run({ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'] } })).violations);
      assert.deepEqual(violations.map(v => ({ id: v.id, targets: v.nodes.map(n => n.target) })), []);
    };
    await page.goto(origin + '/library/p1');
    const library = page.getByRole('region', { name: 'Library', exact: true });
    await page.getByRole('button', { name: 'Open Biology folder', exact: true }).waitFor();
    assert.equal(await library.locator('article').count(), 0);
    assert.match(await page.getByRole('button', { name: 'Open Biology folder', exact: true }).innerText(), /3 chapters.*30 packs.*600 questions/s);
    assert.ok(facetOffsets.includes(100), 'folders beyond first facet page are loaded');
    await noOverflow(); await axe();
    await page.screenshot({ path: resolve(`../output/library-folders/subjects-${width}.png`), fullPage: true });
    // Native folder buttons support keyboard entry and transfer focus to the heading.
    await page.getByRole('button', { name: 'Open Biology folder', exact: true }).focus();
    await page.keyboard.press('Enter');
    await page.getByRole('button', { name: 'Open Cells folder', exact: true }).waitFor();
    await page.waitForFunction(() => document.activeElement?.id === 'library-folder-title');
    assert.equal(await library.locator('.library-folder-card').count(), 3);
    await page.screenshot({ path: resolve(`../output/library-folders/chapters-${width}.png`), fullPage: true });
    await open('General practice');
    await page.getByRole('heading', { name: 'Mixed biology', exact: true }).waitFor();
    assert.equal(await library.locator('article').count(), 1);
    await library.getByRole('navigation', { name: 'Practice pack folders' }).getByRole('button', { name: 'Biology', exact: true }).click();
    await open('Cells');
    await page.getByRole('heading', { name: 'Cells pack 01', exact: true }).waitFor();
    assert.equal(await library.locator('article').count(), 24);
    await library.getByRole('button', { name: 'Next page', exact: true }).click();
    await page.getByRole('heading', { name: 'Cells pack 25', exact: true }).waitFor();
    assert.equal(await library.locator('article').count(), 4);
    await library.getByRole('button', { name: 'Previous page', exact: true }).click();
    const first = library.locator('article').filter({ has: page.getByRole('heading', { name: 'Cells pack 01', exact: true }) });
    await first.getByRole('button', { name: 'View details', exact: true }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('button', { name: 'Save to My Library', exact: true }).click();
    await dialog.getByRole('button', { name: 'Unsave', exact: true }).waitFor();
    await page.keyboard.press('Escape');
    await noOverflow(); await axe();
    await library.getByRole('button', { name: 'My Library', exact: true }).click();
    await open('Biology'); await open('Cells');
    await page.getByRole('heading', { name: 'Cells pack 01', exact: true }).waitFor();
    assert.equal(await library.locator('article').count(), 1);
    await library.getByRole('button', { name: 'Explore', exact: true }).click();
    await library.locator('.library-pack-filters > summary').click();
    await library.getByLabel('Search question sets').fill('Genetics');
    await library.getByRole('button', { name: 'Search', exact: true }).click();
    await open('Biology'); await open('Genetics');
    await page.getByRole('heading', { name: 'Genetics pack', exact: true }).waitFor();
    await library.getByRole('button', { name: 'Clear filters', exact: true }).click();
    failFacets = true;
    await library.getByRole('button', { name: 'My Library', exact: true }).click();
    await library.getByText('Folders unavailable. Please retry.', { exact: true }).waitFor();
    failFacets = false;
    await library.getByRole('button', { name: 'Retry', exact: true }).click();
    await page.getByRole('button', { name: 'Open Biology folder', exact: true }).waitFor();
    await page.goto(origin + '/practice/p1');
    const practice = page.getByRole('region', { name: 'Practice & Downloads', exact: true });
    await open('Biology'); await open('Cells');
    await page.getByRole('heading', { name: 'Cells pack 01', exact: true }).waitFor();
    assert.equal(await practice.locator('article').count(), 2);
    assert.equal(await practice.getByRole('link', { name: 'Practice on Web', exact: true }).count(), 2);
    const card = practice.locator('article').first();
    await card.locator('summary').click();
    await card.getByRole('button', { name: 'Remove from Practice', exact: true }).click();
    await page.getByRole('heading', { name: 'Cells pack 01', exact: true }).waitFor({ state: 'hidden' });
    await noOverflow(); await axe();
    await practice.getByLabel('Study profile', { exact: true }).selectOption('p2');
    await practice.getByText('No available packs in Practice yet.', { exact: true }).waitFor();
    assert.equal(await practice.locator('.library-folder-card').count(), 0);
    evidence.assertClean(page);
    await evidence.finish(page); await page.close();
    console.log(`PASS ${width}px: subject/chapter folders, counts across pages, keyboard, pagination, general practice, save, search, retry, practice, removal, profile isolation, axe, overflow, console`);
  }
} finally { try { await evidence.finishAll(); } finally { await browser.close(); } }
