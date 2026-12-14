import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import quote

import requests
import telebot
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN", "")
TP_TOKEN = os.environ.get("TP_TOKEN", "")
TP_MARKER = os.environ.get("TP_MARKER", "")  # партнёрский маркер, необязательно
bot = telebot.TeleBot(TOKEN)

CITIES = {
    "Москва": "MOW", "Санкт-Петербург": "LED", "Минск": "MSQ",
    "Алматы": "ALA", "Киев": "IEV", "Ереван": "EVN",
}
CURRENCIES = ["₽", "€", "$"]
RATES = {"₽": 1, "€": 100, "$": 90}  # примерный курс к рублю
PER_PAGE = 3
CACHE_TTL = 6 * 3600

TAGS = [
    ("море", "🌊 Море"), ("жара", "☀️ Жара"), ("холод", "❄️ Холод"),
    ("горы", "🏔 Горы"), ("фрукты", "🥭 Фрукты"), ("экзотика", "🦜 Экзотика"),
    ("животные", "🐘 Животные"), ("рыбы", "🐠 Подводный мир"), ("уют", "☕ Уют"),
    ("история", "🏛 История"), ("еда", "🍜 Еда"), ("природа", "🌿 Природа"),
]
TAG_NAMES = dict(TAGS)

# (название, для поиска, IATA, перелёт ₽/чел (оценка), сутки ₽/чел, сезон, описание, теги)
RAW = [
    ("Сочи, Россия", "Сочи", "AER", 12000, 5000, "май–октябрь", "Море, горы и субтропики в одной поездке", "море жара горы фрукты природа еда"),
    ("Красная Поляна, Россия", "Красная Поляна", "AER", 12000, 6000, "декабрь–март", "Горнолыжный курорт и уютные кафе", "холод горы уют природа"),
    ("Мурманск, Россия", "Мурманск", "MMK", 15000, 5000, "сентябрь–март", "Северное сияние и заполярная природа", "холод экзотика природа"),
    ("Байкал, Россия", "Иркутск", "IKT", 20000, 5000, "февраль–март, июль–август", "Прозрачный лёд или тайга и нерпы", "холод природа животные экзотика"),
    ("Камчатка, Россия", "Петропавловск-Камчатский", "PKC", 45000, 9000, "июль–сентябрь", "Вулканы, гейзеры и медведи", "природа животные горы экзотика"),
    ("Алтай, Россия", "Горно-Алтайск", "RGK", 15000, 4500, "июнь–сентябрь", "Горные озёра и бескрайние просторы", "горы природа уют"),
    ("Ереван, Армения", "Ереван", "EVN", 14000, 4500, "апрель–июнь, сентябрь–октябрь", "Розовый город, коньяк и абрикосы", "горы фрукты история еда уют"),
    ("Тбилиси, Грузия", "Тбилиси", "TBS", 15000, 4500, "апрель–октябрь", "Старый город, вино и хинкали", "история еда горы уют"),
    ("Батуми, Грузия", "Батуми", "BUS", 15000, 5000, "июнь–сентябрь", "Море, горы и ботанический сад", "море жара горы фрукты еда"),
    ("Анталья, Турция", "Анталья", "AYT", 18000, 6000, "май–октябрь", "Пляжи, море и отдых «всё включено»", "море жара фрукты еда"),
    ("Стамбул, Турция", "Стамбул", "IST", 20000, 6000, "апрель–июнь, сентябрь–ноябрь", "Мечети, базары и закаты над Босфором", "история еда"),
    ("Каппадокия, Турция", "Невшехир", "NAV", 22000, 6500, "апрель–июнь, сентябрь", "Полёты на шарах и пещерные отели", "экзотика история природа уют"),
    ("Хургада, Египет", "Хургада", "HRG", 30000, 5000, "круглый год", "Коралловые рифы и дайвинг", "море жара рыбы"),
    ("Каир и пирамиды, Египет", "Каир", "CAI", 30000, 5000, "октябрь–апрель", "Пирамиды, музеи и восточные базары", "история жара экзотика"),
    ("Дубай, ОАЭ", "Дубай", "DXB", 35000, 9000, "ноябрь–март", "Небоскрёбы, пустыня и пляжи", "жара море экзотика еда"),
    ("Иордания: Петра и Акаба", "Амман", "AMM", 40000, 7000, "март–май, октябрь", "Город в скале и Красное море", "история море жара рыбы экзотика"),
    ("Марокко", "Марракеш", "RAK", 35000, 5500, "март–май, сентябрь–ноябрь", "Медины, специи и Атлас", "история еда экзотика жара горы"),
    ("Мальдивы", "Мале", "MLE", 80000, 15000, "ноябрь–апрель", "Бунгало над водой, рифы и скаты", "море жара рыбы экзотика животные"),
    ("Шри-Ланка", "Коломбо", "CMB", 55000, 6000, "декабрь–март (юг)", "Слоны, чайные горы и сёрфинг", "море жара фрукты экзотика животные горы природа"),
    ("Пхукет, Таиланд", "Пхукет", "HKT", 55000, 6500, "ноябрь–апрель", "Острова, снорклинг и уличная еда", "море жара фрукты экзотика рыбы еда"),
    ("Чиангмай, Таиланд", "Чиангмай", "CNX", 55000, 4500, "ноябрь–февраль", "Храмы, заповедники слонов и горы севера", "горы животные экзотика история природа еда фрукты"),
    ("Нячанг, Вьетнам", "Нячанг", "CXR", 50000, 5000, "февраль–август", "Пляжи и дайвинг по доступным ценам", "море жара фрукты рыбы экзотика еда"),
    ("Ханой и Халонг, Вьетнам", "Ханой", "HAN", 50000, 4500, "октябрь–апрель", "Бухта с тысячей скал и вкуснейшая еда", "история еда природа экзотика"),
    ("Бали, Индонезия", "Бали", "DPS", 65000, 6500, "апрель–октябрь", "Рисовые террасы, сёрф и храмы", "море жара фрукты экзотика горы рыбы природа еда"),
    ("Комодо, Индонезия", "Лабуан-Баджо", "LBJ", 75000, 9000, "апрель–декабрь", "Драконы Комодо и дайвинг с манта-скатами", "животные рыбы море жара экзотика природа"),
    ("Занзибар, Танзания", "Занзибар", "ZNZ", 70000, 7000, "июнь–октябрь, декабрь–февраль", "Белые пляжи и плантации специй", "море жара фрукты экзотика рыбы"),
    ("Сафари, Танзания", "Килиманджаро", "JRO", 85000, 13000, "июнь–октябрь", "Серенгети: львы, слоны и жирафы", "животные жара экзотика природа"),
    ("Масаи-Мара, Кения", "Найроби", "NBO", 85000, 12000, "июль–октябрь", "Великая миграция антилоп", "животные жара экзотика природа"),
    ("Маврикий", "Маврикий", "MRU", 85000, 12000, "май–декабрь", "Лагуны, водопады и ром", "море жара фрукты рыбы экзотика"),
    ("Сейшелы", "Сейшелы", "SEZ", 95000, 15000, "апрель–октябрь", "Гранитные пляжи и гигантские черепахи", "море жара рыбы животные экзотика"),
    ("Мадагаскар", "Антананариву", "TNR", 90000, 7000, "апрель–ноябрь", "Лемуры, баобабы и дикая природа", "животные экзотика природа жара"),
    ("Куба, Варадеро", "Варадеро", "VRA", 90000, 8000, "ноябрь–апрель", "Ретро-автомобили, сигары и пляжи", "море жара фрукты экзотика история"),
    ("Доминикана", "Пунта-Кана", "PUJ", 90000, 9000, "декабрь–апрель", "Пальмы, белый песок и коралловые рифы", "море жара фрукты рыбы экзотика"),
    ("Канкун, Мексика", "Канкун", "CUN", 95000, 10000, "ноябрь–апрель", "Пирамиды майя, сеноты и море", "море жара история рыбы экзотика еда"),
    ("Коста-Рика", "Сан-Хосе Коста-Рика", "SJO", 100000, 9000, "декабрь–апрель", "Джунгли, ленивцы и вулканы", "животные природа экзотика жара фрукты горы"),
    ("Галапагосы, Эквадор", "Галапагосы", "GPS", 130000, 18000, "июнь–ноябрь", "Гигантские черепахи и морские игуаны", "животные рыбы море экзотика природа"),
    ("Лапландия, Финляндия", "Рованиеми", "RVN", 30000, 10000, "декабрь–март", "Олени, хаски, сауна и северное сияние", "холод уют животные экзотика природа"),
    ("Исландия", "Рейкьявик", "KEF", 45000, 12000, "сентябрь–март", "Гейзеры, ледники и северное сияние", "холод природа горы экзотика"),
    ("Тромсё, Норвегия", "Тромсё", "TOS", 40000, 12000, "ноябрь–март", "Сияние, киты и фьорды", "холод природа экзотика животные"),
    ("Швейцарские Альпы", "Цюрих", "ZRH", 40000, 14000, "декабрь–март, июль–август", "Шале, фондю и горные поезда", "горы холод уют природа еда"),
    ("Австрийские Альпы", "Зальцбург", "SZG", 35000, 10000, "декабрь–март", "Глинтвейн, лыжи и сказочные деревни", "горы холод уют история еда"),
    ("Рим и Флоренция, Италия", "Рим", "ROM", 35000, 9000, "апрель–июнь, сентябрь–октябрь", "Античность, Ренессанс и паста", "история еда"),
    ("Барселона, Испания", "Барселона", "BCN", 35000, 9000, "май–октябрь", "Гауди, пляж и тапас", "море жара история еда"),
    ("Крит, Греция", "Ираклион", "HER", 35000, 8000, "май–октябрь", "Древние дворцы, пляжи и оливки", "море жара история еда фрукты"),
    ("Япония", "Токио", "TYO", 70000, 12000, "март–май, октябрь–ноябрь", "Храмы, сакура и невероятная кухня", "история еда горы экзотика природа уют"),
    ("Трек к Эвересту, Непал", "Катманду", "KTM", 60000, 4500, "март–май, октябрь–ноябрь", "Дорога к подножию высочайшей горы", "горы природа экзотика холод"),
]
PLACES = [
    dict(title=t, q=q, iata=i, flight=f, day=d, season=s, desc=ds, tags=set(tg.split()))
    for t, q, i, f, d, s, ds, tg in RAW
]

