// NRRL accession normalizer, one source for the page, the worker and the tests (classic script, no module syntax).
// Must give the same answers as src/cultureclubdb/accession.py (tests/vectors/nrrl_ids.tsv).
(function (root) {
  var PREFIXES = new Set(["A", "Y", "YB", "B", "HD", "NRS", "ISP", "BD", "F", "WC", "S", "L"]);
  var RX = /^(?:([A-Z]{1,3})[\s-]*)?(\d+)([A-Z0-9()\-]*(?: [A-Z][A-Z0-9]*)*)$/;

  function clean(raw) {
    var s = String(raw).normalize("NFKC").replace(/[–—−]/g, "-").replace(/\s+/g, " ").trim().toUpperCase();
    return s.replace(/^NRRL[\s:_-]*/, "");
  }
  /** {prefix, number, suffix} or null. A prefix outside PREFIXES is a failure (closed set). */
  function parse(raw) {
    var m = RX.exec(clean(raw));
    if (!m || (m[1] && !PREFIXES.has(m[1]))) return null;
    return { prefix: m[1] || "", number: parseInt(m[2], 10), suffix: (m[3] || "").replace(/ /g, "") };
  }
  function canonical(a) { return "NRRL:" + (a.prefix ? a.prefix + "-" : "") + a.number + a.suffix; }
  function normalize(raw) {
    var a = parse(raw);
    if (!a) throw new Error("unparseable NRRL accession: " + JSON.stringify(raw));
    return canonical(a);
  }
  /** URL form `NRRL-Y-1234` <-> canonical `NRRL:Y-1234`. */
  function toSlug(canon) { return canon.replace(":", "-"); }
  function fromSlug(slug) { var a = parse(slug); return a ? canonical(a) : null; }

  var api = { PREFIXES: PREFIXES, clean: clean, parse: parse, canonical: canonical, normalize: normalize, toSlug: toSlug, fromSlug: fromSlug };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.NRRLID = api;
})(typeof self !== "undefined" ? self : globalThis);
