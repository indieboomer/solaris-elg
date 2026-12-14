"""Archive access with a query cache, SHA-256 deduplication and a full request manifest.

Every response is written once (atomically) to /data/raw/<source>/<sha256>.<ext> and made
read-only; the request (URL, query, UTC time, release, size, checksum, record count) is logged
in the ``archive_requests`` table. A repeated identical request is served from the cache, so
analyses can be repeated offline. HTTP layer adapted from SOLARIS ingestion/kepler (rev 761754f):
retries with backoff, 404 is not retried, HTML error pages are rejected.
"""
from __future__ import annotations

import hashlib
import json
import os
import ssl
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config, db

USER_AGENT = f"SOLARIS-ELG-research-client/{config.VERSION} (public-archive access)"


class ArchiveError(RuntimeError):
    pass


class QueryError(ArchiveError):
    """The archive rejected the query itself (not retried)."""


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def http(url: str, data: dict | None = None, timeout: float = 300, tries: int = 4,
         wait: float = 3.0) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if data and "__files__" in data:   # TAP upload: multipart/form-data with VOTable files
        body, ctype = _multipart(data)
        headers["Content-Type"] = ctype
    else:
        body = urllib.parse.urlencode(data).encode() if data else None
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
                raw = r.read()
            head = raw[:400].lstrip().lower()
            if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
                title = raw.split(b"<title>")[1].split(b"</title>")[0].decode(errors="replace") \
                    if b"<title>" in raw else "HTML page"
                raise ArchiveError(f"archive returned an HTML page instead of data: {title.strip()}")
            if b'QUERY_STATUS" value="ERROR"' in raw[:4000]:
                msg = raw.split(b'value="ERROR">')[1].split(b"</INFO>")[0].decode(errors="replace").strip()
                raise QueryError(f"archive rejected the query: {msg[:300]}")
            return raw
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 404):
                raise ArchiveError(f"HTTP {exc.code} for {url}") from exc
            last = exc
        except QueryError:
            raise
        except ArchiveError as exc:
            last = exc
        except Exception as exc:  # network hiccup: back off and retry
            last = exc
        if attempt < tries - 1:
            time.sleep(min(wait * 2 ** attempt, 60))
    raise ArchiveError(f"request failed after {tries} attempts: {url} ({last})")


def _multipart(data: dict) -> tuple[bytes, str]:
    b = "elg" + hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:24]
    crlf = "\r\n"
    out = b""
    for k, v in data.items():
        if k != "__files__":
            out += (f"--{b}{crlf}Content-Disposition: form-data; name=\"{k}\"{crlf}{crlf}{v}{crlf}").encode()
    for name, text in data["__files__"].items():
        out += (f"--{b}{crlf}Content-Disposition: form-data; name=\"{name}\"; filename=\"{name}.xml\"{crlf}"
                f"Content-Type: application/x-votable+xml{crlf}{crlf}").encode() + text.encode() + crlf.encode()
    return out + f"--{b}--{crlf}".encode(), f"multipart/form-data; boundary={b}"


def request_key(url: str, data: dict | None) -> str:
    return hashlib.sha256(json.dumps({"url": url, "data": data}, sort_keys=True).encode()).hexdigest()


def _write_readonly(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_bytes(raw)
    os.replace(tmp, path)
    os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


def write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(obj, indent=1, default=str, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def fetch(source: str, url: str, data: dict | None = None, *, target: str | None = None,
          release: str | None = None, ext: str = "csv", count=None, refresh: bool = False,
          timeout: float = 300) -> dict:
    """Fetch (or reuse) one archive response. Returns the manifest entry incl. ``path``.

    ``count(raw) -> int`` gives the number of records, stored in the manifest.
    """
    key = request_key(url, data)
    idx = config.CACHE_DIR / f"{key}.json"
    if idx.exists() and not refresh:
        entry = json.loads(idx.read_text())
        if Path(entry["path"]).exists():
            _log_request(entry, from_cache=True)
            return entry
    try:
        raw = http(url, data, timeout=timeout)
    except ArchiveError as exc:
        _log_request({"target": target, "source": source, "release": release, "url": url,
                      "query": (data or {}).get("QUERY") or (data or {}).get("query"),
                      "retrieved_utc": _utc(), "status": "error", "error": str(exc)})
        raise
    sha = hashlib.sha256(raw).hexdigest()
    path = config.RAW_DIR / source / f"{sha}.{ext}"
    _write_readonly(path, raw)
    entry = {"target": target, "source": source, "release": release, "url": url,
             "query": (data or {}).get("QUERY") or (data or {}).get("query"),
             "request": data, "retrieved_utc": _utc(), "sha256": sha, "bytes": len(raw),
             "n_records": count(raw) if count else None, "path": str(path), "status": "ok"}
    write_json_atomic(idx, entry)
    _log_request(entry)
    return entry


def _utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _log_request(e: dict, from_cache: bool = False) -> None:
    with db.conn() as c:
        c.execute("INSERT INTO archive_requests(target, source, release, url, query, retrieved_utc, sha256, bytes,"
                  " n_records, raw_path, status, error, from_cache) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (e.get("target"), e.get("source"), e.get("release"), e.get("url"), e.get("query"),
                   e.get("retrieved_utc"), e.get("sha256"), e.get("bytes"), e.get("n_records"), e.get("path"),
                   e.get("status", "ok"), e.get("error"), int(from_cache)))


def verify(entry: dict) -> bool:
    """Checksum of a stored raw file still matches its manifest entry."""
    p = Path(entry["path"])
    return p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == entry["sha256"]


def csv_rows(raw: bytes) -> int:
    lines = [l for l in raw.decode(errors="replace").splitlines() if l.strip()]
    return max(0, len(lines) - 1)
