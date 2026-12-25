#!/usr/bin/env python3
"""Deal Finder engine (runs in GitHub Actions). Data lives in deals/data/.

  python3 .github/deal-finder/deals.py list [--item ID]
  python3 .github/deal-finder/deals.py record ITEM --price 149.99 --store "Sporting Life" --url URL \
        [--regular 219.99] [--title "..."] [--stock yes|no] [--verified yes|no] [--source page|google|api] \
        [--shipping 0] [--ship-note "Free over $75"] [--promo "20% off with code X"] \
        [--cashback 5] [--cashback-note "Rakuten.ca up to 5%"] [--image URL] \
        [--product "Nike Dunk Low Panda (M 9)"]   # hunts: exact product + variant; also give --regular
        [--clearance yes|no] [--final-sale yes|no] [--size-confirmed yes|no]   # hunts (defaults: no, no, yes)
  python3 .github/deal-finder/deals.py update-item ID [--name ..] [--details ..] [--size ..] \
        [--category ..] [--image URL] [--url URL]     # sets status "ready"
  python3 .github/deal-finder/deals.py check            # buy alerts due (JSON)
  python3 .github/deal-finder/deals.py mark-alerted ITEM PRICE [--url PRODUCT_URL]   # --url for hunt deals
  python3 .github/deal-finder/deals.py summary          # rebuild deals/data/summary.json for the page
"""
import argparse, json, os, sys
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "deals", "data")
WATCH, PRICES = os.path.join(DATA, "watchlist.json"), os.path.join(DATA, "prices")
ALERTS, SUMMARY = os.path.join(DATA, "alerts.json"), os.path.join(DATA, "summary.json")

DROP = 0.15        # default: email when 15%+ below baseline (products)
HUNT_DROP = 0.20   # default for deal hunts: 20%+ off the store's regular price
HUNT_MAX_ALERTS = 3  # deals per hunt per email
CLEARANCE_MIN = 10.0  # clearance / final-sale deals alert from this % off (or with no regular price shown)
RUN_WINDOW_H = 4   # records within 4h of the newest one = latest check
MIN_DAYS = 3       # days of history before the tracked average is the baseline


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=2)
    os.replace(tmp, path)


def eff(r):
    """Effective price (price + shipping - cash back); old records fall back to price."""
    v = r.get("effective")
    return v if v is not None else r["price"]


def is_hunt(it):
    return (it or {}).get("kind") == "hunt"


def drop_for(it):
    """Alert threshold as a fraction. Watchlist 'drop' is a percent."""
    d = it.get("drop")
    try:
        d = float(d) if d else None
    except (TypeError, ValueError):
        d = None
    return d / 100 if d else (HUNT_DROP if is_hunt(it) else DROP)


def pct_off(r):
    """Percent off the store's regular price (0-100), or None when no regular price."""
    reg = r.get("regular")
    if not reg or reg <= r["price"]:
        return None
    return round((reg - r["price"]) / reg * 100, 1)


def flagged(r):
    """Store marked it clearance or final sale."""
    return bool(r.get("clearance") or r.get("final_sale"))


def tag_label(r):
    return ", ".join(t for t, k in (("Clearance", "clearance"), ("Final sale", "final_sale")) if r.get(k))


def hunt_ok(r):
    """Counts as a hunt deal: in stock, verified, and a real % off or a clearance/final-sale mark."""
    return bool(r.get("in_stock", True) and r.get("verified", True) and (pct_off(r) is not None or flagged(r)))


def hunt_candidates(latest):
    """Latest verified in-stock hunt deals; newest record per product URL, best % off first."""
    seen = {}
    for r in latest:
        if hunt_ok(r):
            seen[r.get("url")] = r  # latest wins (records are sorted by ts)
    return sorted(seen.values(), key=lambda r: (-(pct_off(r) or 0), eff(r)))


