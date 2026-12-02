"""Календарь Forex Factory -> Telegram.

MODE=alert  (по умолчанию): предупреждение о важных событиях, которые начнутся в ближайшие минуты.
MODE=digest / tomorrow / week: сводка на сегодня / завтра / неделю.
"""
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TOKEN = os.environ["TG_TOKEN"]
CHAT_ID = os.environ["TG_CHAT_ID"]
MODE = os.environ.get("MODE", "alert")

FEED = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
IMPACTS = {"High", "Medium"}       # оставьте {"High"}, если нужно меньше событий
CURRENCIES = set()                 # например {"USD", "EUR", "GBP"}; пусто = все
TZ = ZoneInfo(os.environ.get("TZ_NAME", "Europe/Moscow"))
ALERT_WINDOW_MIN = 15              # за сколько минут предупреждать
SENT_FILE = "ff_sent.json"
ICON = {"High": "🔴", "Medium": "🟠", "Low": "🟡"}

WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
FLAG = {"USD": "🇺🇸", "EUR": "🇪🇺", "GBP": "🇬🇧", "JPY": "🇯🇵", "AUD": "🇦🇺",
        "CAD": "🇨🇦", "CHF": "🇨🇭", "NZD": "🇳🇿", "CNY": "🇨🇳"}

# Словарь перевода: что не найдено, остаётся по-английски.
# Свои фразы добавляйте сюда в формате "English": "Русский".
TR = {
    "Non-Farm Employment Change": "Прирост занятости вне с/х (NFP)",
    "Unemployment Claims": "Заявки на пособие по безработице",
    "Unemployment Rate": "Уровень безработицы",
    "Employment Change": "Изменение занятости",
    "Average Hourly Earnings": "Средняя почасовая оплата",
    "Federal Funds Rate": "Ставка ФРС",
    "FOMC Statement": "Заявление FOMC",
    "FOMC Meeting Minutes": "Протокол FOMC",
    "FOMC Press Conference": "Пресс-конференция FOMC",
    "Official Bank Rate": "Ставка Банка Англии",
    "Main Refinancing Rate": "Ставка рефинансирования ЕЦБ",
    "Monetary Policy Statement": "Заявление по денежно-кредитной политике",
    "Monetary Policy Report": "Доклад по денежно-кредитной политике",
    "Monetary Policy Meeting Minutes": "Протокол заседания по ДКП",
    "Policy Rate": "Ключевая ставка",
    "Cash Rate": "Ключевая ставка",
    "Overnight Rate": "Ставка овернайт",
    "Rate Statement": "Заявление по ставке",
    "Interest Rate Decision": "Решение по ставке",
    "Press Conference": "Пресс-конференция",
    "Core CPI": "Базовая инфляция (ИПЦ)",
    "Core PCE Price Index": "Базовый индекс цен PCE",
    "Core PPI": "Базовый ИЦП",
    "CPI": "Инфляция (ИПЦ)",
    "PPI": "Цены производителей (ИЦП)",
    "GDP": "ВВП",
    "Core Retail Sales": "Розничные продажи (базовые)",
    "Retail Sales": "Розничные продажи",
    "Trade Balance": "Торговый баланс",
    "Current Account": "Счёт текущих операций",
    "Manufacturing PMI": "PMI обрабатывающей промышленности",
    "Services PMI": "PMI сферы услуг",
    "Composite PMI": "Композитный PMI",
    "Consumer Confidence": "Потребительское доверие",
    "Consumer Sentiment": "Потребительские настроения",
    "Business Confidence": "Деловое доверие",
    "Industrial Production": "Промышленное производство",
    "Building Permits": "Разрешения на строительство",
    "Housing Starts": "Начато строительство жилья",
    "Existing Home Sales": "Продажи жилья на вторичном рынке",
    "New Home Sales": "Продажи нового жилья",
    "Durable Goods Orders": "Заказы на товары длительного пользования",
    "Factory Orders": "Заказы промышленности",
    "Crude Oil Inventories": "Запасы нефти",
    "Natural Gas Storage": "Запасы газа",
    "Bank Holiday": "Банковский выходной",
    "Flash": "предв.",
    "Prelim": "предв.",
    "Final": "финал.",
    "German": "Германия:",
    "French": "Франция:",
    "Italian": "Италия:",
    "Spanish": "Испания:",
    "Chinese": "Китай:",
    "President": "президент",
    "Governor": "управляющий",
    "Chair": "глава",
    "ECB": "ЕЦБ",
    "Fed": "ФРС",
    "BOE": "Банк Англии",
    "BOJ": "Банк Японии",
    "BOC": "Банк Канады",
    "RBA": "РБА",
    "SNB": "ШНБ",
    "m/m": "м/м",
    "q/q": "кв/кв",
    "y/y": "г/г",
}
_TR_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(re.escape(k) for k in sorted(TR, key=len, reverse=True)) + r")(?![A-Za-z])"
)


def ru(title):
    speaker = title.endswith(" Speaks") or title.endswith(" Testifies")
    if speaker:
        title = title.rsplit(" ", 1)[0]
    out = _TR_RE.sub(lambda m: TR[m.group(1)], title)
    return ("Выступает: " + out) if speaker else out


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
        f"{ICON.get(e['impact'], '')} {when:%H:%M} · {FLAG.get(e['country'], '')} {e['country']} · {ru(e['title'])}\n"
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
                blocks.append(f"📅 {WEEKDAYS[d.weekday()]} {d:%d.%m}\n" + "\n".join(rows))
        if not blocks:
            send(f"📅 Важных событий {title} нет")
            return
        header = f"Календарь {title} (время {TZ.key})"
        buf = header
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
    # чистим старое
    cutoff = (now - timedelta(days=8)).isoformat()
    sent = [k for k in sent if k.split("|")[0] >= cutoff[:10]]
    with open(SENT_FILE, "w", encoding="utf-8") as f:
        json.dump(sent[-300:], f, ensure_ascii=False)


if __name__ == "__main__":
    main()
