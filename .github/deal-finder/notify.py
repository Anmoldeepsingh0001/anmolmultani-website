#!/usr/bin/env python3
"""Send price-drop and deal-hunt alerts by email. Stdlib only. No texts.

Env: GMAIL_USER, GMAIL_APP_PASSWORD, ALERT_EMAIL_TO.
Missing GMAIL_USER / GMAIL_APP_PASSWORD -> prints a note and exits 0.
  python3 .github/deal-finder/notify.py [--dry-run]
"""
import os, smtplib, ssl, sys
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


def email_for(a):
    if a.get("kind") == "hunt":
        return hunt_email_for(a)
    subject = f"Price drop: {a['name']} — {money(a['effective'])} at {a['store']}"
    lines = [
        a["name"] + (f" (size {a['size']})" if a.get("size") else ""),
        "",
        f"Store: {a['store']}" + (GOOGLE_NOTE if a.get("source") == "google" else ""),
        f"Price: {money(a['price'])}",
        f"Shipping to Charlottetown: {ship_line(a)}",
        f"Cash back: {cb_line(a)}",
        f"Promo: {a.get('promo') or 'none seen'}",
        f"Effective total: {money(a['effective'])}",
        f"Link: {a['url']}",
        "",
        "Why this alert:",
        *[f"- {r}" for r in a["reasons"]],
    ]
    if a.get("others"):
        lines += ["", "Next best offers:"]
        for o in a["others"][:3]:
            extra = f", promo: {o['promo']}" if o.get("promo") else ""
            gnote = GOOGLE_NOTE if o.get("source") == "google" else ""
            lines.append(f"- {o['store']}{gnote}: {money(o['effective'])} total ({money(o['price'])} before shipping/cash back){extra}")
            lines.append(f"  {o['url']}")
    lines += ["", "Check the price and size on the page before you buy."]
    return subject, "\n".join(lines)


def hunt_email_for(a):
    ds = a["deals"]
    if len(ds) == 1:
        d = ds[0]
        subject = f"Deal: {round(d['pct_off'])}% off {d['product']} at {d['store']}"
    else:
        subject = f"{len(ds)} deals: {a['name']}"
    lines = [a["name"] + (f" (size {a['size']})" if a.get("size") else ""), ""]
    for n, d in enumerate(ds, 1):
        lines += [
            f"{n}. {d['product']}",
            f"   Store: {d['store']}" + (GOOGLE_NOTE if d.get("source") == "google" else ""),
            f"   Price: {money(d['price'])}  (was {money(d['regular'])}, {round(d['pct_off'])}% off)",
        ]
        if d.get("shipping") is not None or d.get("ship_note"):
            lines.append(f"   Shipping to Charlottetown: {ship_line(d)}")
        if d.get("cashback_pct"):
            lines.append(f"   Cash back: {cb_line(d)}")
        if d.get("promo"):
            lines.append(f"   Promo: {d['promo']}")
        lines += [f"   Link: {d['url']}", ""]
    lines.append("Check the price and size on the page before you buy.")
    return subject, "\n".join(lines)


def main():
    dry = "--dry-run" in sys.argv
    user = os.environ.get("GMAIL_USER", "").strip()
    pw = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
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
        server.login(user, pw)

    def send(to, subject, body):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = user, to, subject
        m.set_content(body)
        server.send_message(m)

    failed = 0
    try:
        for a in due:
            subject, body = email_for(a)
            if dry:
                print("---- EMAIL ----\nSubject:", subject, "\n\n" + body)
                continue
            try:
                send(to_email, subject, body)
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