PATTERNS = {
    "море": r"\bмор(е|я|ю|ем|ск)|пляж|океан|остров",
    "жара": r"\bжар|\bтепло\b|тепл\w+ погод|солнц|\bлет(о|ом|н)|тропик",
    "холод": r"холод|снег|зим|мороз|прохладн|север|ледник",
    "горы": r"\bгор(ы|у|а|ам|ах|ами|н)",
    "фрукты": r"фрукт|манго|ананас",
    "экзотика": r"экзот|необычн|диков",
    "животные": r"животн|сафари|слон|\bлев\b|жираф|обезьян|зверь|зверей|ленив|дракон|черепах",
    "рыбы": r"рыб|дайв|снорк|подводн|коралл|\bриф|нырят",
    "уют": r"какао|уют|камин|\bтих|спокойн|релакс|расслаб|\bтепл(ое|ый|ая)",
    "история": r"истори|музе|архитектур|древн|храм|замок|город",
    "еда": r"\bед[аыуе]\b|кухн|гастро|\bвино|вкусн|рестор",
    "природа": r"природ|\bлес|джунгл|водопад|озер|вулкан|национальн",
}

users = {}


def U(uid):
    return users.setdefault(uid, {
        "city": None, "cur": None, "tags": set(), "exclude": set(),
        "people": 1, "days": 7, "budget": None, "page": 0, "flow": "start",
        "results": [],
    })


