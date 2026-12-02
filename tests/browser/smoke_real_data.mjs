export default async function run(page, ui) {
  const out = {};
  await page.waitForFunction(() => window.__textReady === true, null, { timeout: 60000 });
  out.timings = await page.evaluate(() => JSON.parse(JSON.stringify(window.__timings || null)));
  out.mem_mb = await page.evaluate(() => performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1e6) : null);
  async function q(text, label) {
    await page.fill('#q', text); await page.press('#q', 'Enter');
    await page.waitForFunction(() => document.querySelector('#status').textContent.includes('result'), null, { timeout: 10000 });
    await page.waitForTimeout(250);
    out[label] = { status: await page.textContent('#status'), rows: (await page.locator('.row').allTextContents()).slice(0, 3).map((s) => s.replace(/\s+/g, ' ').slice(0, 130)) };
  }
  await q('NRRL Y-182', 'Y-182_exact_only');
  await q('IFO 1234', 'IFO_1234_maps_to_NBRC');
  await q('cbs 125.68', 'cbs_lowercase');
  await q('y1234', 'y1234_no_hyphen');
  await q('Rhizopus oryzae', 'text_only_when_no_exact');
  await q('zzzzqq', 'no_match');
  out.no_match_msg = await page.locator('#view').textContent();
  // permalink + filters round trip
  await page.goto(page.url().split('#')[0] + '#/?q=Fusarium&type=1&col=fungi');
  await page.waitForFunction(() => document.querySelector('#status').textContent.includes('Fusarium'), null, { timeout: 10000 });
  out.hash_state = { q: await page.inputValue('#q'), type: await page.isChecked('#f-type'), prok: await page.isChecked('#f-prokaryote'), status: await page.textContent('#status') };
  // export
  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('#export')]);
  const path = await dl.path(); const fs = await import('node:fs');
  const txt = fs.readFileSync(path, 'utf8').split('\n');
  out.export = { name: dl.suggestedFilename(), lines: txt.length, head: txt.slice(0, 4).map((l) => l.slice(0, 150)) };
  return out;
}
