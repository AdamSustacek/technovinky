#!/usr/bin/env python3
"""Stáhne novinky a recenze a uloží výsledky do data.json.

Spouští se automaticky každý den (viz .github/workflows/update.yml).
Potřebuje jen standardní Python, nic se neinstaluje.
"""
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
USER_AGENT = "TechnoVinky/1.0 (osobni prehled recenzi)"
NEWS_PER_MONTH = 9      # kolik zajímavostí se zobrazí za měsíc
PRIOR_SCORE = 70        # "průměrná" známka, ke které se táhne málo recenzované zařízení
PRIOR_WEIGHT = 1        # jak silně (odpovídá počtu recenzí)

# Slova v titulku, podle kterých se pozná kategorie
LAPTOP = r"\b(laptop|notebook|macbook|zenbook|vivobook|thinkpad|ideapad|chromebook|xps|yoga|swift|aspire|omnibook|spectre|zephyrus)\b"
PHONE = r"\b(phone|smartphone|iphone|pixel \d|galaxy [szam]\d|galaxy z|oneplus|xiaomi|redmi|poco|motorola|razr|honor|nothing phone|xperia|oppo|vivo x)"
EXCLUDE = r"\b(watch|buds|earbuds|headphones|tablet|tab|ipad|case|charger|monitor|mouse|keyboard|speaker|tv|dock|stand|vpn|plan)\b"

# Slova, která zvyšují "zajímavost" novinky
INTERESTING = ["první", "nový", "nová", "nové", "představ", "robot", "prototyp", "ohebn",
               "skládac", "brýle", "dron", "rekord", "koncept", "čip", "umělá inteligence"]
BORING = ["sleva", "slevy", "slevě", "akce", "výprodej", "soutěž", "kupón", "black friday"]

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


def category_of(title, default):
    """phone / laptop / None podle titulku recenze."""
    name = re.split(r"\breview\b", title, flags=re.I)[0].lower()
    if re.search(EXCLUDE, name):
        return None
    if re.search(LAPTOP, name):
        return "laptop"
    if default == "phone" or re.search(PHONE, name):
        return "phone"
    return None


def walk(value):
    """Projde všechny objekty v JSON-LD."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def find_rating(page):
    """Najde známku recenze (schema.org) a převede ji na 0-100."""
    blocks = re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I)
    for block in blocks:
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for node in walk(data):
            # Bereme jen známku redakce, ne hodnocení čtenářů (aggregateRating)
            rating = node.get("reviewRating")
            if not isinstance(rating, dict):
                continue
            try:
                value = float(rating["ratingValue"])
                best = float(rating.get("bestRating", 5))
                worst = float(rating.get("worstRating", 0))
                score = (value - worst) / (best - worst) * 100
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                continue
            if 0 <= score <= 100:
                return round(score)
    return None


def product_name(title):
    name = re.split(r"\breview\b", title, flags=re.I)[0]
    return name.strip(" :–—-|") or title


def product_key(name):
    return re.sub(r"[^a-z0-9+]", "", name.lower())


def rank(reviews):
    """Spojí recenze stejného zařízení a seřadí je podle bodů."""
    groups = {}
    for review in reviews:
        groups.setdefault(product_key(review["name"]), []).append(review)
    ranking = []
    for group in groups.values():
        # Z jednoho zdroje se počítá jen jedna (nejnovější) recenze
        per_source = {r["source"]: r for r in sorted(group, key=lambda r: r["date"])}
        scores = [r["score"] for r in per_source.values()]
        points = (sum(scores) + PRIOR_SCORE * PRIOR_WEIGHT) / (len(scores) + PRIOR_WEIGHT)
        ranking.append({
            "name": group[0]["name"],
            "points": round(points, 1),
            "latest": max(r["date"] for r in group),
            "reviews": [{"source": r["source"], "score": r["score"], "link": r["link"]}
                        for r in per_source.values()],
        })
    ranking.sort(key=lambda x: (x["points"], len(x["reviews"]), x["latest"]), reverse=True)
    return ranking


def interest(item):
    text = (item["title"] + " " + item["summary"]).lower()
    return sum(w in text for w in INTERESTING) - 3 * sum(w in text for w in BORING)


def month_of(data, date):
    return data["months"].setdefault(date.strftime("%Y-%m"),
                                     {"news": [], "reviews": [], "phones": [], "laptops": []})


def update(data, sources, fetch=download):
    """Doplní data o nové položky. Vrací počet zdrojů, které se povedlo načíst."""
    working = 0
    known = {x["link"] for m in data["months"].values() for x in m["news"] + m["reviews"]}

    for kind in ("news", "reviews"):
        for source in sources[kind]:
            try:
                items = read_feed(fetch(source["url"]))
            except Exception as error:
                print(f"CHYBA {source['name']}: {error}", file=sys.stderr)
                continue
            working += 1
            added = 0
            for item in items:
                if item["link"] in known:
                    continue
                if kind == "news":
                    if interest(item) <= 0:
                        continue
                    record = {**item, "source": source["name"], "date": item["date"].isoformat(),
                              "interest": interest(item)}
                else:
                    if not re.search(r"\breview\b", item["title"], re.I):
                        continue
                    category = category_of(item["title"], source["category"])
                    if not category:
                        continue
                    try:
                        score = find_rating(fetch(item["link"]))
                        time.sleep(1)   # nezatěžovat cizí server
                    except Exception as error:
                        print(f"CHYBA {item['link']}: {error}", file=sys.stderr)
                        continue
                    if score is None:
                        continue
                    record = {"name": product_name(item["title"]), "category": category,
                              "score": score, "source": source["name"],
                              "link": item["link"], "date": item["date"].isoformat()}
                month_of(data, item["date"])[kind].append(record)
                known.add(item["link"])
                added += 1
            print(f"{source['name']}: {len(items)} položek, {added} nových")

    for month in data["months"].values():
        month["news"].sort(key=lambda n: (n["interest"], n["date"]), reverse=True)
        del month["news"][NEWS_PER_MONTH * 3:]   # rezerva, web ukáže jen nejlepší
        month["phones"] = rank([r for r in month["reviews"] if r["category"] == "phone"])[:5]
        month["laptops"] = rank([r for r in month["reviews"] if r["category"] == "laptop"])[:5]
    return working


def main():
    path = ROOT / "data.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    sources = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    if update(data, sources) == 0:
        sys.exit("Nepodařilo se načíst žádný zdroj, data zůstávají beze změny.")
    data["updated"] = dt.date.today().isoformat()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