def hunt_alert_reason(r, drop):
    """None if the deal doesn't alert; else "" (plain drop) or "Clearance"/"Final sale" label."""
    p = pct_off(r)
    if p is not None and p >= drop * 100:
        return ""
    if flagged(r) and (p is None or p >= CLEARANCE_MIN):
        return tag_label(r)
    return None


def deal_card(r):
    return {"clearance": bool(r.get("clearance")), "final_sale": bool(r.get("final_sale")),
            "size_confirmed": r.get("size_confirmed", True), "product": r.get("product") or r.get("title"), "store": r["store"], "price": r["price"],
            "regular": r.get("regular"), "pct_off": pct_off(r), "effective": eff(r),
            "shipping": r.get("shipping"), "ship_note": r.get("ship_note"), "promo": r.get("promo"),
            "cashback_pct": r.get("cashback_pct"), "cashback_note": r.get("cashback_note"),
            "url": r["url"], "image": r.get("image"), "source": r.get("source", "page")}


def summarize_hunt(recs):
    newest = datetime.fromisoformat(recs[-1]["ts"])
    latest = [r for r in recs if datetime.fromisoformat(r["ts"]) >= newest - timedelta(hours=RUN_WINDOW_H)]
    cands = hunt_candidates(latest)
    best = cands[0] if cands else None
    cutoff = (datetime.now() - timedelta(days=90)).date().isoformat()
    lows = {}
    for r in recs:
        d = r["ts"][:10]
        if d >= cutoff and hunt_ok(r):
            k = (pct_off(r) or 0, -eff(r))
            if d not in lows or k > (pct_off(lows[d]) or 0, -eff(lows[d])):
                lows[d] = r
    daily = [{"date": d, "price": lows[d]["price"], "effective": eff(lows[d]), "store": lows[d]["store"],
              "product": lows[d].get("product"), "pct_off": pct_off(lows[d])} for d in sorted(lows)]
    shown = [{**r, "pct_off": pct_off(r)} for r in cands]
    first = {}
    for r in recs:  # earliest record per product URL
        first.setdefault(r.get("url"), r)
    cards = []
    for r in cands[:5]:
        f = first.get(r.get("url"), r)
        cards.append({**deal_card(r), "first_seen": f["ts"], "first_price": f["price"]})
    return {"best": {**best, "pct_off": pct_off(best)} if best else None, "lead": None,
            "baseline": best["regular"] if best else None,
            "baseline_kind": "regular price" if best else None,
            "regular": best["regular"] if best else None, "daily": daily, "latest": shown,
            "deals": cards,
            "low90": min((x["effective"] for x in daily), default=None), "checked": recs[-1]["ts"]}


def next_check():
    now = datetime.now(ZoneInfo("America/Halifax"))
    t = now.replace(hour=12, minute=0, second=0, microsecond=0)
    if t <= now:
        t += timedelta(days=1)
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def watchlist():
    return [i for i in load(WATCH, []) if i.get("active", True)]


def prices(item):
    out, path = [], os.path.join(PRICES, f"{item}.jsonl")
    if os.path.exists(path):
        for line in open(path):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("item") == item:
                out.append(r)
    return sorted(out, key=lambda r: r["ts"])


