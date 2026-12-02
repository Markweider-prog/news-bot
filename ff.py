import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TOKEN = os.environ["TG_TOKEN"]
CHAT_ID = os.environ["TG_CHAT_ID"]
MODE = os.environ.get("MODE", "alert")

FEED = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
IMPACTS = {"High", "Medium"}
CURRENCIES = set()
TZ = ZoneInfo(os.environ.get("TZ_NAME", "Europe/Moscow"))
ALERT_WINDOW_MIN = 45
SENT_FILE = "ff_sent.json"
ICON = {"High": "🔴", "Medium": "🟠", "Low": "🟡"}


def load_sent():
    try:
        with open(SENT_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def fetch_events():
    req = urllib.request.Request(FEED, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    events = []
    for e in data:
        if e.get("impact") not in IMPACTS:
            continue
        if CURRENCIES and e.get("country") not in CURRENCIES:
            continue
        try:
            when = datetime.fromisoformat(e["date"]).astimezone(TZ)
        except (KeyError, ValueError):
            continue
        events.append((when, e))
    events.sort(key=lambda x: x[0])
    return events


def line(when, e):
    fc = e.get("forecast") or "—"
    pv = e.get("previous") or "—"
    return (
        f"{ICON.get(e['impact'], '')} {when:%H:%M} · {e['country']} · {e['title']}\n"
        f"    прогноз: {fc} · пред.: {pv}"
    )


def send(text):
    data = urllib.parse.urlencode(
        {"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": "true"}
    ).encode()
    urllib.request.urlopen(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data, timeout=20
    )


def main():
    try:
        events = fetch_events()
    except Exception as ex:
        print(f"Ошибка загрузки календаря: {ex}")
        return
    now = datetime.now(TZ)

    if MODE in ("digest", "tomorrow", "week"):
        today = now.date()
        if MODE == "digest":
            days, title = [today], "сегодня"
        elif MODE == "tomorrow":
            days, title = [today + timedelta(days=1)], "завтра"
        else:
            days, title = sorted({w.date() for w, _ in events if w.date() >= today}), "на неделю"
        blocks = []
        for d in days:
            rows = [line(w, e) for w, e in events if w.date() == d]
            if rows:
                blocks.append(f"📅 {d:%a %d.%m}\n" + "\n".join(rows))
        if not blocks:
            send(f"📅 Важных событий {title} нет")
            return
        buf = f"Календарь {title} (время {TZ.key})"
        for b in blocks:
            if len(buf) + len(b) + 2 > 3800:
                send(buf)
                buf = ""
            buf += ("\n\n" if buf else "") + b
        send(buf)
        return

    sent = load_sent()
    for when, e in events:
        mins = (when - now).total_seconds() / 60
        key = f"{e['date']}|{e['country']}|{e['title']}"
        if 0 <= mins <= ALERT_WINDOW_MIN and key not in sent:
            send(f"⏰ Скоро ({int(mins)} мин):\n{line(when, e)}")
            sent.append(key)
    cutoff = (now - timedelta(days=8)).isoformat()
    sent = [k for k in sent if k.split("|")[0] >= cutoff[:10]]
    with open(SENT_FILE, "w", encoding="utf-8") as f:
        json.dump(sent[-300:], f, ensure_ascii=False)


if __name__ == "__main__":
    main()