# ---------- живые цены Aviasales ----------
_cache = {}


def fetch_price(origin, dest):
    """Минимальная цена билета туда-обратно в рублях из кеша Aviasales или None."""
    if not TP_TOKEN or origin == dest:
        return None
    key = (origin, dest)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]
    try:
        r = requests.get(
            "https://api.travelpayouts.com/aviasales/v3/prices_for_dates",
            params={
                "origin": origin, "destination": dest, "currency": "rub",
                "one_way": "false", "sorting": "price", "limit": 1, "unique": "false",
            },
            headers={"X-Access-Token": TP_TOKEN},
            timeout=7,
        )
        if r.status_code != 200:
            print("TP error", origin, dest, r.status_code, r.text[:150])
            return None
        data = r.json().get("data") or []
        res = None
        if data:
            d = data[0]
            res = {
                "price": float(d["price"]),
                "date": (d.get("departure_at") or "")[:10],
                "link": d.get("link"),
            }
        _cache[key] = (time.time(), res)
        return res
    except Exception as e:
        print("TP exception", origin, dest, repr(e)[:150])
        return None


# ---------- разбор текста ----------
def parse_query(text):
    low = text.lower().replace("ё", "е")
    people = days = budget = None

    m = re.search(r"(\d+)\s*(?:чел|персон|взросл|друз)", low)
    if m:
        people = int(m.group(1))
        low = low.replace(m.group(0), " ")
    else:
        for pat, n in ((r"вдво|на двои", 2), (r"втро|на трои", 3),
                       (r"вчетвер|на четверы", 4), (r"\b(один|одна|соло)\b", 1)):
            if re.search(pat, low):
                people = n
                break

    m = re.search(r"(\d+)\s*(?:дн|сут|ноч)", low)
    if m:
        days = int(m.group(1))
        low = low.replace(m.group(0), " ")
    else:
        m = re.search(r"(\d+)\s*нед", low)
        if m:
            days = int(m.group(1)) * 7
            low = low.replace(m.group(0), " ")
        elif "две недел" in low:
            days = 14
        elif "недел" in low:
            days = 7
        elif "выходн" in low:
            days = 3
        elif "месяц" in low:
            days = 30

    m = re.search(r"(\d[\d ]*(?:[.,]\d+)?)\s*(к|k|тыс|млн)?(?![а-яa-z])", low)
    if m:
        num = float(m.group(1).replace(" ", "").replace(",", "."))
        mult = {"к": 1000, "k": 1000, "тыс": 1000, "млн": 1000000}.get(m.group(2), 1)
        if num * mult >= 1000:
            budget = int(num * mult)

    tags = {t for t, pat in PATTERNS.items() if re.search(pat, low)}
    exclude = set()
    if re.search(r"без жар|не жарк|нежарк|не хочу жар", low):
        exclude.add("жара")
        tags.discard("жара")
    if re.search(r"без холод|не холодн|нехолодн", low):
        exclude.add("холод")
        tags.discard("холод")

    return dict(people=people, days=days, budget=budget, tags=tags, exclude=exclude)


