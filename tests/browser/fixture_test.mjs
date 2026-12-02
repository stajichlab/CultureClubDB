// Browser test on the synthetic fixture (tests/fixtures/site_fixture.json). Run via tests/browser/run.sh.
// Default-exports the driver the browser-automation runner expects; returns {passed, failed, failures}.
export default async function run(page) {
  const failures = []; let passed = 0;
  const check = (name, cond, detail) => { if (cond) passed++; else failures.push(detail === undefined ? name : `${name}: ${JSON.stringify(detail)}`); };
  const eq = (name, got, want) => check(name, JSON.stringify(got) === JSON.stringify(want), { got, want });
  const base = page.url().split('#')[0];
  await page.waitForSelector('html[data-timings]', { state: 'attached', timeout: 20000 });

  const rendered = async () => Number((await page.getAttribute('html', 'data-rendered')) || 0);
  async function act(fn) {
    const before = await rendered();
    await fn();
    await page.waitForFunction((b) => Number(document.documentElement.dataset.rendered || 0) > b, before, { timeout: 10000 });
  }
  const setInternal = async (on) => { if ((await page.isChecked('#f-internal')) !== on) await act(() => page.setChecked('#f-internal', on)); };
  async function q(text) {   // set the value without an input event (no debounce race), submit with Enter
    await act(async () => { await page.locator('#q').evaluate((el, v) => { el.value = v; }, text); await page.press('#q', 'Enter'); });
    return {
      accs: await page.locator('.row a.acc').allTextContents(),
      status: await page.textContent('#status'),
      notice: (await page.locator('.notice').allTextContents()).join(' '),
      html: await page.innerHTML('#view'),
    };
  }

  check('internal toggle is offered', !(await page.locator('#internal-label').isHidden()));
  check('internal off by default', !(await page.isChecked('#f-internal')));

  let r = await q('1234');
  eq('bare number lists every series, unprefixed first', r.accs, ['NRRL 1234', 'NRRL B-1234', 'NRRL NRS-1234', 'NRRL Y-1234', 'NRRL YB-1234']);
  check('hidden internal A-1234 is announced', /1 more match/.test(r.notice), r.notice);
  r = await q('Y-1234'); eq('prefixed exact', r.accs, ['NRRL Y-1234']);
  r = await q('y1234'); eq('no hyphen, lowercase', r.accs, ['NRRL Y-1234']);
  r = await q('NRRL Y-182'); eq('exact plus alias hit, no fuzzy padding', r.accs, ['NRRL Y-182', 'NRRL Y-543']);
  r = await q('ATCC 22738'); eq('other collection number', r.accs, ['NRRL 1234']);
  r = await q('cbs 125.68'); eq('alias, lowercase', r.accs, ['NRRL 1234']);
  r = await q('IFO 77'); eq('historic IFO code', r.accs, ['NRRL 1234']);
  r = await q('nbrc 77'); eq('modern code finds the same strain', r.accs, ['NRRL 1234']);

  r = await q('A-9483');
  eq('legacy A- number, internal hidden: alias hit on the public strain', r.accs, ['NRRL 1234']);
  check('internal match announced', /1 more match/.test(r.notice), r.notice);
  await setInternal(true);
  r = await q('A-9483'); eq('internal shown: accession first, then alias hit', r.accs, ['NRRL A-9483', 'NRRL 1234']);
  check('internal badge shown', /NRRL 2014 internal/.test(r.html));
  await setInternal(false);

  r = await q('Absidia corymbifera');
  eq('old name (taxonomy synonym) finds the current strain', r.accs, ['NRRL 1300']);
  check('2014 old-name record hidden but announced', /1 more match/.test(r.notice), r.notice);
  await setInternal(true); r = await q('Absidia corymbifera'); eq('with internal', r.accs.sort(), ['NRRL 1300', 'NRRL 1301']); await setInternal(false);
  r = await q('Mycocladus corymbifer'); eq('second synonym', r.accs, ['NRRL 1300']);
  r = await q('Monilia parapsilosis'); eq('synonym stored once per taxon reaches all its strains', r.accs.sort(), ['NRRL Y-182', 'NRRL Y-543']);
  r = await q('Mortierella glauca'); eq('2014 former name finds the public strain', r.accs, ['NRRL 1235']);
  r = await q('Absidia anomla'); check('misspelling still finds it', r.accs.includes('NRRL 1234'), r.accs);
  r = await q('Fusarium');
  eq('genus', r.accs.sort(), ['NRRL 1400', 'NRRL 1401']);
  check('HTML in a name is escaped, not rendered', r.html.includes('&lt;img src=x&gt;') && !(await page.locator('#view img').count()), r.html.slice(0, 200));
  await act(() => page.setChecked('#f-type', true));
  eq('type strains only', await page.locator('.row a.acc').allTextContents(), ['NRRL 1401']);
  await act(() => page.setChecked('#f-type', false));
  r = await q('united states'); check('normalized country: long form finds raw US(1945)', r.accs.includes('NRRL 1403'), r.accs);
  r = await q('usa'); check('normalized country: short form too', r.accs.includes('NRRL 1403'), r.accs);
  r = await q('Bacillus'); eq('prokaryote names', r.accs.length, 3);
  await act(() => page.setChecked('#f-prokaryote', false));
  eq('collection filter excludes them', await page.locator('.row a.acc').count(), 0);
  await act(() => page.setChecked('#f-prokaryote', true));
  r = await q(''); check('browse mode shows the public total', /^18 results/.test(r.status), r.status);
  r = await q('zzzzqq'); check('no match message', /No matches/.test(r.html) && /^0 results/.test(r.status), r.status);

  // other collections (FGSC fixture rows)
  check('collection filter is offered', (await page.locator('#f-fgsc').count()) === 1);
  r = await q('FGSC A1234'); eq('other collection by code + id', r.accs, ['FGSC A1234']);
  r = await q('fgsc:2489'); eq('other collection, colon form', r.accs, ['FGSC 2489']);
  r = await q('A1234'); eq('bare id also finds it (NRRL A-1234 is internal and hidden)', r.accs, ['FGSC A1234']);
  r = await q('crassa'); eq('other collection found by name text', r.accs, ['FGSC 2489']);
  r = await q('1234'); check('other collections never join the NRRL number list', !r.accs.some((a) => a.startsWith('FGSC')), r.accs);
  r = await q('FGSC A999'); check('collection names are escaped', !/<img/.test(r.html) && /&lt;img src=x&gt;/.test(r.html), r.html.slice(0, 300));
  await q('FGSC A1234');
  await act(() => page.uncheck('#f-fgsc'));
  eq('collection filter hides it', await page.locator('.row a.acc').allTextContents(), []);
  await act(() => page.check('#f-fgsc'));
  await act(() => page.goto(base + '#/strain/FGSC%3AA1234'));
  await page.waitForSelector('dl.detail');
  const fd = (await page.textContent('#view')).replace(/\s+/g, ' ');
  check('collection detail: fields', /FGSC A1234/.test(fd) && /nidulans/.test(fd) && /riboA1;wA3/.test(fd) && /Aspergillus test group/.test(fd), fd.slice(0, 300));
  eq('collection detail: link back', await page.getAttribute('#view a[href*="fgsc.net"]', 'href'), 'https://www.fgsc.net/strain_detail.php?id=101');
  await act(() => page.goto(base + '#/?q=FGSC&type=1'));
  check('type-only filter that hides everything says so', /hides \d+ other match/.test(await page.textContent('#view')), await page.textContent('#view'));
  await act(() => page.click('#show-all-types'));
  check('"Show all" turns the filter off', !(await page.isChecked('#f-type')) && (await page.locator('.row a.acc').count()) >= 3);
  // detail page
  await act(() => page.goto(base + '#/strain/NRRL-1234'));
  await page.waitForSelector('dl.detail');
  const d = (await page.textContent('#view')).replace(/\s+/g, ' ');
  check('detail: aliases', /ATCC 22738, CBS 125.68, NRRL A-9483, IFO 77|ATCC 22738, CBS 125.68, NRRL A-9483, NBRC 77/.test(d), d.slice(0, 400));
  check('detail: taxonomy synonym', /Mucor anomalus/.test(d));
  check('detail: unparsed designation kept', /Other designationsBlakeslee C369|Other designations Blakeslee C369/.test(d));
  check('detail: same-number siblings incl. internal badge', /Other strains with the same number/.test(d) && /NRRL B-1234/.test(d) && /2014 internal/.test(d));
  check('detail: unknown temp hidden', !/Optimum temp \(°C\)\s*0\b/.test(d));
  check('detail: lookup links', (await page.locator('#view a[href*="ncbi.nlm.nih.gov"]').count()) >= 4);
  await act(() => page.goto(base + '#/strain/NRRL-1403'));
  await page.waitForSelector('dl.detail');
  check('detail: normalized country with the catalog value', /USA \(catalog: US\(1945\)\)/.test((await page.textContent('#view')).replace(/\s+/g, ' ')));
  await act(() => page.goto(base + '#/strain/NRRL-77777'));
  check('detail: unknown strain', /No such strain/.test(await page.textContent('#view')));

  // permalink round trip and export
  await act(() => page.goto(base + '#/?q=Fusarium&type=1'));
  eq('permalink restores query', await page.inputValue('#q'), 'Fusarium');
  check('permalink restores filter', await page.isChecked('#f-type'));
  eq('permalink result', await page.locator('.row a.acc').allTextContents(), ['NRRL 1401']);
  await page.uncheck('#f-type');
  await page.waitForTimeout(300);
  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('#export')]);
  const fs = await import('node:fs');
  const lines = fs.readFileSync(await dl.path(), 'utf8').split('\n').filter(Boolean);
  check('export header cites NRRL', /USDA-ARS Culture Collection/.test(lines[0]), lines[0]);
  eq('export rows (+2 comment lines + header)', lines.length, 2 + 1 + 2);
  return { passed, failed: failures.length, failures };
}