def summarize(item_id):
    recs = [r for r in prices(item_id) if r.get("price")]
    empty = {"best": None, "lead": None, "baseline": None, "baseline_kind": None, "regular": None,
             "daily": [], "latest": [], "low90": None, "checked": None}
    it = next((i for i in watchlist() if i["id"] == item_id), None)
    if is_hunt(it):
        empty["deals"] = []
    if not recs:
        return empty
    if is_hunt(it):
        return summarize_hunt(recs)
    newest = datetime.fromisoformat(recs[-1]["ts"])
    latest = [r for r in recs if datetime.fromisoformat(r["ts"]) >= newest - timedelta(hours=RUN_WINDOW_H)]
    buyable = [r for r in latest if r.get("in_stock", True)]
    verified = [r for r in buyable if r.get("verified", True)]
    best = min(verified, key=eff) if verified else None
    lead = min(buyable, key=eff) if buyable else None
    if lead and best and eff(lead) >= eff(best):
        lead = None  # unverified lead only matters if it beats the verified best

    cutoff = (datetime.now() - timedelta(days=90)).date().isoformat()
    lows = {}
    for r in recs:
        d = r["ts"][:10]
        if d >= cutoff and r.get("in_stock", True) and r.get("verified", True):
            if d not in lows or eff(r) < eff(lows[d]):
                lows[d] = r
    daily = [{"date": d, "price": lows[d]["price"], "effective": eff(lows[d]), "store": lows[d]["store"]}
             for d in sorted(lows)]

    regs = [r["regular"] for r in latest if r.get("regular")]
    regular = (best or {}).get("regular") or (max(regs) if regs else None)
    baseline, kind = None, None
    if best:
        prior = [x["effective"] for x in daily if x["date"] < best["ts"][:10]]
        if len(prior) >= MIN_DAYS:
            baseline, kind = round(sum(prior) / len(prior), 2), "tracked average"
        elif regular and regular > eff(best):
            baseline, kind = regular, "regular price"
    return {"best": best, "lead": lead, "baseline": baseline, "baseline_kind": kind, "regular": regular,
            "daily": daily, "latest": sorted(latest, key=lambda r: (not r.get("in_stock", True), eff(r))),
            "low90": min((x["effective"] for x in daily), default=None), "checked": recs[-1]["ts"]}


def _closest(days, ref, lo, hi, target):
    """Value on the recorded day closest to `target` days before ref (within lo..hi days), else None."""
    best = None
    for d, v in days.items():
        n = (ref - datetime.fromisoformat(d).date()).days
        if lo <= n <= hi and (best is None or abs(n - target) < best[0]):
            best = (abs(n - target), v)
    return best[1] if best else None


def history(daily, hunt):
    """Price history from the daily series. Products: day's lowest effective CAD price.
    Hunts: day's best % off. 'today' is the newest recorded day."""
    key = "pct_off" if hunt else "effective"
    days = {x["date"]: x[key] for x in daily if x.get(key) is not None}
    h = {"unit": "pct_off" if hunt else "cad", "today": None, "week_ago": None, "month_ago": None,
         "low_30d": None, "high_30d": None, "change_week_pct": None, "change_month_pct": None}
    if not days:
        return h
    ref_s = max(days)
    ref = datetime.fromisoformat(ref_s).date()
    h["today"] = days[ref_s]
    h["week_ago"] = _closest(days, ref, 6, 8, 7)
    h["month_ago"] = _closest(days, ref, 27, 33, 30)
    last30 = [v for d, v in days.items() if 0 <= (ref - datetime.fromisoformat(d).date()).days <= 30]
    h["low_30d"], h["high_30d"] = min(last30), max(last30)
    for name, old in (("change_week_pct", h["week_ago"]), ("change_month_pct", h["month_ago"])):
        if old:
            # products: relative change in price; hunts: change in percentage points of "% off"
            h[name] = round(h["today"] - old if hunt else (h["today"] - old) / old * 100, 1)
    return h


def _recent(prev, price):
    """True when an alert for this key went out in the last 14 days and the price hasn't dropped 2%+."""
    return bool(prev and datetime.now() - datetime.fromisoformat(prev["ts"]) < timedelta(days=14)
                and price > prev["price"] * 0.98)


