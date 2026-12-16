#!/usr/bin/env python3
"""Send price-drop alerts (email + optional text via carrier email-to-SMS). Stdlib only.

Env: GMAIL_USER, GMAIL_APP_PASSWORD, ALERT_EMAIL_TO, ALERT_SMS_TO.
Missing GMAIL_USER / GMAIL_APP_PASSWORD -> prints a note and exits 0.
  python3 .github/deal-finder/notify.py [--dry-run]
"""
import os, smtplib, ssl, sys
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


def email_for(a):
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


def sms_for(a):
    msg = f"{a['name']} {money(a['effective'])} at {a['store']} {a['url']}"
    if len(msg) >= 140:
        short = a["name"][:max(10, 139 - len(f" {money(a['effective'])} at {a['store']} {a['url']}"))]
        msg = f"{short} {money(a['effective'])} at {a['store']} {a['url']}"
    return msg[:139]


def main():
    dry = "--dry-run" in sys.argv
    user = os.environ.get("GMAIL_USER", "").strip()
    pw = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
    to_email = os.environ.get("ALERT_EMAIL_TO", "").strip()
    to_sms = os.environ.get("ALERT_SMS_TO", "").strip()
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
            sms = sms_for(a) if to_sms or dry else None
            if dry:
                print("---- EMAIL ----\nSubject:", subject, "\n\n" + body)
                if sms:
                    print("---- SMS (%d chars) ----\n%s" % (len(sms), sms))
                continue
            try:
                send(to_email, subject, body)
                if to_sms:
                    try:
                        send(to_sms, "", sms)
                    except Exception as e:  # text is best effort
                        print(f"SMS failed for {a['item']}: {type(e).__name__}")
                sent = deals.load(deals.ALERTS, {})
                sent[a["item"]] = {"price": a["effective"], "ts": datetime.now().isoformat(timespec="seconds")}
                deals.save(deals.ALERTS, sent)  # same as: deals.py mark-alerted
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
