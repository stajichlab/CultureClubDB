// Load and query timing with optional throttling (Chrome DevTools protocol). PROFILE=desktop|throttled.
// NOTE: Chrome's CPU throttle reaches the page's main thread only, not dedicated workers (Emulation.setCPUThrottlingRate on a worker
// target returns "only supported for pages"), so `throttled` here slows the UI but not the worker. Use mainthread_timing.mjs for the
// worker's cost under throttling.
// throttled = 4x CPU slowdown + 9 Mbit/s down, 150 ms latency (DevTools "Fast 4G"-like), cache disabled, gzip served.
export default async function run(page) {
  const profile = process.env.PROFILE || 'desktop';
  const url = page.url().split('#')[0];
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
  if (profile === 'throttled') {
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: (9 * 1024 * 1024) / 8, uploadThroughput: (1.5 * 1024 * 1024) / 8 });
  }
  const rendered = async () => Number((await page.getAttribute('html', 'data-rendered')) || 0);
  const out = { profile };
  const t0 = Date.now();
  await page.goto(url, { waitUntil: 'commit' });
  await page.waitForFunction(() => !document.querySelector('#status').textContent.startsWith('Loading'), null, { timeout: 180000, polling: 20 });
  out.first_results_ms = Date.now() - t0;     // browse results on screen: exact lookups + first page usable
  // an exact lookup while the text index is still being built
  const timeQuery = async (text) => {
    const b = await rendered(); const s = Date.now();
    await page.locator('#q').evaluate((el, v) => { el.value = v; }, text);
    await page.press('#q', 'Enter');
    await page.waitForFunction((n) => Number(document.documentElement.dataset.rendered || 0) > n, b, { timeout: 30000, polling: 5 });
    return Date.now() - s;
  };
  const indexing = !(await page.locator('html[data-timings]').count());
  out.exact_while_indexing_ms = indexing ? await timeQuery('Y-182') : null;
  await page.waitForSelector('html[data-timings]', { state: 'attached', timeout: 180000 });
  out.text_ready_ms = Date.now() - t0;
  out.worker = JSON.parse(await page.getAttribute('html', 'data-timings'));
  for (const k of Object.keys(out.worker)) out.worker[k] = Math.round(out.worker[k]);
  const queries = ['Y-182', '1234', 'ATCC 22738', 'Fusarium', 'Absidia corymbifra', 'Poland', 'soil', 'Candida parapsilosis'];
  const samples = {};
  for (const rep of [0, 1, 2, 3, 4]) for (const qy of queries) (samples[qy] ||= []).push(await timeQuery(qy));
  const all = Object.values(samples).flat().sort((a, b) => a - b);
  const pct = (p) => all[Math.min(all.length - 1, Math.floor(p * all.length))];
  out.query_ms = { n: all.length, p50: pct(0.5), p95: pct(0.95), max: all[all.length - 1], slowest: Object.entries(samples).map(([k, v]) => [k, Math.max(...v)]).sort((a, b) => b[1] - a[1]).slice(0, 3) };
  out.transfer = await page.evaluate(() => performance.getEntriesByType('resource').map((r) => [r.name.split('/').pop(), r.transferSize, r.decodedBodySize]).filter((r) => /site.json/.test(r[0])));
  return out;
}
