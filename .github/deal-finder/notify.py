#!/usr/bin/env python3
"""Send price-drop and deal-hunt alerts by email. Stdlib only. No texts.

Env: GMAIL_USER, GMAIL_APP_PASSWORD, ALERT_EMAIL_TO.
Missing GMAIL_USER / GMAIL_APP_PASSWORD -> prints a note and exits 0.
  python3 .github/deal-finder/notify.py [--dry-run [--html-out PATH]]
"""
import html, os, smtplib, ssl, sys
from datetime import datetime
from email.message import EmailMessage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deals  # noqa: E402


GOOGLE_NOTE = " (price from Google listing — confirm on the store page)"


def money(v):
    return f"${v:,.2f}"


def ship_line(x):
    s = x.get("shipping")
    if s is None:
        return "not confirmed"
    base = "free" if s == 0 else money(s)
    return f"{base} ({x['ship_note']})" if x.get("ship_note") else base


def cb_line(x):
    pct = x.get("cashback_pct")
    if not pct:
        return "none found"
    return f"{pct:g}% via Rakuten.ca" + (f" ({x['cashback_note']})" if x.get("cashback_note") else "")


def deal_rows(a):
    """Normalise an alert (product or hunt) into a list of deal dicts for the email."""
    if a.get("kind") == "hunt":
        return a["deals"]
    price, reg = a["price"], a.get("regular") or a.get("baseline")
    pct = round((reg - price) / reg * 100, 1) if reg and reg > price else None
    return [{"product": a["name"], "store": a["store"], "price": price, "regular": reg if pct else None,
             "pct_off": pct, "effective": a["effective"], "shipping": a.get("shipping"),
             "ship_note": a.get("ship_note"), "promo": a.get("promo"), "cashback_pct": a.get("cashback_pct"),
             "cashback_note": a.get("cashback_note"), "url": a["url"], "source": a.get("source", "page"),
             "clearance": False, "final_sale": False, "size_confirmed": True}]


def tags(d):
    return [t for t, k in (("Clearance", "clearance"), ("Final sale", "final_sale")) if d.get(k)]


def size_note(a):
    return f"Size not confirmed \u2014 check size {a['size']} in stock" if a.get("size") \
        else "Size not confirmed \u2014 check your size is in stock"


def notes(a, d):
    out = []
    if d.get("source") == "google":
        out.append("Price from Google \u2014 confirm on the store page")
    if d.get("size_confirmed") is False:
        out.append(size_note(a))
    return out


def subject_for(a, ds):
    if len(ds) > 1:
        return f"{len(ds)} deals: {a['name']}"
    d = ds[0]
    if d.get("pct_off") is not None:
        return f"{round(d['pct_off'])}% off {d['product']} at {d['store']}"
    t = tags(d)
    return f"{t[0] + ': ' if t else ''}{d['product']} at {d['store']} for {money(d['price'])}"


def email_for(a):
    """Returns (subject, plain text, html)."""
    ds = deal_rows(a)
    subject = subject_for(a, ds)
    lines = [a["name"] + (f" (size {a['size']})" if a.get("size") else ""), ""]
    for n, d in enumerate(ds, 1):
        tg = tags(d)
        was = f"  (was {money(d['regular'])}, {round(d['pct_off'])}% off, save {money(d['regular'] - d['price'])})" \
            if d.get("pct_off") is not None and d.get("regular") else ""
        lines += [f"{n}. {d['product']}" + (f"  [{' / '.join(tg)}]" if tg else ""),
                  f"   Store: {d['store']}", f"   Price: {money(d['price'])}{was}"]
        if d.get("shipping") is not None or d.get("ship_note"):
            lines.append(f"   Shipping to Charlottetown: {ship_line(d)}")
        if d.get("cashback_pct"):
            lines.append(f"   Cash back: {cb_line(d)}")
        if d.get("promo"):
            lines.append(f"   Promo: {d['promo']}")
        lines += [f"   Note: {x}" for x in notes(a, d)]
        lines += [f"   Link: {d['url']}", ""]
    if a.get("kind") != "hunt":
        lines += ["Why this alert:", *[f"- {r}" for r in a["reasons"]], ""]
        if a.get("others"):
            lines.append("Next best offers:")
            for o in a["others"][:3]:
                extra = f", promo: {o['promo']}" if o.get("promo") else ""
                gnote = GOOGLE_NOTE if o.get("source") == "google" else ""
                lines += [f"- {o['store']}{gnote}: {money(o['effective'])} total ({money(o['price'])} before shipping/cash back){extra}",
                          f"  {o['url']}"]
            lines.append("")
    lines.append(FOOTER)
    return subject, "\n".join(lines), html_for(a, ds)