# ---------- подбор ----------
def fmt_money(rub, cur):
    v = rub / RATES[cur]
    step = 1000 if cur == "₽" else 10
    return f"{int(round(v / step) * step):,}".replace(",", " ") + " " + cur


def compute_results(u):
    origin = CITIES[u["city"]]
    budget_rub = u["budget"] * RATES[u["cur"]]
    people, days = u["people"], u["days"]

    cands = []
    for p in PLACES:
        if p["tags"] & u["exclude"] or p["iata"] == origin:
            continue
        score = len(u["tags"] & p["tags"])
        if u["tags"] and score == 0:
            continue
        est = people * (p["flight"] + p["day"] * days)
        cands.append((score, est, p))
    cands.sort(key=lambda c: (-c[0], c[1]))

    near = [c for c in cands if c[1] <= budget_rub * 1.6][:12]

    prices = {}
    if TP_TOKEN and near:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {c[2]["iata"]: ex.submit(fetch_price, origin, c[2]["iata"]) for c in near}
            for code, f in futs.items():
                try:
                    prices[code] = f.result(timeout=20)
                except Exception:
                    prices[code] = None

    results = []
    for score, est, p in near:
        real = prices.get(p["iata"])
        flight = real["price"] if real else p["flight"]
        total = people * (flight + p["day"] * days)
        if total <= budget_rub:
            results.append(dict(score=score, total=total, p=p, real=real, flight=flight))
    results.sort(key=lambda r: (-r["score"], r["total"]))

    cheapest = None
    if cands:
        c = min(cands, key=lambda c: c[1])
        cheapest = (c[2], c[1])
    return results, cheapest


