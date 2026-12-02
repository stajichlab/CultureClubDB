export default async function run(page) {
  await page.waitForSelector('html[data-timings]', { state: 'attached', timeout: 60000 });
  const t = JSON.parse(await page.getAttribute('html', 'data-timings'));
  return Object.fromEntries(Object.entries(t).map(([k, v]) => [k, Math.round(v)]));
}
