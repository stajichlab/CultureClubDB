// Tiny static server for the site, no dependencies. Mimics a real host: gzip Content-Encoding for text types.
//   node tests/browser/serve.mjs --data <site.json> [--port 8765] [--root site] [--no-gzip]
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { fileURLToPath } from "node:url";

const args = Object.fromEntries(process.argv.slice(2).reduce((a, v, i, all) => (v.startsWith("--") ? [...a, [v.slice(2), all[i + 1] && !all[i + 1].startsWith("--") ? all[i + 1] : true]] : a), []));
const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(args.root || path.join(here, "../../site"));
const dataFile = args.data ? path.resolve(args.data) : path.join(root, "data/site.json");
const port = parseInt(args.port || "8765", 10);
const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json", ".txt": "text/plain" };
const cache = new Map();

http.createServer((req, res) => {
  const url = new URL(req.url, "http://x").pathname;
  let file = url === "/data/site.json" ? dataFile
    : url.startsWith("/__tests/") ? path.join(here, path.basename(url))        // timing harness pages, not part of the site
    : path.join(root, url === "/" ? "index.html" : url);
  if (!file.startsWith(root) && file !== dataFile && !file.startsWith(here)) { res.writeHead(403).end(); return; }
  fs.readFile(file, (err, buf) => {
    if (err) { res.writeHead(404).end("not found"); return; }
    const type = types[path.extname(file)] || "application/octet-stream";
    const h = { "Content-Type": type, "Cache-Control": "no-store" };
    if (!args["no-gzip"] && /gzip/.test(req.headers["accept-encoding"] || "") && /text|json|javascript/.test(type)) {
      if (!cache.has(file)) cache.set(file, zlib.gzipSync(buf, { level: 6 }));
      const z = cache.get(file);
      res.writeHead(200, { ...h, "Content-Encoding": "gzip", "Content-Length": z.length }).end(z);
    } else res.writeHead(200, { ...h, "Content-Length": buf.length }).end(buf);
  });
}).listen(port, "127.0.0.1", () => console.log(`serving ${root} (data ${dataFile}) on http://127.0.0.1:${port}/`));