def make_links(origin, p, real, people):
    ht = "https://www.booking.com/searchresults.html?ss=" + quote(p["q"]) + f"&group_adults={people}"
    if real and real.get("link"):
        fl = "https://www.aviasales.ru" + real["link"]
        if TP_MARKER:
            fl += ("&" if "?" in fl else "?") + "marker=" + quote(TP_MARKER)
    else:
        fl = "https://www.google.com/travel/flights?q=" + quote(f"Flights from {origin} to {p['q']}")
    return escape(fl), escape(ht)


def main_kb(more):
    kb = types.InlineKeyboardMarkup(row_width=2)
    if more:
        kb.add(types.InlineKeyboardButton("🔄 Ещё варианты", callback_data="more"))
    kb.add(
        types.InlineKeyboardButton("🏷 Желания", callback_data="retag"),
        types.InlineKeyboardButton("⚙️ Настройки", callback_data="settings"),
    )
    return kb


def render(u):
    cur = u["cur"]
    results = u["results"]
    budget_txt = f"{u['budget']:,}".replace(",", " ") + " " + cur
    head = f"👥 {u['people']} чел. · 📅 {u['days']} дн. · 💰 {budget_txt}\n"
    wishes = ", ".join(TAG_NAMES[t] for t, _ in TAGS if t in u["tags"]) or "любые"
    head += f"Желания: {wishes}\n\n"

    if not results:
        text = head + "Под такой бюджет ничего не нашёл 😔\n"
        ch = u.get("cheapest")
        if ch:
            p, total = ch
            text += f"Ближайший вариант: <b>{p['title']}</b>, ~{fmt_money(total, cur)}.\n"
        text += "\nМожно увеличить бюджет, сократить дни или убрать часть желаний."
        return text, main_kb(False)

    pages = (len(results) + PER_PAGE - 1) // PER_PAGE
    page = u["page"] % pages
    u["page"] = page
    items = results[page * PER_PAGE:(page + 1) * PER_PAGE]

    lines = [head]
    for r in items:
        p, real = r["p"], r["real"]
        fl, ht = make_links(u["city"], p, real, u["people"])
        match = ", ".join(TAG_NAMES[t] for t, _ in TAGS if t in (u["tags"] & p["tags"]))
        stay = u["people"] * p["day"] * u["days"]
        block = (
            f"<b>{p['title']}</b>\n"
            f"💵 ~{fmt_money(r['total'], cur)} за всё\n"
        )
        if real:
            when = ""
            if real["date"]:
                y, mo, d = real["date"].split("-")
                when = f", вылет {d}.{mo}"
            block += f"✈️ билеты от {fmt_money(real['price'] * u['people'], cur)} (цена Aviasales{when})\n"
        else:
            block += f"✈️ билеты ~{fmt_money(r['flight'] * u['people'], cur)} (примерно)\n"
        block += f"🏨 жильё и еда ~{fmt_money(stay, cur)}\n"
        block += f"🗓 Лучшее время: {p['season']}\n{p['desc']}\n"
        if match:
            block += f"✔ Совпало: {match}\n"
        block += f"✈️ <a href=\"{fl}\">Билеты</a> · 🏨 <a href=\"{ht}\">Отели</a>\n"
        lines.append(block)
    lines.append(
        f"Вариант {page + 1} из {pages}. Цены билетов берутся из поисков других людей "
        "и могут устареть, жильё и еда ориентировочные. Точные цены смотри по ссылкам."
    )
    return "\n".join(lines), main_kb(pages > 1)


