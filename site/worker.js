// Search worker: holds the data, exact-lookup maps and the MiniSearch text index. Classic worker (importScripts).
importScripts("vendor/minisearch-7.1.0.min.js");
let D = null, byAcc = new Map(), byNum = new Map(), byAlias = new Map(), byAliasId = new Map(), ms = null, textReady = false;
let sourceCollection = [];
const byExtra = new Map();                  // other-collection records: "FGSC:A188" and bare "A188" (upper case) -> indexes
const isNRRL = (r) => r.a.startsWith("NRRL:");
const PAGE = 50;

importScripts("normalize_id.js?v=dev");
const { parse, canonical } = self.NRRLID;

function aliasKey(q) {
  // "ATCC 22738", "cbs:125.68", "IFO 6666" -> "ATCC:22738", "CBS:125.68", "NBRC:6666"
  const t = String(q).normalize("NFKC").trim().toUpperCase();
  const codes = Object.keys(D.meta.codes).sort((a, b) => b.length - a.length);
  for (const c of codes) {
    if (t.startsWith(c)) {
      const rest = t.slice(c.length);
      if (/^\d/.test(rest) || /^[\s:_-]+\S/.test(rest)) {
        const id = rest.replace(/^[\s:_-]+/, "").trim();
        if (id) return `${D.meta.codes[c]}:${id}`;
      }
    }
  }
  return null;
}

const COUNTRY_EXTRA = { USA: "United States", "United Kingdom": "UK" };   // so the common long/short forms find them
const tokenizeText = (r) => [isNRRL(r) ? "" : r.a.replace(":", " "), r.gp, (r.x || []).map((p) => p[1]).join(" "), r.so, r.su, r.lo, r.c, r.cr, COUNTRY_EXTRA[r.c], r.ar, r.me, r.pr, (r.al || []).join(" "), (r.au || []).join(" ")].filter(Boolean).join(" ");
const synText = (r) => (r.t && D.taxa[r.t] ? [D.taxa[r.t][0], ...D.taxa[r.t][1]].join(" ") : "");

async function init(url) {
  const t0 = performance.now();
  const res = await fetch(url, { cache: "no-cache" });   // revalidate (ETag): a new release shows up without a hard refresh, and an unchanged file is not downloaded again
  const buf = await res.arrayBuffer();
  const t1 = performance.now();
  D = JSON.parse(new TextDecoder().decode(buf));
  const tp = performance.now();
  sourceCollection = D.meta.sources.map((s) => s.collection);
  D.recs.forEach((r, i) => {
    byAcc.set(r.a, i);
    if (!isNRRL(r)) {
      const [code, id] = [r.a.slice(0, r.a.indexOf(":")), r.a.slice(r.a.indexOf(":") + 1)];
      for (const k of [r.a.toUpperCase(), code + " " + id.toUpperCase(), id.toUpperCase()]) (byExtra.get(k) || byExtra.set(k, []).get(k)).push(i);
      return;                                // other collections never enter the NRRL number maps
    }
    const m = /(\d+)/.exec(r.a);
    const n = parseInt(m[1], 10);
    (byNum.get(n) || byNum.set(n, []).get(n)).push(i);
    for (const al of r.al || []) {
      (byAlias.get(al) || byAlias.set(al, []).get(al)).push(i);
      const id = al.slice(al.indexOf(":") + 1);
      (byAliasId.get(id) || byAliasId.set(id, []).get(id)).push(i);
    }
  });
  const t2 = performance.now();
  postMessage({ type: "exact-ready", meta: D.meta, timings: { fetch_ms: t1 - t0, parse_ms: tp - t1, maps_ms: t2 - tp, bytes: buf.byteLength } });
  ms = new MiniSearch({
    fields: ["n", "o", "sy", "tx"],
    idField: "i",
    storeFields: [],
    searchOptions: { boost: { n: 3, o: 2, sy: 2 }, prefix: true, fuzzy: (t) => (t.length > 5 ? 0.2 : false), combineWith: "AND" },
  });
  const docs = D.recs.map((r, i) => ({ i, n: r.n, o: (r.o || []).join(" "), sy: synText(r), tx: tokenizeText(r) }));
  await ms.addAllAsync(docs, { chunkSize: 2000 });
  textReady = true;
  postMessage({ type: "ready", timings: { index_ms: performance.now() - t2, total_ms: performance.now() - t0 } });
}

// Sort keys for the results table. Blank values sort last whatever the direction.
const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
const SORT_KEYS = {
  acc: (r) => r.a,
  name: (r) => r.n,
  type: (r) => (r.ty === "YES" ? "1" : "0"),
  genome: (r) => (r.nc && r.nc.length ? "1" : "0"),
  source: (r) => (r.s && r.s.length && D.meta.sources[r.s[0]] ? D.meta.sources[r.s[0]].label || D.meta.sources[r.s[0]].collection : ""),
  country: (r) => r.c,
  date: (r) => r.d,
};
function sortIds(ids, key, dir) {
  const get = SORT_KEYS[key];
  if (!get) return ids;
  const keyed = ids.map((i) => [String(get(D.recs[i]) || ""), i]);
  keyed.sort((x, y) => {
    if ((x[0] === "") !== (y[0] === "")) return x[0] === "" ? 1 : -1;
    return dir * collator.compare(x[0], y[0]) || x[1] - y[1];
  });
  return keyed.map((k) => k[1]);
}

function passes(r, f) {
  if (r.g === 1 && !f.internal) return false;
  if (f.typeOnly && r.ty !== "YES") return false;
  if (f.genomeOnly && !(r.nc && r.nc.length)) return false;
  if (f.collections && f.collections.length) {
    const cs = r.s.map((i) => sourceCollection[i]);
    if (!cs.some((c) => f.collections.includes(c))) return false;
  }
  return true;
}

