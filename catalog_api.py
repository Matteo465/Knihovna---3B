"""Bounded, HTTPS-only Open Library search and image downloads."""
from __future__ import annotations

import json
import os
import tempfile
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

USER_AGENT = "SMART-LIBRARY/1.0 (desktop catalog client)"
MAX_IMAGE_BYTES = 8_000_000
MAX_SEARCH_BYTES = 5_000_000


class ImageRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, message, headers, newurl):
        parsed = urllib.parse.urlparse(newurl)
        trusted = parsed.hostname == "covers.openlibrary.org" or parsed.hostname == "archive.org" or bool(parsed.hostname and parsed.hostname.endswith(".archive.org"))
        if parsed.scheme != "https" or not trusted:
            raise urllib.error.HTTPError(newurl, code, "Redirect to an untrusted image host blocked", headers, fp)
        return super().redirect_request(req, fp, code, message, headers, newurl)


def search_open_library(query: str, limit: int = 15) -> list[dict]:
    query = query.strip()
    if not query:
        return []
    limit = max(1, min(int(limit), 100))
    fields = "title,author_name,author_key,cover_i,first_publish_year,isbn,subject,first_sentence"
    url = "https://openlibrary.org/search.json?" + urllib.parse.urlencode(
        {"q": query, "limit": limit, "fields": fields})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=12) as response:
        data = response.read(MAX_SEARCH_BYTES + 1)
    if len(data) > MAX_SEARCH_BYTES:
        raise ValueError("Odpověď katalogu je příliš velká.")
    payload = json.loads(data.decode("utf-8"))
    results = []
    for doc in payload.get("docs", []):
        authors = doc.get("author_name") or ["Neznámý autor"]
        keys = doc.get("author_key") or []
        cover_id = doc.get("cover_i")
        author_key = keys[0] if keys else ""
        results.append({
            "title": doc.get("title") or "Bez názvu",
            "author_name": authors[0],
            "author_key": author_key,
            "genre": (doc.get("subject") or [""])[0],
            "year": doc.get("first_publish_year", ""),
            "isbn": (doc.get("isbn") or [""])[0],
            "description": (doc.get("first_sentence") or [""])[0] if isinstance(doc.get("first_sentence") or [""], list) else str(doc.get("first_sentence") or ""),
            "cover_url": f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if cover_id else "",
            "author_photo_url": f"https://covers.openlibrary.org/a/olid/{urllib.parse.quote(author_key, safe='')}-M.jpg" if author_key else "",
        })
    return results


def download_image(url: str, folder: str | Path) -> str:
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in {"covers.openlibrary.org", "openlibrary.org"}:
        raise ValueError("Obrázky lze stahovat pouze ze zabezpečeného serveru Open Library.")
    name = parsed.path.rsplit("/", 1)[-1].replace("-L", "").replace("-M", "")
    safe = "".join(c for c in name if c.isalnum() or c in "._-") or "image.jpg"
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / safe
    if target.exists() and target.stat().st_size <= MAX_IMAGE_BYTES:
        return str(target)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    fd, temp_path = tempfile.mkstemp(prefix=".download-", dir=folder)
    total = 0
    try:
        opener = urllib.request.build_opener(ImageRedirectHandler())
        with os.fdopen(fd, "wb") as output, opener.open(req, timeout=10) as response:
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_IMAGE_BYTES:
                raise ValueError("Obrázek překračuje limit 8 MB.")
            while True:
                chunk = response.read(min(64 * 1024, MAX_IMAGE_BYTES + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_IMAGE_BYTES:
                    raise ValueError("Obrázek překračuje limit 8 MB.")
                output.write(chunk)
        if total == 0:
            return ""
        with open(temp_path, "rb") as image:
            signature = image.read(12)
        if not (signature.startswith(b"\xff\xd8\xff") or signature.startswith(b"\x89PNG\r\n\x1a\n")
                or signature.startswith((b"GIF87a", b"GIF89a")) or signature[0:4] == b"RIFF" and signature[8:12] == b"WEBP"):
            raise ValueError("Stažený soubor nemá podporovaný formát obrázku.")
        os.replace(temp_path, target)
        return str(target)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