def send_results(chat_id, u):
    wait = bot.send_message(chat_id, "🔎 Ищу варианты и актуальные цены...")
    u["page"] = 0
    u["results"], u["cheapest"] = compute_results(u)
    text, kb = render(u)
    try:
        bot.delete_message(chat_id, wait.message_id)
    except Exception:
        pass
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


# ---------- клавиатуры ----------
def city_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(*[types.InlineKeyboardButton(c, callback_data="city:" + c) for c in CITIES])
    return kb


def cur_kb():
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(*[types.InlineKeyboardButton(c, callback_data="cur:" + c) for c in CURRENCIES])
    return kb


def tags_kb(selected):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(*[
        types.InlineKeyboardButton(("✔ " if t in selected else "") + label, callback_data="tag:" + t)
        for t, label in TAGS
    ])
    kb.add(
        types.InlineKeyboardButton("🧹 Сбросить", callback_data="reset"),
        types.InlineKeyboardButton("✅ Готово", callback_data="done"),
    )
    return kb


BUDGET_ASK = (
    "💰 Какой общий бюджет на поездку?\n"
    "Можно сразу добавить людей и дни, например:\n"
    "300к, 2 человека, 10 дней\n\n"
    "Если не укажешь, посчитаю на 1 человека и 7 дней."
)


# ---------- команды ----------
@bot.message_handler(commands=["start"])
def cmd_start(m):
    users.pop(m.from_user.id, None)
    U(m.from_user.id)
    bot.send_message(m.chat.id, "✈️ Привет! Я MoodTrip: подберу поездку под твоё настроение и бюджет.\nОткуда полетим?", reply_markup=city_kb())


@bot.message_handler(commands=["settings"])
def cmd_settings(m):
    U(m.from_user.id)["flow"] = "settings"
    bot.send_message(m.chat.id, "Выбери город вылета:", reply_markup=city_kb())


@bot.message_handler(commands=["help"])
def cmd_help(m):
    bot.send_message(
        m.chat.id,
        "Просто напиши, чего хочешь, например:\n"
        "«300к, на двоих, 10 дней, море, фрукты, без жары»\n\n"
        "/start: начать заново\n/settings: город и валюта",
    )


@bot.message_handler(commands=["tp"])
def cmd_tp(m):
    """Проверка живых цен: Москва → Сочи."""
    if not TP_TOKEN:
        bot.send_message(m.chat.id, "TP_TOKEN не задан в Render.")
        return
    res = fetch_price("MOW", "AER")
    if res:
        bot.send_message(m.chat.id, f"Цены работают ✅ Москва → Сочи от {int(res['price'])} ₽ ({res['date']})")
    else:
        bot.send_message(m.chat.id, "Цена не пришла. Смотри логи Render (строка «TP error»).")


# ---------- кнопки ----------
@bot.callback_query_handler(func=lambda c: c.data.startswith("city:"))
def pick_city(c):
    U(c.from_user.id)["city"] = c.data[5:]
    bot.answer_callback_query(c.id)
    bot.send_message(c.message.chat.id, "В какой валюте считаем бюджет?", reply_markup=cur_kb())


