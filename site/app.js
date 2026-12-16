// CultureClubDB page: talks to worker.js (data + search). Plain script, no bundler.
(function () {
  "use strict";
  var NRRLID = window.NRRLID;
  var $ = function (id) { return document.getElementById(id); };
  var worker = new Worker("worker.js?v=dev");
  var rendered = 0;
  function markRendered() { document.documentElement.dataset.rendered = String(++rendered); }   // lets tests wait for a render
  var seq = 0, meta = null, ready = false, state = { q: "", off: 0 };
  var DATA_URL = "data/site.json";

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  var COLS = ["fungi", "prokaryote", "patent"];       // collection filters; other collections are appended from the data
  function isNRRL(r) { return r.a.indexOf("NRRL:") === 0; }
  function label(r) { return r.a.replace(":", " "); }
  function slugOf(r) { return encodeURIComponent(isNRRL(r) ? NRRLID.toSlug(r.a) : r.a); }
  function srcFor(r) { return meta && r.s.length ? meta.sources[r.s[0]] : null; }
  function addCollectionFilters(sources) {
    sources.forEach(function (s) {
      if (!s.public || COLS.indexOf(s.collection) >= 0 || s.collection === "internal") return;
      COLS.push(s.collection);
      var l = document.createElement("label");
      l.innerHTML = '<input type="checkbox" id="f-' + esc(s.collection) + '" checked> ' + esc(s.label);
      $("collections-group").appendChild(l);
      updateSourceSummary();
      $("f-" + s.collection).addEventListener("change", function () { updateSourceSummary(); state.off = 0; runSearch(); });
    });
  }
  function updateSourceSummary() {
    var boxes = document.querySelectorAll("#collections-group input[type=checkbox]");
    var on = Array.prototype.filter.call(boxes, function (b) { return b.checked; }).length;
    $("source-summary").textContent = on === boxes.length ? "(all)" : "(" + on + " of " + boxes.length + ")";
  }
  function filters() {
    var cols = [];
    COLS.forEach(function (c) { if ($("f-" + c).checked) cols.push(c); });
    var all = cols.length === COLS.length;
    return { internal: $("f-internal").checked, typeOnly: $("f-type").checked, genomeOnly: $("f-genome").checked, collections: all ? [] : (cols.length ? cols : ["none"]) };
  }
  function readHash() {
    var h = location.hash.replace(/^#/, "");
    var m = /^\/strain\/(.+)$/.exec(h);
    if (m) return { view: "strain", slug: decodeURIComponent(m[1]) };
    var qs = new URLSearchParams(h.replace(/^\/?\??/, ""));
    return { view: "search", q: qs.get("q") || "", off: parseInt(qs.get("o") || "0", 10) || 0, internal: qs.get("int") === "1", type: qs.get("type") === "1", genome: qs.get("gen") === "1", cols: qs.get("col") };
  }
  function writeHash() {
    var p = new URLSearchParams();
    if (state.q) p.set("q", state.q);
    if (state.off) p.set("o", state.off);
    var f = filters();
    if (f.internal) p.set("int", "1");
    if (f.typeOnly) p.set("type", "1");
    if (f.genomeOnly) p.set("gen", "1");
    if (f.collections.length) p.set("col", f.collections.join(","));
    var h = "#/?" + p.toString();
    if (location.hash !== h) history.replaceState(null, "", h);
  }
  function applyFromHash(h) {
    $("q").value = h.q; state.q = h.q; state.off = h.off;
    $("f-internal").checked = h.internal; $("f-type").checked = h.type; $("f-genome").checked = h.genome;
    var cols = h.cols ? h.cols.split(",") : COLS;
    COLS.forEach(function (c) { $("f-" + c).checked = cols.indexOf(c) >= 0; });
  }

  var TCOLS = [["acc", "Accession"], ["name", "Name"], ["type", "Type strain"], ["genome", "Genome"], ["source", "Source collection"], ["country", "Country"], ["date", "Accession date"]];
  function sourceLabel(x) {
    var src = meta && meta.sources && meta.sources[x];
    return src ? (src.label || src.collection) : "";
  }
  function rowTr(item) {
    var r = item.r;
    var acc = '<a class="acc" href="#/strain/' + slugOf(r) + '"' + (item.why && item.why !== "name/text" ? ' title="' + esc(item.why) + '"' : "") + ">" + esc(label(r)) + "</a>";
    if (r.g) acc += ' <span class="chip internal">NRRL 2014 internal</span>';
    var src = (r.s || []).map(sourceLabel).filter(Boolean).join(", ");
    return "<tr><td>" + acc + "</td><td>" + esc(r.n || "") + "</td><td>" + (r.ty === "YES" ? "Yes" : "") + "</td><td>" + (r.nc && r.nc.length ? "Yes" : "") + "</td><td>" +
      esc(src) + "</td><td>" + esc(r.c || "") + "</td><td>" + esc(r.d || "") + "</td></tr>";
  }
  function tableHtml(page) {
    var head = TCOLS.map(function (c) {
      var on = state.sort && state.sort.key === c[0];
      var arrow = on ? (state.sort.dir > 0 ? " \u25B2" : " \u25BC") : " \u2195";
      return '<th><button class="sort" data-k="' + c[0] + '" aria-sort="' + (on ? (state.sort.dir > 0 ? "ascending" : "descending") : "none") + '">' + c[1] + arrow + "</button></th>";
    }).join("");
    return '<div class="tablewrap"><table class="results"><thead><tr>' + head + "</tr></thead><tbody>" + page.map(rowTr).join("") + "</tbody></table></div>";
  }

  function runSearch() {
    if (!ready && !meta) return;
    writeHash();
    worker.postMessage({ type: "search", seq: ++seq, q: state.q, offset: state.off, filters: filters(), sort: state.sort });
  }

  function showResults(m) {
    if (m.seq !== seq) return;
    var s = m.total.toLocaleString() + " result" + (m.total === 1 ? "" : "s") + (state.q ? ' for "' + state.q + '"' : "") + " (" + m.ms.toFixed(0) + " ms)";
    if (!m.textReady) s += " · name search still indexing; showing number/alias matches only";
    $("status").textContent = s;
    var html = "";
    if (m.internalHidden > 0) html += '<div class="notice">' + m.internalHidden.toLocaleString() + " more match" + (m.internalHidden === 1 ? "" : "es") + " in the NRRL 2014 internal records (hidden). <button class=\"link\" id=\"show-int\">Include them</button></div>";
    if (m.typeHidden > 0) html += '<div class="notice">"Type strains only" is on and hides ' + m.typeHidden.toLocaleString() + " other match" + (m.typeHidden === 1 ? "" : "es") + ' (some collections do not flag type strains). <button class="link" id="show-all-types">Show all</button></div>';
    if (m.page.length) html += tableHtml(m.page);
    var pages = "";
    if (m.total > 50) {
      pages = '<div id="pager">' + (m.offset > 0 ? '<button id="prev">Previous</button>' : "") +
        "<span>" + (m.offset + 1) + "–" + Math.min(m.offset + 50, m.total) + " of " + m.total.toLocaleString() + "</span>" +
        (m.offset + 50 < m.total ? '<button id="next">Next</button>' : "") + ' <button id="export" class="link">Download all results (TSV)</button></div>';
    } else if (m.total > 0) {
      pages = '<div id="pager"><button id="export" class="link">Download results (TSV)</button></div>';
    }
    if (!m.total && state.q) html += '<p>No matches. Try a bare number (1234), another collection number (ATCC 22738), or part of a name.</p>';
    $("view").innerHTML = html + pages;
    var b;
    Array.prototype.forEach.call(document.querySelectorAll("#view button.sort"), function (btn) {
      btn.onclick = function () {
        var k = btn.getAttribute("data-k");
        state.sort = state.sort && state.sort.key === k ? { key: k, dir: -state.sort.dir } : { key: k, dir: 1 };
        state.off = 0; runSearch();
      };
    });
    if ((b = $("show-all-types"))) b.onclick = function () { $("f-type").checked = false; state.off = 0; runSearch(); };
    if ((b = $("show-int"))) b.onclick = function () { $("f-internal").checked = true; state.off = 0; runSearch(); };
    if ((b = $("prev"))) b.onclick = function () { state.off = Math.max(0, state.off - 50); runSearch(); window.scrollTo(0, 0); };
    if ((b = $("next"))) b.onclick = function () { state.off += 50; runSearch(); window.scrollTo(0, 0); };
    if ((b = $("export"))) b.onclick = function () { worker.postMessage({ type: "export", q: state.q, filters: filters() }); };
    markRendered();
  }

  function showDetail(m) {
    if (m.seq !== seq) return;
    var d = m.data;
    if (!d) { $("status").textContent = "Not found"; $("view").innerHTML = '<p>No such strain. <a href="#/">Back to search</a></p>'; markRendered(); return; }
    var r = d.r;
    $("status").textContent = "";
    if (!isNRRL(r)) return showExtraDetail(r, d);
    var rows = [["NRRL number", esc(r.a.replace("NRRL:", "NRRL ")) + (r.ar ? " <small>(written in the catalog as " + esc(r.ar) + ")</small>" : "")], ["Current name", '<span class="name">' + esc(r.n) + "</span>"]];
    if (r.o && r.o.length) rows.push(["Former / other names", esc(r.o.join("; "))]);
    if (d.taxon) {
      var syn = d.taxon.synonyms.filter(function (x) { return x.toLowerCase() !== r.n.toLowerCase(); });
      rows.push(["NCBI taxon", '<a href="https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=' + esc(d.taxon.id) + '">' + esc(d.taxon.name) + " (taxid " + esc(d.taxon.id) + ")</a>"]);
      if (syn.length) rows.push(["Taxonomic synonyms", esc(syn.join("; "))]);
    }
    ncbiRows(r).forEach(function (p) { rows.push(p); });
    [["Type strain", r.ty], ["Risk group", r.rg], ["Source / depositor", r.so], ["Accession date", r.d], ["Substrate", r.su], ["Location", r.lo], ["Country", r.cr && r.cr !== r.c ? r.c + " (catalog: " + r.cr + ")" : r.c], ["Optimum temp (°C)", r.tp && r.tp !== "0" ? r.tp : ""], ["Media", r.me], ["Products", r.pr], ["2014 status", r.st && r.st.join(", ")]]
      .forEach(function (p) { if (p[1]) rows.push([p[0], esc(p[1])]); });
    if (r.al && r.al.length) rows.push(["Other collection numbers", esc(r.al.map(function (a) { return a.replace(":", " "); }).join(", "))]);
    if (r.au && r.au.length) rows.push(["Other designations", esc(r.au.join("; "))]);
    var term = encodeURIComponent('"' + r.a.replace("NRRL:", "NRRL ") + '"');
    var links = '<ul class="plain"><li><a href="https://www.ncbi.nlm.nih.gov/biosample/?term=' + term + '">NCBI BioSample</a></li>' +
      '<li><a href="https://www.ncbi.nlm.nih.gov/nuccore/?term=' + term + '">NCBI nucleotide records</a></li>' +
      '<li><a href="https://www.ncbi.nlm.nih.gov/assembly/?term=' + term + '">NCBI genome assemblies</a></li></ul>';
    var sib = d.siblings.length ? "<h2>Other strains with the same number</h2><ul class=\"plain\">" + d.siblings.map(function (s) { return '<li><a href="#/strain/' + encodeURIComponent(NRRLID.toSlug(s.a)) + '">' + esc(s.a.replace("NRRL:", "NRRL ")) + "</a> " + esc(s.n) + (s.g ? ' <span class="chip internal">2014 internal</span>' : "") + "</li>"; }).join("") + "</ul>" : "";
    var srcs = d.sources.map(function (s) { return esc(s.file) + (s.public ? "" : ' <span class="chip internal">internal</span>'); }).join("; ");
    $("view").innerHTML = '<p><a href="#/">&larr; Back to search</a></p><h2>' + esc(r.a.replace("NRRL:", "NRRL ")) + (r.g ? ' <span class="chip internal">NRRL 2014 internal</span>' : "") + "</h2>" +
      '<dl class="detail">' + rows.map(function (x) { return "<dt>" + x[0] + "</dt><dd>" + x[1] + "</dd>"; }).join("") + "</dl>" +
      "<h2>Look up elsewhere</h2>" + links + sib + "<h2>Sources</h2><p>" + srcs + "</p>";
    window.scrollTo(0, 0);
    markRendered();
  }

  // NCBI links for a strain: genome assemblies and BioSamples matched by strain name (fields nc and pb in site.json).
  function ncbiRows(r) {
    var out = [];
    if (r.nc && r.nc.length) {
      out.push(["NCBI genome (matched by strain name)", '<ul class="plain">' + r.nc.map(function (g) {
        return '<li><a href="https://www.ncbi.nlm.nih.gov/datasets/genome/' + encodeURIComponent(g.g) + '/">' + esc(g.g) + "</a> " + esc(g.l || "") + (g.o ? " &middot; " + esc(g.o) : "") +
          (g.b ? ' &middot; <a href="https://www.ncbi.nlm.nih.gov/biosample/' + encodeURIComponent(g.b) + '">' + esc(g.b) + "</a>" : "") + "</li>";
      }).join("") + "</ul>"]);
    }
    if (r.sr && r.sr.length) {
      out.push(["SRA runs (PopSeq)", '<ul class="plain">' + r.sr.map(function (x) {
        return '<li><a href="https://www.ncbi.nlm.nih.gov/sra/' + encodeURIComponent(x) + '">' + esc(x) + "</a></li>";
      }).join("") + "</ul>"]);
    }
    if (r.pb && r.pb.length && !(r.sr && r.sr.length)) {
      // No SRA run in PopSeq: link the BioSample's nucleotide records instead.
      out.push(["Nucleotide records (BioSample)", r.pb.map(function (b) {
        return '<a href="https://www.ncbi.nlm.nih.gov/nuccore/?term=' + encodeURIComponent(b) + '">' + esc(b) + "</a>";
      }).join("; ")]);
    }
    if (r.pb && r.pb.length) {
      out.push(["Sequenced BioSample (PopSeq, matched by strain name)", '<ul class="plain">' + r.pb.map(function (b) {
        return '<li><a href="https://www.ncbi.nlm.nih.gov/biosample/' + encodeURIComponent(b) + '">' + esc(b) + "</a></li>";
      }).join("") + "</ul>"]);
    }
    return out;
  }

  function showExtraDetail(r, d) {
    var src = d.sources[0] || {};
    var id = r.a.slice(r.a.indexOf(":") + 1);
    var url = (src.link || "").replace("{id}", encodeURIComponent(id)).replace("{rid}", encodeURIComponent(r.ri || id));
    var rows = [["Strain", esc(label(r))], ["Name as listed", '<span class="name">' + esc(r.n) + "</span>"]];
    if (r.gp && !(r.x || []).some(function (p) { return p[1] === r.gp; })) rows.push(["Category", esc(r.gp)]);
    (r.x || []).forEach(function (p) { rows.push([esc(p[0]), esc(p[1])]); });
    ncbiRows(r).forEach(function (p) { rows.push(p); });
    rows.push(["Collection", esc(src.label || "")]);
    var term = encodeURIComponent('"' + label(r) + '"');
    var links = '<ul class="plain">' + (/^https?:\/\//.test(url) ? '<li><a href="' + esc(url) + '">View this strain at ' + esc(src.label || "the collection") + "</a></li>" : "") +
      '<li><a href="https://www.ncbi.nlm.nih.gov/biosample/?term=' + term + '">NCBI BioSample</a></li>' +
      '<li><a href="https://www.ncbi.nlm.nih.gov/nuccore/?term=' + term + '">NCBI nucleotide records</a></li></ul>';
    $("view").innerHTML = '<p><a href="#/">&larr; Back to search</a></p><h2>' + esc(label(r)) + "</h2>" +
      '<dl class="detail">' + rows.map(function (x) { return "<dt>" + x[0] + "</dt><dd>" + x[1] + "</dd>"; }).join("") + "</dl>" +
      "<h2>Look up elsewhere</h2>" + links + "<h2>Source</h2><p>" + esc(src.file || "") + (src.home ? ' (<a href="' + esc(src.home) + '">' + esc(src.home) + "</a>)" : "") + "</p>";
    window.scrollTo(0, 0);
    markRendered();
  }

  worker.onmessage = function (e) {
    var m = e.data;
    if (m.type === "exact-ready") {
      meta = m.meta; ready = true;
      addCollectionFilters(meta.sources);
      var more = meta.sources.filter(function (x) { return x.public && x.home; });
      if (more.length) $("more-sources").innerHTML = "Also lists strains from: " + more.map(function (x) { return '<a href="' + esc(x.home) + '">' + esc(x.label) + "</a>"; }).join("; ") + ".";
      $("ack").textContent = meta.acknowledgement;
      $("release").textContent = "Built " + meta.built_utc.slice(0, 10) + " · " + meta.records.toLocaleString() + " strains" + (meta.taxonomy.mtime_utc ? " · NCBI Taxonomy " + meta.taxonomy.mtime_utc : "");
      if (!meta.exclude_nonpublic && meta.by_group.internal) { $("internal-label").hidden = false; }
      window.__timings = m.timings;
      route();
    } else if (m.type === "ready") {
      window.__timings = Object.assign(window.__timings || {}, m.timings); window.__textReady = true;
      document.documentElement.dataset.timings = JSON.stringify(window.__timings);   // read by the browser harness
      if (readHash().view === "search") runSearch();
    } else if (m.type === "results") showResults(m);
    else if (m.type === "detail") showDetail(m);
    else if (m.type === "export") {
      var blob = new Blob([m.text], { type: "text/tab-separated-values" });
      var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "cultureclubdb_results.tsv"; a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 5000);
    } else if (m.type === "error") { $("status").textContent = "Error: " + m.message.split("\n")[0]; console.error(m.message); }
  };
  worker.onerror = function (e) { $("status").textContent = "Could not start the search worker (serve the folder over http, not file://)."; };

  function route() {
    var h = readHash();
    if (h.view === "strain") {
      var canon = NRRLID.fromSlug(h.slug) || (h.slug.indexOf(":") > 0 ? h.slug : "");   // "CODE:ID" for other collections
      worker.postMessage({ type: "detail", seq: ++seq, acc: canon });
    } else { applyFromHash(h); runSearch(); }
  }
  window.addEventListener("hashchange", function () { if (ready) route(); });
  $("searchform").addEventListener("submit", function (ev) { ev.preventDefault(); state.q = $("q").value; state.off = 0; runSearch(); });
  ["f-fungi", "f-prokaryote", "f-patent"].forEach(function (id) { $(id).addEventListener("change", function () { updateSourceSummary(); state.off = 0; runSearch(); }); });
  ["f-type", "f-genome", "f-internal"].forEach(function (id) { $(id).addEventListener("change", function () { state.off = 0; runSearch(); }); });
  updateSourceSummary();
  var t; $("q").addEventListener("input", function () { clearTimeout(t); t = setTimeout(function () { state.q = $("q").value; state.off = 0; runSearch(); }, 150); });
  worker.postMessage({ type: "init", url: DATA_URL });
})();