def check():
    sent = load(ALERTS, {})
    out = []
    for it in watchlist():
        s = summarize(it["id"])
        best = s["best"]
        if not best:
            continue
        drop = drop_for(it)
        if is_hunt(it):
            qual = [(r, hunt_alert_reason(r, drop)) for r in hunt_candidates(s["latest"])]
            qual = [(r, why) for r, why in qual if why is not None
                    and not _recent(sent.get(f"{it['id']}|{r['url']}"), eff(r))]
            if not qual:
                continue
            ds = []
            for r, why in qual[:HUNT_MAX_ALERTS]:
                c = deal_card(r)
                if c["pct_off"] is not None:
                    c["reason"] = f"{round(c['pct_off'])}% off {c['product']} at {c['store']} (was ${c['regular']:.2f})"
                else:
                    c["reason"] = f"{c['product']} at {c['store']} for ${c['price']:.2f}, no regular price shown"
                if why:
                    c["reason"] = f"{why}: " + c["reason"]
                ds.append(c)
            top = ds[0]
            out.append({"item": it["id"], "name": it["name"], "kind": "hunt", "size": it.get("size"),
                        "price": top["price"], "effective": top["effective"], "store": top["store"],
                        "source": top["source"], "url": top["url"], "product": top["product"],
                        "pct_off": top["pct_off"], "regular": top["regular"],
                        "reasons": [d["reason"] for d in ds], "deals": ds})
            continue
        p, reasons = eff(best), []
        if it.get("target") and p <= it["target"]:
            reasons.append(f"at or under your target of ${it['target']:.2f}")
        if s["baseline"] and p <= s["baseline"] * (1 - drop):
            reasons.append(f"{round((1 - p / s['baseline']) * 100)}% below the {s['baseline_kind']} (${s['baseline']:.2f})")
        if not reasons:
            continue
        if _recent(sent.get(it["id"]), p):
            continue
        others = [r for r in s["latest"] if r is not best and r.get("in_stock", True) and r.get("verified", True)][:3]
        out.append({"item": it["id"], "name": it["name"], "kind": "product", "size": it.get("size"), "price": best["price"],
                    "effective": p, "shipping": best.get("shipping"), "ship_note": best.get("ship_note"),
                    "promo": best.get("promo"), "cashback_pct": best.get("cashback_pct"),
                    "cashback_note": best.get("cashback_note"), "store": best["store"],
                    "source": best.get("source", "page"), "regular": best.get("regular"),
                    "baseline": s["baseline"],
                    "url": best["url"], "title": best.get("title"), "reasons": reasons,
                    "others": [{"store": r["store"], "price": r["price"], "effective": eff(r),
                                "shipping": r.get("shipping"), "promo": r.get("promo"),
                                "cashback_pct": r.get("cashback_pct"), "url": r["url"],
                                "source": r.get("source", "page")} for r in others]})
    return out


def mark_alerted(item, price, url=None):
    sent = load(ALERTS, {})
    sent[f"{item}|{url}" if url else item] = {"price": price, "ts": datetime.now().isoformat(timespec="seconds")}
    save(ALERTS, sent)