function search(q, f) {
  const out = []; const seen = new Set(); const why = new Map();
  const add = (i, w) => { if (!seen.has(i)) { seen.add(i); out.push(i); why.set(i, w); } };
  const qs = q.trim();
  if (qs) {
    const a = parse(qs);
    if (a) {
      if (a.prefix || a.suffix) {
        const i = byAcc.get(canonical(a));
        if (i !== undefined) add(i, "accession");
      } else {
        const sib = (byNum.get(a.number) || []).map((i) => ({ i, p: parse(D.recs[i].a) })).filter((x) => x.p.number === a.number)
          .sort((x, y) => (x.p.prefix === y.p.prefix ? (x.p.suffix < y.p.suffix ? -1 : 1) : x.p.prefix === "" ? -1 : y.p.prefix === "" ? 1 : x.p.prefix < y.p.prefix ? -1 : 1));
        for (const { i, p } of sib) add(i, p.prefix ? "same number, other series" : "accession");
      }
      // legacy / alias hits for the same string (e.g. A-9483 is also an alias of another record)
      for (const i of byAlias.get(canonical(a)) || []) add(i, "alias " + canonical(a).slice(5));
    }
    const ex = qs.toUpperCase().replace(/^([A-Z]+)[\s:_-]+/, "$1 ");
    for (const i of byExtra.get(ex) || byExtra.get(qs.toUpperCase().replace(/[\s:_-]+/, ":")) || []) add(i, "collection id");
    const ak = aliasKey(qs);
    if (ak) for (const i of byAlias.get(ak) || []) add(i, "alias " + ak);
    if (!ak && /^[\w.\-]+$/.test(qs)) for (const i of byAliasId.get(qs.toUpperCase()) || []) add(i, "alias id " + qs);
    // An exact accession or alias hit answers the query; fuzzy text matches only fill in when there is none.
    if (textReady && out.length === 0) {
      for (const h of ms.search(qs)) add(h.id, "name/text");
    }
  } else {
    for (let i = 0; i < D.recs.length; i++) add(i, "");
  }
  return { ids: out.filter((i) => passes(D.recs[i], f)), why };
}

const tsv = (v) => String(v ?? "").replace(/[\t\r\n]+/g, " ");
function exportTsv(ids) {
  const cols = ["accession", "name", "old_names", "taxonomy_synonyms", "aliases", "type_strain", "risk_group", "source", "accession_date", "substrate", "location_detail", "country", "optimum_temp", "media", "collections", "group", "ncbi_genome_accessions"];
  const lines = [
    "# CultureClubDB export. Built " + D.meta.built_utc + ". " + D.meta.acknowledgement,
    "# Source catalogs: " + D.meta.sources.filter((s) => s.public).map((s) => s.file + " sha256:" + s.sha256.slice(0, 12)).join("; "),
    cols.join("\t"),
  ];
  for (const i of ids) {
    const r = D.recs[i];
    const syn = r.t && D.taxa[r.t] ? D.taxa[r.t][1] : [];
    lines.push([r.a, r.n, (r.o || []).join(";"), syn.join(";"), (r.al || []).join(";"), r.ty, r.rg, r.so, r.d, r.su, r.lo, r.c, r.tp, r.me,
      [...new Set(r.s.map((x) => sourceCollection[x]))].join(";"), r.g ? "internal" : "public", (r.nc || []).map((x) => x.g).join(";")].map(tsv).join("\t"));
  }
  return lines.join("\n") + "\n";
}

function detail(acc) {
  const i = byAcc.get(acc);
  if (i === undefined) return null;
  const r = D.recs[i];
  const m = /(\d+)/.exec(r.a);
  if (!isNRRL(r)) return { r, taxon: null, siblings: [], sources: r.s.map((x) => D.meta.sources[x]) };
  const sib = (byNum.get(parseInt(m[1], 10)) || []).filter((j) => j !== i).map((j) => ({ a: D.recs[j].a, n: D.recs[j].n, g: D.recs[j].g }));
  const t = r.t && D.taxa[r.t] ? { id: r.t, name: D.taxa[r.t][0], synonyms: D.taxa[r.t][1] } : null;
  return { r, taxon: t, siblings: sib, sources: r.s.map((x) => D.meta.sources[x]) };
}

onmessage = async (e) => {
  const m = e.data;
  try {
    if (m.type === "init") await init(m.url);
    else if (m.type === "search") {
      const t0 = performance.now();
      const { ids, why } = search(m.q, m.filters);
      const sorted = m.sort ? sortIds(ids, m.sort.key, m.sort.dir) : ids;
      const page = sorted.slice(m.offset || 0, (m.offset || 0) + PAGE).map((i) => ({ r: D.recs[i], why: why.get(i) }));
      postMessage({ type: "results", seq: m.seq, total: ids.length, offset: m.offset || 0, page, textReady, ms: performance.now() - t0,
                    internalHidden: !m.filters.internal ? search(m.q, { ...m.filters, internal: true }).ids.length - ids.length : 0,
                    typeHidden: m.filters.typeOnly ? search(m.q, { ...m.filters, typeOnly: false }).ids.length - ids.length : 0 });
    } else if (m.type === "export") {
      postMessage({ type: "export", text: exportTsv(search(m.q, m.filters).ids) });
    } else if (m.type === "detail") {
      postMessage({ type: "detail", seq: m.seq, data: detail(m.acc) });
    }
  } catch (err) {
    postMessage({ type: "error", message: String(err && err.stack || err) });
  }
};
