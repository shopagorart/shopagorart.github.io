"""Daily Etsy -> site sync.

Reads the shop's active listings from the Etsy Open API v3 and keeps
content/all-products.md up to date:
  * listings that are not on the page yet are added to a "New Arrivals"
    section at the top (newest first);
  * listings that are no longer active are removed from that page;
  * product counts in page titles are refreshed.

Needs two environment variables:
  ETSY_API_KEY    keystring:shared_secret from etsy.com/developers/your-apps
  ETSY_SHOP_NAME  the shop's Etsy name, e.g. SuchAndSo
If ETSY_API_KEY is missing the script exits quietly without changes.
"""
import json, os, re, sys, urllib.parse, urllib.request
from html import escape

API = "https://api.etsy.com/v3/application"
KEY = os.environ.get("ETSY_API_KEY", "").strip()
SHOP = os.environ.get("ETSY_SHOP_NAME", "").strip()
CONTENT = os.environ.get("CONTENT_DIR", "content")
PAGE = os.path.join(CONTENT, "all-products.md")
START, END = "<!-- NEW-ARRIVALS-START -->", "<!-- NEW-ARRIVALS-END -->"


def get(path, **params):
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"x-api-key": KEY, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def active_listings():
    shops = get("/shops", shop_name=SHOP).get("results", [])
    shop = next((s for s in shops if s["shop_name"].lower() == SHOP.lower()), None)
    if not shop:
        sys.exit(f"Shop '{SHOP}' not found on Etsy")
    out, offset = [], 0
    while True:
        page = get(f"/shops/{shop['shop_id']}/listings/active", limit=100, offset=offset, includes="Images")
        res = page.get("results", [])
        out += res
        offset += len(res)
        if not res or offset >= page.get("count", 0):
            break
    return out


def short_name(title):
    return re.split(r"[,|:]", title)[0].strip()


def card(l):
    imgs = l.get("images") or []
    img = imgs[0].get("url_fullxfull") or imgs[0].get("url_570xN") if imgs else ""
    name = escape(short_name(l["title"]))
    return (f'<a class="guide-card" href="https://www.etsy.com/listing/{l["listing_id"]}" target="_blank" rel="noopener">'
            f'<img src="{img}" alt="{name}" loading="lazy"><span>{name}</span></a>')


def main():
    if not KEY or not SHOP:
        print("ETSY_API_KEY or ETSY_SHOP_NAME not set: skipping sync.")
        return
    listings = active_listings()
    active = {str(l["listing_id"]): l for l in listings}
    print(f"{len(active)} active listings on Etsy")

    text = open(PAGE, encoding="utf-8").read()
    if START not in text:
        sys.exit("all-products.md has no NEW-ARRIVALS markers")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)

    # Drop cards for listings that are no longer active (outside the new-arrivals block)
    removed = []
    def drop(m):
        lid = m.group(1)
        if lid not in active:
            removed.append(lid)
            return ""
        return m.group(0)
    card_re = re.compile(r'<a class="guide-card" href="https://www\.etsy\.com/listing/(\d+)"[^>]*>.*?</a>', re.S)
    head, tail = card_re.sub(drop, head), card_re.sub(drop, tail)

    curated = set(re.findall(r"etsy\.com/listing/(\d+)", head + tail))
    new = sorted((l for lid, l in active.items() if lid not in curated),
                 key=lambda l: l.get("original_creation_timestamp") or l.get("created_timestamp") or 0, reverse=True)

    block = ""
    if new:
        block = ("\n## New Arrivals\n\n*Our newest designs, added automatically as soon as they go live on Etsy.*\n\n"
                 '<div class="guide-cards product-grid">' + "".join(card(l) for l in new) + "</div>\n\n")
    text_new = head + START + block + END + tail

    total = len(active)
    text_new = re.sub(r'(title: "Shop All )\d+', rf"\g<1>{total}", text_new)
    if text_new != text:
        open(PAGE, "w", encoding="utf-8").write(text_new)
    idx = os.path.join(CONTENT, "index.md")
    if os.path.exists(idx):
        s = open(idx, encoding="utf-8").read()
        s2 = re.sub(r"(Shop All )\d+", rf"\g<1>{total}", s)
        if s2 != s:
            open(idx, "w", encoding="utf-8").write(s2)
    print(f"new arrivals: {len(new)}; removed inactive: {len(removed)}")


if __name__ == "__main__":
    main()