FOOTER = "Check price and size on the store page before buying."
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"


def html_for(a, ds):
    e = html.escape
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("America/Halifax"))
    except Exception:
        now = datetime.now()
    date = f"{now.strftime('%B')} {now.day}, {now.year}"
    rows = []
    for n, d in enumerate(ds, 1):
        meta = [f"<span style=\"color:#555;\">{e(d['store'])}</span>"]
        for t in tags(d):
            meta.append(f"<span style=\"background:#fff4d6;color:#7a5200;font-size:11px;font-weight:600;"
                        f"padding:2px 7px;border-radius:3px;\">{e(t)}</span>")
        price = f"<span style=\"font-size:28px;font-weight:700;color:#1a1a1a;\">{money(d['price'])}</span>"
        if d.get("regular") and d.get("pct_off") is not None:
            price += (f" <span style=\"font-size:15px;color:#888;text-decoration:line-through;margin-left:6px;\">"
                      f"{money(d['regular'])}</span>"
                      f" <span style=\"background:#e6f4ea;color:#1b7a34;font-size:13px;font-weight:700;"
                      f"padding:3px 8px;border-radius:3px;margin-left:6px;\">-{round(d['pct_off'])}% off</span>")
        facts = []
        if d.get("regular") and d.get("pct_off") is not None:
            facts.append(f"You save {money(d['regular'] - d['price'])}")
        if d.get("shipping") is not None or d.get("ship_note"):
            facts.append(f"Shipping: {e(ship_line(d))}")
        if d.get("cashback_pct"):
            facts.append(f"Rakuten cash back: {e(cb_line(d))}")
        if d.get("promo"):
            facts.append(f"Promo: {e(d['promo'])}")
        fact_html = "".join(f"<div style=\"font-size:14px;color:#333;margin-top:3px;\">{f}</div>" for f in facts)
        note_html = "".join(f"<div style=\"font-size:12px;color:#888;margin-top:6px;\">{e(x)}</div>"
                            for x in notes(a, d))
        rows.append(
            f"<tr><td style=\"padding:18px 0;border-top:1px solid #e5e5e5;\">"
            f"<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\"><tr>"
            f"<td width=\"28\" valign=\"top\" style=\"font-size:18px;font-weight:700;color:#aaa;\">{n}</td>"
            f"<td valign=\"top\">"
            f"<a href=\"{e(d['url'], quote=True)}\" style=\"font-size:17px;font-weight:700;color:#1a1a1a;"
            f"text-decoration:underline;\">{e(d['product'])}</a>"
            f"<div style=\"font-size:14px;margin:4px 0 10px;\">{' '.join(meta)}</div>"
            f"<div>{price}</div>{fact_html}{note_html}</td></tr></table></td></tr>")
    why = ""
    if a.get("kind") != "hunt":
        why = "".join(f"<div style=\"font-size:13px;color:#555;margin-top:2px;\">{e(r)}</div>" for r in a["reasons"])
        why = f"<tr><td style=\"padding:0 0 14px;\">{why}</td></tr>" if why else ""
        for o in (a.get("others") or [])[:3]:
            gnote = " (Google price, confirm on store page)" if o.get("source") == "google" else ""
            rows.append(f"<tr><td style=\"padding:8px 0;border-top:1px solid #eee;font-size:13px;color:#555;\">"
                        f"Also: <a href=\"{e(o['url'], quote=True)}\" style=\"color:#555;\">{e(o['store'])}</a> "
                        f"{money(o['effective'])} total{e(gnote)}</td></tr>")
    size = f" &middot; size {e(str(a['size']))}" if a.get("size") else ""
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" "
        "content=\"width=device-width,initial-scale=1\"></head>"
        f"<body style=\"margin:0;padding:0;background:#ffffff;\">"
        f"<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" "
        f"style=\"background:#ffffff;\"><tr><td align=\"center\" style=\"padding:24px 16px;\">"
        f"<table role=\"presentation\" width=\"100%\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" "
        f"style=\"max-width:640px;font-family:{FONT};color:#222222;text-align:left;\">"
        f"<tr><td style=\"padding-bottom:4px;font-size:13px;color:#777;text-transform:uppercase;"
        f"letter-spacing:0.5px;\">Deal Finder \u2014 {e(date)}</td></tr>"
        f"<tr><td style=\"padding-bottom:16px;font-size:22px;font-weight:700;color:#1a1a1a;\">"
        f"{e(a['name'])}<span style=\"font-size:14px;font-weight:400;color:#777;\">{size}</span></td></tr>"
        f"{why}{''.join(rows)}"
        f"<tr><td style=\"padding-top:18px;border-top:1px solid #e5e5e5;font-size:13px;color:#777;\">"
        f"{e(FOOTER)}</td></tr></table></td></tr></table></body></html>")


