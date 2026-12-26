#!/usr/bin/env python3
"""Vybere telefon a notebook měsíce podle toho, o kterých modelech se nejvíc píše.

Spouští se sám na GitHubu (.github/workflows/update.yml) a výsledek uloží do data.json.
"""
import datetime as dt
import html
import json
import re
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
USER_AGENT = "TechnoVinky/1.0 (osobni prehled techniky)"

FEEDS = [
    ("Živě.cz", "https://www.zive.cz/rss"),
    ("Cnews.cz", "https://www.cnews.cz/feed/"),
    ("The Verge", "https://www.theverge.com/rss/tech/index.xml"),
    ("Engadget", "https://www.engadget.com/rss.xml"),
    ("TechRadar", "https://www.techradar.com/feeds/tag/phones"),
    ("TechRadar", "https://www.techradar.com/feeds/tag/computing"),
]
# Slevové články se nepočítají
SKIP = ["sleva", "slevy", "slevě", "akce", "výprodej", "kupón", "black friday", "deal", " off", "sale",
        "price cut", "discount", "giving away", "save ", "$", "£", "drops to", "lowest price", "cheapest", "trade-in"]

# Konkrétní modely, které se hledají v titulcích
PHONES = [
    r"Motorola Signature(?: \d{2})?",
    r"iPhone (?:Air|\d{1,2}e?(?: Pro Max| Pro| Plus)?)",
    r"Galaxy S\d{2}(?: Ultra| Edge| FE|\+)?",
    r"Galaxy Z (?:Fold|Flip|TriFold) ?\d*(?: FE)?",
    r"Galaxy A\d{2}",
    r"Pixel \d{1,2}a?(?: Pro XL| Pro Fold| Pro)?",
    r"Xiaomi \d{2}(?:T)?(?: Ultra| Pro)?",
    r"Redmi Note \d{2}(?: Pro\+| Pro)?",
    r"Poco [FXM]\d(?: Ultra| Pro)?",
    r"OnePlus (?:Open|Nord \d|\d{2}[RT]?)",
    r"Honor (?:Magic ?[V\d]\d?(?: Pro)?|\d{3}(?: Pro)?)",
    r"Motorola (?:Razr|Edge)(?: \d{2})?(?: Ultra| Pro)?",
    r"Nothing Phone(?: \(\d[a-z]?\)| \d[a-z]?)?",
    r"Xperia \d{1,2}(?: [IVX]+)?",
]
LAPTOPS = [
    r"EliteBook(?: X)?",
    r"MacBook (?:Air|Pro|Neo)",
    r"ThinkPad [XTP]\d+(?: Carbon)?",
    r"(?:Dell )?XPS \d{2}",
    r"Zenbook(?: [SA]?\d{2}| Duo)?",
    r"Vivobook(?: S?\d{2})?",
    r"ROG Zephyrus(?: G\d{2})?",
    r"Legion (?:Pro )?\d[i]?",
    r"Yoga (?:Slim |Pro |Book )?\d[ix]?",
    r"Swift (?:Go |Edge )?\d{1,2}",
    r"OmniBook(?: Ultra| X| \d)?",
    r"Surface Laptop(?: \d)?",
    r"Framework Laptop(?: \d{2})?",
]

_robots = {}


def allowed(url):
    """Respektuje robots.txt daného webu."""
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots:
        parser = urllib.robotparser.RobotFileParser()
        try:
            parser.parse(download(base + "/robots.txt", check=False).splitlines())
        except Exception as error:
            # 404 = web nemá žádná pravidla; jiná chyba = raději nestahovat
            if getattr(error, "code", None) == 404:
                parser.parse([])
            else:
                parser.disallow_all = True
                parser.modified()
        _robots[base] = parser
    return _robots[base].can_fetch(USER_AGENT, url)


