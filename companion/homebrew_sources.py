from __future__ import annotations
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

UA = "MultiGames-Homebrew-Discovery/1.0"

class _Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.items=[]; self._href=None; self._text=[]
    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attrs=dict(attrs); self._href=attrs.get("href"); self._text=[]
    def handle_data(self, data):
        if self._href is not None: self._text.append(data)
    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.items.append((self._href, " ".join(" ".join(self._text).split())))
            self._href=None; self._text=[]

def _get(url: str, limit: int=1_500_000) -> str:
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req,timeout=18) as response:
        if response.status != 200: return ""
        return response.read(limit).decode("utf-8","replace")

def _normalise(base: str, href: str):
    url=urllib.parse.urljoin(base,href)
    p=urllib.parse.urlparse(url)
    if p.scheme != "https" or not p.netloc: return None
    return url.split("#",1)[0]

def _result(source, title, url, console, description=""):
    return {"id":source+":"+url,"name":title[:140],"repo":None,"description":description[:350] or "Abra a página oficial para verificar o projeto e os termos de distribuição.","console":console,"license":"Verificar na página do autor","stars":0,"url":url,"source":source,"installable":False,"install_mode":"official_page","notice":"Descoberta apenas; download/instalação automática não habilitados para esta fonte."}

def search_pdroms(query: str, console: str):
    base="https://pdroms.de/"
    url=base+"?s="+urllib.parse.quote(query or console+" homebrew")
    try: html=_get(url)
    except Exception: return []
    parser=_Links(); parser.feed(html); out=[]
    for href,title in parser.items:
        link=_normalise(base,href)
        if link and urllib.parse.urlparse(link).netloc.lower() in {"pdroms.de","www.pdroms.de"} and title and link.rstrip("/") != base.rstrip("/"):
            if any(x in link.lower() for x in ("/category/","/tag/","?s=")): continue
            out.append(_result("PDRoms",title,link,console))
    return _dedupe(out,8)

def search_itch(query: str, console: str):
    term=(query+" " if query else "")+console+" homebrew"
    base="https://itch.io/"
    url=base+"search?q="+urllib.parse.quote(term)
    try: html=_get(url)
    except Exception: return []
    parser=_Links(); parser.feed(html); out=[]
    for href,title in parser.items:
        link=_normalise(base,href)
        if link and re.search(r"(^|\.)itch\.io$",urllib.parse.urlparse(link).netloc) and title and "/games/" in urllib.parse.urlparse(link).path:
            out.append(_result("itch.io",title,link,console))
    return _dedupe(out,10)

def search_smspower(query: str, console: str):
    base="https://www.smspower.org/"
    url=base+"Search?search="+urllib.parse.quote(query or "homebrew")
    try: html=_get(url)
    except Exception: return []
    parser=_Links(); parser.feed(html); out=[]
    for href,title in parser.items:
        link=_normalise(base,href)
        if link and urllib.parse.urlparse(link).netloc.lower() in {"smspower.org","www.smspower.org"} and title:
            if "search" in link.lower() or "login" in link.lower(): continue
            out.append(_result("SMS Power!",title,link,console))
    return _dedupe(out,8)

def _dedupe(items, limit):
    seen=set(); result=[]
    for item in items:
        key=item["url"].rstrip("/")
        if key not in seen:
            seen.add(key); result.append(item)
        if len(result)>=limit: break
    return result

def search_sources(console: str, query: str):
    # Source adapters return official project pages, never guessed direct download URLs.
    results=[]
    for fn in (search_pdroms,search_itch,search_smspower):
        try: results.extend(fn(query,console))
        except Exception: continue
    return _dedupe(results,24)