def main():
    dry = "--dry-run" in sys.argv
    html_out = sys.argv[sys.argv.index("--html-out") + 1] if "--html-out" in sys.argv[:-1] else None
    user = os.environ.get("GMAIL_USER", "").strip()
    pw = "".join(os.environ.get("GMAIL_APP_PASSWORD", "").split())  # Google shows it with spaces
    to_email = os.environ.get("ALERT_EMAIL_TO", "").strip()
    if not dry and (not user or not pw):
        print("GMAIL_USER / GMAIL_APP_PASSWORD not set; skipping alerts.")
        return 0
    if not dry and not to_email:
        print("ALERT_EMAIL_TO not set; skipping alerts.")
        return 0

    due = deals.check()
    print(f"{len(due)} alert(s) due")
    if not due:
        return 0

    server = None
    if not dry:
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=60)
        # One method only: login() retries with a second one, and Gmail then hangs up,
        # which hides the real "password not accepted" reply.
        server.ehlo()
        server.user, server.password = user, pw
        try:
            server.auth("PLAIN", server.auth_plain)
        except smtplib.SMTPAuthenticationError as e:
            print(f"::error::Gmail refused the sign-in ({e.smtp_code}). Re-save GMAIL_USER and GMAIL_APP_PASSWORD.")
            server.close()
            return 1

    def send(to, subject, body, page):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = user, to, subject
        m.set_content(body)
        m.add_alternative(page, subtype="html")
        server.send_message(m)

    failed = 0
    try:
        for n, a in enumerate(due):
            subject, body, page = email_for(a)
            if dry:
                print("---- EMAIL ----\nSubject:", subject, "\n\n" + body)
                if html_out:
                    base, ext = os.path.splitext(html_out)
                    with open(html_out if n == 0 else f"{base}-{n + 1}{ext}", "w") as f:
                        f.write(page)
                continue
            try:
                send(to_email, subject, body, page)
                if a.get("kind") == "hunt":  # one alert key per product URL
                    for d in a["deals"]:
                        deals.mark_alerted(a["item"], d["effective"], d["url"])
                else:
                    deals.mark_alerted(a["item"], a["effective"])
                print("alerted", a["item"], a["effective"])
            except Exception as e:
                failed += 1
                print(f"email failed for {a['item']}: {type(e).__name__}")
    finally:
        if server:
            server.quit()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
