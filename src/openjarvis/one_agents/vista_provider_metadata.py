"""Bound metadata from the selected Pexels page, never search-result recommendations."""
import hashlib
import urllib.request
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

class MetadataParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag == "meta" and (a.get("name", "").lower() in {"description", "keywords"}
                             or a.get("property", "").lower() in {"og:title", "og:description"}):
            self.parts.append(a.get("content", ""))

def text(raw):
    p=MetadataParser();p.feed(raw);return " ".join(p.parts)

def fetch(video, directory):
    url=video["url"]; u=urllib.parse.urlparse(url)
    if u.scheme != "https" or u.hostname not in {"www.pexels.com", "pexels.com"} or not u.path.rstrip("/").endswith(str(video["id"])):
        raise ValueError("Pexels page does not match selected video")
    path=Path(directory)/f"{video['id']}-page.html";path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; ONE-VISTA/1.0)"})
        with urllib.request.urlopen(req,timeout=30) as response:
            if urllib.parse.urlparse(response.url).hostname not in {"www.pexels.com", "pexels.com"}:raise ValueError("Unexpected Pexels redirect")
            raw=response.read()
        path.write_bytes(raw)
    raw=path.read_bytes()
    return {"url":url,"path":str(path),"sha256":hashlib.sha256(raw).hexdigest(),"text":text(raw.decode("utf-8"))}

def verified_text(receipt):
    m=receipt.get("provider_metadata")
    if not m:return ""
    if receipt.get("provider") != "pexels" or m["url"] != receipt.get("source_page"):
        raise ValueError("Provider page binding mismatch")
    raw=Path(m["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=m["sha256"]:raise ValueError("Provider page hash mismatch")
    parsed=text(raw.decode("utf-8"))
    if parsed!=m["text"]:raise ValueError("Provider metadata text mismatch")
    return parsed
