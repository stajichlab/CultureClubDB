# Search page benchmarks

Real data: `site.json` built 2026-12-02 (46,889 strains, 11.2 MB, 1.37 MB gzipped), served with gzip. Harness: `tests/browser/` (headless
Chromium, one fresh browser per run, cache disabled). Raw run output stays in `bench/001_search_load/` (not committed).

Profiles: **desktop** (no throttle) and **throttled** = Chrome DevTools-style 4x CPU slowdown + 9 Mbit/s down, 150 ms latency.

## Method caveat that matters
Chrome's CPU throttling applies to the page's main thread, **not to dedicated workers** (CDP answers "only supported for pages, not
workers"). The app does its parsing and indexing in a worker, so `run_timing.sh` under `throttled` slows the UI but not the work that
dominates load time. Its text-ready of about 3.3 s is therefore too optimistic. `mainthread_timing.mjs` runs the identical
`site/worker.js` code on the main thread so the throttle reaches it; those are the throttled numbers below.

## Results (3 runs each; range shown)
| Measure | Desktop | Throttled | Plan target (throttled) |
|---|---|---|---|
| Fetch `site.json` (1.37 MB gz) | 35-51 ms (local) | 1.52-1.54 s | n/a |
| Parse JSON | 56-79 ms | 240-255 ms | |
| Build exact-lookup maps | 52-74 ms | 255-308 ms | |
| Exact lookups ready | 0.23 s | **2.16-2.25 s** | under 1 s: **not met** |
| Text index build | 0.89-0.97 s | **3.99-4.21 s** | |
| Text search ready | 1.08-1.77 s | **6.01-6.23 s** | under 3 s: **not met** |
| Search compute, p95 (40 queries) | 16 ms | **69-78 ms** | under 50 ms: **not met** |
| End-to-end query incl. render, p95 (desktop app) | 38-41 ms | n/a | |

Slowest queries are text searches with fuzzy matching (`Fusarium`, a misspelled species). Exact accession and alias lookups are 1-2 ms.
An exact lookup issued while the text index is still building returns in 23-51 ms on desktop, because the index is built in chunks.

## Reading it
- On a desktop the page is fine: results on screen in about 0.3-0.4 s, text search ready in about 1.7 s.
- On a phone-class device with a 9 Mbit/s link, the **network transfer alone (about 1.5 s) already exceeds the 1 s exact-lookup target**, and
  the text index adds about 4 s of CPU. The exact lookups are usable at about 2.2 s while the index builds in the background.
- The text index is the cost to cut: it covers names, old names, taxonomy synonyms and a free-text field (source, substrate, location, media,
  products, aliases). Indexing only names first and the free-text field afterwards, or splitting the data so exact lookup needs a much
  smaller first file, are the candidate fixes. Not done; the targets above are unchanged.

## Status
Deferred by the owner on 2026-12-01: the current text-index design is accepted as is; tuning for phone-class devices is parked until later. The targets above stay as the goal.
