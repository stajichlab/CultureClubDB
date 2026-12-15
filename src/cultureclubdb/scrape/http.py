"""A polite, cache-first fetcher: identifies itself, honours robots.txt, waits between requests, and stops at a block.

It never works around a block. A 403/429/503 or a Cloudflare challenge raises `Blocked`; the right response is to ask the
site's owner for an export, not to impersonate a browser.
"""
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

USER_AGENT = "CultureClubDB-research/0.1 (+https://github.com/stajichlab/CultureClubDB)"


class Blocked(RuntimeError):
    """The site refuses automated access (HTTP 403/429/503, a bot challenge, or robots.txt)."""


class PoliteFetcher:
    def __init__(self, cache_dir, delay=1.5, user_agent=USER_AGENT, opener=None, post_opener=None):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.delay, self.ua = delay, user_agent
        self._open = opener or self._urlopen
        self._post_open = post_opener or self._urlpost
        self._last = 0.0
        self._robots = {}
        self.requests = 0

    def _urlopen(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": self.ua})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read() or b""

    def _urlpost(self, url, form):
        body = urllib.parse.urlencode(form, doseq=True).encode()
        req = urllib.request.Request(url, data=body, headers={"User-Agent": self.ua, "X-Requested-With": "XMLHttpRequest",
                                                               "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read() or b""

    def _allowed(self, url):
        host = "{0.scheme}://{0.netloc}".format(urlsplit(url))
        if host not in self._robots:
            rp = RobotFileParser()
            status, _, body = self._wait_get(host + "/robots.txt")
            if status == 200:
                rp.parse(body.decode("utf-8", "replace").splitlines())
            else:
                rp.parse([])          # no robots.txt: nothing disallowed
            self._robots[host] = rp
        return self._robots[host].can_fetch(self.ua, url)

    def _wait_get(self, url):
        gap = self.delay - (time.monotonic() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.monotonic()
        self.requests += 1
        return self._open(url)

    def get(self, url, refresh=False):
        """Return the page text, from the cache when present."""
        f = self.cache / (hashlib.sha1(url.encode()).hexdigest() + ".html")
        if f.exists() and not refresh:
            return f.read_text(encoding="utf-8", errors="replace")
        if not self._allowed(url):
            raise Blocked(f"robots.txt disallows {url}")
        status, headers, body = self._wait_get(url)
        low = {k.lower(): v for k, v in headers.items()}
        if status in (403, 429, 503) or "cf-mitigated" in low:
            raise Blocked(f"{url} -> HTTP {status}{' (bot challenge)' if 'cf-mitigated' in low else ''}. The site refuses automated access; "
                          "stopping. Ask the site owner for an export instead.")
        if status != 200:
            raise RuntimeError(f"{url} -> HTTP {status}")
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            text = body.decode("latin-1")
        f.write_text(text, encoding="utf-8")
        return text

    def post_text(self, url, form, refresh=False, suffix=".html"):
        """POST a form the way a site's own page does and return the response text. Cached by URL and form; a block raises Blocked."""
        key = hashlib.sha1((url + "\n" + json.dumps(form, sort_keys=True)).encode()).hexdigest()
        f = self.cache / (key + suffix)
        if f.exists() and not refresh:
            return f.read_text(encoding="utf-8")
        if not self._allowed(url):
            raise Blocked(f"robots.txt disallows {url}")
        status, headers, body = self._wait_post(url, form)
        low = {k.lower(): v for k, v in headers.items()}
        if status in (403, 429, 503) or "cf-mitigated" in low:
            raise Blocked(f"{url} -> HTTP {status}{' (bot challenge)' if 'cf-mitigated' in low else ''}. The site refuses automated access; "
                          "stopping. Ask the site owner for an export instead.")
        if status != 200:
            raise RuntimeError(f"{url} -> HTTP {status}")
        text = body.decode("utf-8", "replace")
        f.write_text(text, encoding="utf-8")
        return text

    def post_json(self, url, form, refresh=False):
        """POST a form (as the site's own search box does) and return the decoded JSON. Cached by URL and form."""
        text = self.post_text(url, form, refresh=refresh, suffix=".json")
        try:
            return json.loads(text)
        except ValueError as e:
            raise RuntimeError(f"{url} did not return JSON ({e}); the page layout may have changed") from e

    def _wait_post(self, url, form):
        gap = self.delay - (time.monotonic() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.monotonic()
        self.requests += 1
        return self._post_open(url, form)
