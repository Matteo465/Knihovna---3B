"""Vyhledávání knih a obrázků přes Open Library API."""
import json, urllib.parse, urllib.request
from pathlib import Path

def search_open_library(query, limit=15):
    query=query.strip()
    if not query: return []
    fields="title,author_name,author_key,cover_i,first_publish_year,isbn,subject"
    url="https://openlibrary.org/search.json?"+urllib.parse.urlencode({"q":query,"limit":limit,"fields":fields})
    req=urllib.request.Request(url,headers={"User-Agent":"SMART-LIBRARY-school-project/1.0"})
    with urllib.request.urlopen(req,timeout=12) as response:
        payload=json.loads(response.read().decode("utf-8"))
    results=[]
    for doc in payload.get("docs",[]):
        authors=doc.get("author_name") or ["Neznámý autor"]
        author_keys=doc.get("author_key") or []
        cover_id=doc.get("cover_i")
        author_key=author_keys[0] if author_keys else ""
        cover=f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg" if cover_id else ""
        author_photo=f"https://covers.openlibrary.org/a/olid/{author_key}-M.jpg" if author_key else ""
        results.append({
            "title":doc.get("title") or "Bez názvu",
            "author_name":authors[0],
            "author_key":author_key,
            "genre":(doc.get("subject") or [""])[0],
            "year":doc.get("first_publish_year",""),
            "isbn":(doc.get("isbn") or [""])[0],
            "description":"",
            "cover_url":cover,
            "author_photo_url":author_photo,
        })
    return results

def download_image(url, folder):
    if not url: return ""
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    name=urllib.parse.urlparse(url).path.split("/")[-1].replace("-L","").replace("-M","")
    safe="".join(c for c in name if c.isalnum() or c in "._-") or "image"
    target=folder/safe
    if target.exists(): return str(target)
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"SMART-LIBRARY-school-project/1.0"})
        with urllib.request.urlopen(req,timeout=10) as response:
            data=response.read()
        if len(data)>8_000_000: return ""
        target.write_bytes(data)
        return str(target)
    except Exception:
        return ""
