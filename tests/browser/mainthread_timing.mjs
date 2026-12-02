// Throttled timing of the worker code run on the main thread (see mainthread.html). PROFILE=desktop|throttled.
export default async function run(page) {
  const profile = process.env.PROFILE || 'throttled';
  const url = page.url();
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Network.enable');
  await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
  if (profile === 'throttled') {
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: (9 * 1024 * 1024) / 8, uploadThroughput: (1.5 * 1024 * 1024) / 8 });
  }
  const t0 = Date.now();
  await page.goto(url, { waitUntil: 'commit' });
  await page.waitForSelector('html[data-main-result]', { state: 'attached', timeout: 240000 });
  const r = JSON.parse(await page.getAttribute('html', 'data-main-result'));
  const ms = r.queries.map((q) => q.ms).sort((a, b) => a - b);
  const pct = (p) => ms[Math.min(ms.length - 1, Math.floor(p * ms.length))];
  const rd = (x) => Math.round(x);
  return { profile, exact_ready_ms: rd(r.exact_ready_wall_ms), text_ready_ms: rd(r.text_ready_wall_ms),
           phases: Object.fromEntries(Object.entries(r.phases).map(([k, v]) => [k, rd(v)])),
           search_compute_ms: { n: ms.length, p50: +pct(0.5).toFixed(1), p95: +pct(0.95).toFixed(1), max: +ms[ms.length - 1].toFixed(1) } };
}
