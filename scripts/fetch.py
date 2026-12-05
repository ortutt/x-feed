"""Fetch recent posts for the accounts in config.json and write data/feed.json.

Tries each source in order per account, keeps only the account's own posts
(no replies, retweets optional), and merges with the previous feed.json so
posts are kept even when a source returns only a few items.
"""
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text())
OUT = ROOT / "data" / "feed.json"
UA = "Mozilla/5.0 (compatible; x-feed/1.0; +https://github.com/ortutt/x-feed)"
ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def text_of(el, tag):
    found = el.find(tag)
    return (found.text or "").strip() if found is not None and found.text else ""


def to_iso(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).isoformat()


def clean(desc):
    """HTML description -> (plain text, image urls)."""
    imgs = re.findall(r'<img[^>]+src="([^"]+)"', desc or "", flags=re.I)
    t = re.sub(r"<br\s*/?>", "\n", desc or "", flags=re.I)
    t = re.sub(r"</p>\s*<p[^>]*>", "\n\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t, imgs


def status_id(link):
    m = re.search(r"/status(?:es)?/(\d+)", link or "")
    return m.group(1) if m else None


def parse(raw, handle):
    root = ET.fromstring(raw)
    entries = root.findall("./channel/item") or root.findall(f"{ATOM}entry")
    posts = []
    for e in entries:
        if e.tag == f"{ATOM}entry":
            title = text_of(e, f"{ATOM}title")
            link_el = e.find(f"{ATOM}link")
            link = link_el.get("href", "") if link_el is not None else ""
            desc = text_of(e, f"{ATOM}content") or text_of(e, f"{ATOM}summary")
            date = text_of(e, f"{ATOM}published") or text_of(e, f"{ATOM}updated")
        else:
            title = text_of(e, "title")
            link = text_of(e, "link") or text_of(e, "guid")
            desc = text_of(e, "description")
            date = text_of(e, "pubDate")
        sid = status_id(link) or status_id(text_of(e, "guid"))
        if not sid:
            continue
        body, imgs = clean(desc or title)
        for m in e.findall(f"{MEDIA}content") + e.findall("enclosure"):
            u = m.get("url")
            if u and (m.get("medium") == "image" or (m.get("type") or "").startswith("image")):
                imgs.append(u)
        is_rt = title.startswith("RT by") or title.startswith("RT @") or body.startswith("RT @")
        is_reply = title.startswith("R to @") or body.startswith("@")
        # Nitter puts the original author in the link for retweets.
        author_m = re.search(r"https?://[^/]+/([^/]+)/status", link)
        if author_m and author_m.group(1).lower() != handle.lower():
            is_rt = True
        if is_reply:
            continue
        if is_rt and not CONFIG.get("include_retweets"):
            continue
        posts.append({
            "id": sid,
            "handle": handle,
            "text": body,
            "images": list(dict.fromkeys(i.replace("&amp;", "&") for i in imgs))[:4],
            "date": to_iso(date),
            "url": f"https://x.com/{handle}/status/{sid}",
            "retweet": is_rt,
        })
    return posts


def main():
    old = {}
    if OUT.exists():
        try:
            old = json.loads(OUT.read_text())
        except json.JSONDecodeError:
            old = {}
    by_id = {p["id"]: p for p in old.get("posts", [])}
    status = old.get("status", {})
    now = datetime.now(timezone.utc).isoformat()
    any_ok = False

    for acc in CONFIG["accounts"]:
        h = acc["handle"]
        errors = []
        for tmpl in CONFIG["sources"]:
            url = tmpl.format(handle=h)
            try:
                posts = parse(get(url), h)
            except Exception as ex:  # network, HTTP, XML errors
                errors.append(f"{url.split('/')[2]}: {type(ex).__name__}: {str(ex)[:80]}")
                continue
            if not posts:
                errors.append(f"{url.split('/')[2]}: no posts")
                continue
            for p in posts:
                by_id[p["id"]] = {**by_id.get(p["id"], {}), **p}
            status[h] = {"ok": True, "source": url.split("/")[2], "checked": now, "last_ok": now, "count": len(posts)}
            any_ok = True
            print(f"{h}: {len(posts)} posts from {url}")
            break
        else:
            prev = status.get(h, {})
            status[h] = {"ok": False, "checked": now, "last_ok": prev.get("last_ok"), "errors": errors}
            print(f"{h}: FAILED {errors}", file=sys.stderr)

    keep = CONFIG.get("keep_per_account", 100)
    posts = sorted(by_id.values(), key=lambda p: p.get("date") or "", reverse=True)
    counts, kept = {}, []
    for p in posts:
        counts[p["handle"]] = counts.get(p["handle"], 0) + 1
        if counts[p["handle"]] <= keep:
            kept.append(p)

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({
        "updated": now,
        "accounts": CONFIG["accounts"],
        "status": status,
        "posts": kept,
    }, ensure_ascii=False, indent=1))
    if not any_ok:
        print("No source worked for any account.", file=sys.stderr)


if __name__ == "__main__":
    main()