def build_summary():
    items = []
    for it in watchlist():
        s = summarize(it["id"])
        latest = s["latest"]
        image = it.get("image") or next((r["image"] for r in [s["best"], s["lead"]] + latest
                                         if r and r.get("image")), None)
        promos = []
        for r in latest:
            if r.get("promo") and r["promo"] not in promos:
                promos.append(r["promo"])
        cb = [r for r in latest if r.get("cashback_pct")]
        cb_best = None
        if cb:
            top = max(cb, key=lambda r: r["cashback_pct"])
            cb_best = {"pct": top["cashback_pct"], "store": top["store"], "note": top.get("cashback_note")}
        items.append({**it, **s, "history": history(s["daily"], is_hunt(it)), "image": image, "promos": promos, "cashback_best": cb_best})
    save(SUMMARY, {"updated": datetime.now().isoformat(timespec="seconds"),
                   "schedule": "Daily at 12 pm Halifax", "next_check": next_check(), "items": items})


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("list"); l.add_argument("--item", default="")
    r = sub.add_parser("record"); r.add_argument("item")
    r.add_argument("--price", type=float, required=True); r.add_argument("--store", required=True)
    r.add_argument("--url", required=True); r.add_argument("--regular", type=float)
    r.add_argument("--title", default=""); r.add_argument("--stock", default="yes", choices=["yes", "no"])
    r.add_argument("--verified", default="yes", choices=["yes", "no"])
    r.add_argument("--source", default="page", choices=["page", "google", "api"])
    r.add_argument("--shipping", type=float); r.add_argument("--ship-note", default="")
    r.add_argument("--promo", default=""); r.add_argument("--cashback", type=float)
    r.add_argument("--cashback-note", default=""); r.add_argument("--image", default="")
    r.add_argument("--product", default="")
    r.add_argument("--clearance", default="no", choices=["yes", "no"])
    r.add_argument("--final-sale", default="no", choices=["yes", "no"])
    r.add_argument("--size-confirmed", default="yes", choices=["yes", "no"])
    u = sub.add_parser("update-item"); u.add_argument("item")
    for k in ("name", "details", "size", "category", "image", "url"):
        u.add_argument("--" + k)
    sub.add_parser("check"); sub.add_parser("summary")
    m = sub.add_parser("mark-alerted"); m.add_argument("item"); m.add_argument("price", type=float)
    m.add_argument("--url", default="")
    a = ap.parse_args()

    if a.cmd == "list":
        items = [i for i in watchlist() if not a.item or i["id"] == a.item]
        print(json.dumps(items, indent=2))
    elif a.cmd == "record":
        if not any(i["id"] == a.item for i in watchlist()):
            sys.exit(f"unknown item id: {a.item}")
        if not a.url.startswith("http"):
            sys.exit("url must be a full https link")
        if not 0 < a.price < 100000:
            sys.exit("price looks wrong")
        if is_hunt(next(i for i in watchlist() if i["id"] == a.item)):
            if not a.product.strip():
                sys.exit("hunt items need --product \"<exact product + variant>\"")
            if not a.regular and a.clearance == "no" and a.final_sale == "no":
                print("warning: no --regular and not clearance; this deal cannot be ranked or alerted", file=sys.stderr)
        rec = {"item": a.item, "ts": datetime.now().isoformat(timespec="seconds"), "price": round(a.price, 2),
               "regular": round(a.regular, 2) if a.regular else None, "store": a.store.strip()[:60],
               "url": a.url.strip(), "title": a.title.strip()[:160], "in_stock": a.stock == "yes",
               "verified": a.verified == "yes", "source": a.source,
               "shipping": round(a.shipping, 2) if a.shipping is not None else None,
               "ship_note": a.ship_note.strip()[:80] or None, "promo": a.promo.strip()[:120] or None,
               "cashback_pct": a.cashback, "cashback_note": a.cashback_note.strip()[:80] or None,
               "image": a.image.strip() or None, "product": a.product.strip()[:160] or None,
               "clearance": a.clearance == "yes", "final_sale": a.final_sale == "yes",
               "size_confirmed": a.size_confirmed == "yes"}
        rec["effective"] = round(rec["price"] + (rec["shipping"] or 0)
                                 - rec["price"] * (rec["cashback_pct"] or 0) / 100, 2)
        os.makedirs(PRICES, exist_ok=True)
        with open(os.path.join(PRICES, f"{a.item}.jsonl"), "a") as f:
            f.write(json.dumps(rec) + "\n")
        print("recorded", rec["product"] + " @" if rec["product"] else "", rec["store"], rec["price"], "effective", rec["effective"],
              f"[{rec['source']}]", "" if rec["verified"] else "(unverified)",
              "(clearance)" if rec["clearance"] else "", "(final sale)" if rec["final_sale"] else "",
              "" if rec["size_confirmed"] else "(size not confirmed)")
    elif a.cmd == "update-item":
        items = load(WATCH, [])
        it = next((i for i in items if i["id"] == a.item), None)
        if not it:
            sys.exit(f"unknown item id: {a.item}")
        for k in ("name", "details", "size", "category", "image", "url"):
            v = getattr(a, k)
            if v is not None:
                it[k] = v.strip()
        it["status"] = "ready"
        save(WATCH, items)
        print("updated", a.item)
    elif a.cmd == "check":
        print(json.dumps(check(), indent=2))
    elif a.cmd == "mark-alerted":
        mark_alerted(a.item, a.price, a.url.strip() or None)
    elif a.cmd == "summary":
        build_summary()
        print("summary.json written")


if __name__ == "__main__":
    main()