def download(url, check=True):
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError("nepovolená adresa")
    if check and not allowed(url):
        raise PermissionError("zakázáno v robots.txt")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(5_000_000).decode("utf-8", errors="replace")


def clean(text, limit=None):
    """Odstraní HTML značky a zkrátí text."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = " ".join(text.split())
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "…"
    return text


def parse_date(text):
    if not text:
        return None
    try:
        return parsedate_to_datetime(text).date()
    except (TypeError, ValueError):
        try:
            return dt.date.fromisoformat(text.strip()[:10])
        except ValueError:
            return None


def read_feed(xml_text):
    """Vrátí položky z RSS nebo Atom kanálu."""
    items = []
    for node in ET.fromstring(xml_text.lstrip()).iter():
        if node.tag.split("}")[-1] not in ("item", "entry"):
            continue
        fields = {}
        for child in node:
            key = child.tag.split("}")[-1]
            value = (child.text or "").strip() or child.get("href", "")
            fields.setdefault(key, value)
        date = parse_date(fields.get("pubDate") or fields.get("published") or fields.get("updated"))
        link = fields.get("link", "")
        if date and link.startswith(("http://", "https://")):
            items.append({
                "title": clean(fields.get("title")),
                "link": link,
                "summary": clean(fields.get("description") or fields.get("summary"), 160),
                "date": date,
            })
    return items


def find_models(title, patterns):
    """Vrátí modely zmíněné v titulku."""
    found = set()
    for pattern in patterns:
        for match in re.finditer(r"(?<![\w])(?:" + pattern + r")(?![\w])", title, re.I):
            found.add(match.group(0).strip())
    return found


def winner(articles, patterns):
    """Model, o kterém píše nejvíc webů (při shodě rozhoduje počet článků)."""
    models = {}
    for article in articles:
        if any(word in article["title"].lower() for word in SKIP):
            continue
        for name in find_models(article["title"], patterns):
            models.setdefault(name.lower(), {"name": name, "articles": []})["articles"].append(article)
    if not models:
        return None
    best = max(models.values(), key=lambda m: (len({a["source"] for a in m["articles"]}),
                                               len(m["articles"]), m["name"]))
    newest = sorted(best["articles"], key=lambda a: a["date"], reverse=True)
    return {"name": best["name"],
            "sources": len({a["source"] for a in newest}),
            "count": len(newest),
            "links": [{"source": a["source"], "title": a["title"], "link": a["link"]} for a in newest[:3]]}


def main(fetch=download):
    path = ROOT / "data.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    articles = data.get("articles", {})
    status = []
    working = 0
    for source, url in FEEDS:
        try:
            items = read_feed(fetch(url))
            for item in items:
                articles[item["link"]] = {"source": source, "title": item["title"],
                                          "link": item["link"], "date": item["date"].isoformat()}
            status.append(f"{source}: {len(items)}")
            working += 1
        except Exception as error:
            status.append(f"{source}: CHYBA {str(error)[:100]}")
    print("\n".join(status))
    if not working:
        raise SystemExit("Žádný zdroj se nepodařilo načíst, data zůstávají.")

    # Stačí články za poslední dva měsíce, vítězové starších měsíců zůstávají uložení
    limit = (dt.date.today() - dt.timedelta(days=62)).replace(day=1).isoformat()
    articles = {k: v for k, v in articles.items() if v["date"] >= limit}
    months = data.get("months", {})
    this_month = dt.date.today().strftime("%Y-%m")
    for key in sorted({a["date"][:7] for a in articles.values()}):
        if key > this_month:
            continue
        chosen = [a for a in articles.values() if a["date"].startswith(key)]
        phone, laptop = winner(chosen, PHONES), winner(chosen, LAPTOPS)
        if phone or laptop:
            months[key] = {"phone": phone, "laptop": laptop}
        else:
            months.pop(key, None)

    path.write_text(json.dumps({"updated": dt.date.today().isoformat(), "status": status,
                                "months": months, "articles": articles},
                               ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