@bot.callback_query_handler(func=lambda c: c.data.startswith("cur:"))
def pick_cur(c):
    u = U(c.from_user.id)
    u["cur"] = c.data[4:]
    bot.answer_callback_query(c.id)
    if u["flow"] == "start":
        u["flow"] = "done"
        bot.send_message(c.message.chat.id, "Что хочется от поездки? Нажимай кнопки (можно несколько) или просто напиши словами.", reply_markup=tags_kb(u["tags"]))
    else:
        bot.send_message(c.message.chat.id, "Сохранил ✅ Напиши новый запрос или нажми /start.")


@bot.callback_query_handler(func=lambda c: c.data.startswith("tag:"))
def toggle_tag(c):
    u = U(c.from_user.id)
    t = c.data[4:]
    u["tags"].symmetric_difference_update({t})
    bot.answer_callback_query(c.id)
    try:
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=tags_kb(u["tags"]))
    except Exception:
        pass


@bot.callback_query_handler(func=lambda c: c.data == "reset")
def reset_tags(c):
    u = U(c.from_user.id)
    u["tags"].clear()
    u["exclude"].clear()
    bot.answer_callback_query(c.id, "Сброшено")
    try:
        bot.edit_message_reply_markup(c.message.chat.id, c.message.message_id, reply_markup=tags_kb(u["tags"]))
    except Exception:
        pass


@bot.callback_query_handler(func=lambda c: c.data == "done")
def tags_done(c):
    u = U(c.from_user.id)
    bot.answer_callback_query(c.id)
    if u["budget"] is None:
        bot.send_message(c.message.chat.id, BUDGET_ASK)
    else:
        send_results(c.message.chat.id, u)


@bot.callback_query_handler(func=lambda c: c.data == "more")
def more(c):
    u = U(c.from_user.id)
    bot.answer_callback_query(c.id)
    if u["budget"] is None or not u["cur"] or not u["results"]:
        return
    u["page"] += 1
    text, kb = render(u)
    try:
        bot.edit_message_text(text, c.message.chat.id, c.message.message_id,
                              parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)
    except Exception:
        pass


@bot.callback_query_handler(func=lambda c: c.data == "retag")
def retag(c):
    u = U(c.from_user.id)
    bot.answer_callback_query(c.id)
    bot.send_message(c.message.chat.id, "Выбери желания и нажми «Готово»:", reply_markup=tags_kb(u["tags"]))


@bot.callback_query_handler(func=lambda c: c.data == "settings")
def settings_btn(c):
    U(c.from_user.id)["flow"] = "settings"
    bot.answer_callback_query(c.id)
    bot.send_message(c.message.chat.id, "Выбери город вылета:", reply_markup=city_kb())


# ---------- обычный текст ----------
@bot.message_handler(func=lambda m: True)
def free_text(m):
    u = U(m.from_user.id)
    if not u["city"] or not u["cur"]:
        bot.send_message(m.chat.id, "Сначала настроим всё: нажми /start")
        return
    q = parse_query(m.text or "")
    if q["people"]:
        u["people"] = q["people"]
    if q["days"]:
        u["days"] = q["days"]
    if q["budget"]:
        u["budget"] = q["budget"]
    u["tags"] |= q["tags"]
    u["exclude"] |= q["exclude"]
    if u["budget"] is None:
        bot.send_message(m.chat.id, "Не вижу бюджет 🤔\n" + BUDGET_ASK)
        return
    send_results(m.chat.id, u)


try:
    bot.set_my_commands([
        types.BotCommand("start", "Начать заново"),
        types.BotCommand("settings", "Город и валюта"),
        types.BotCommand("help", "Помощь"),
    ])
except Exception:
    pass


# ---------- мини-сервер для Render и UptimeRobot ----------
class Ping(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"MoodTrip OK")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


def run_web():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), Ping).serve_forever()


threading.Thread(target=run_web, daemon=True).start()
print("MoodTrip запущен")
bot.infinity_polling(skip_pending=True)