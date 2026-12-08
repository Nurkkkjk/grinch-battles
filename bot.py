"""GRINCH BATTLES: сервер игры + Telegram-бот в одном файле.
Все балансы, призы и броски считаются здесь, на сервере (SQLite)."""
import asyncio, os, json, hmac, hashlib, math, time, random, sqlite3
from collections import deque
from pathlib import Path
from urllib.parse import parse_qsl
from aiohttp import web, ClientSession

BASE = Path(__file__).parent
TOKEN = os.getenv("BOT_TOKEN", "")                     # токен от @BotFather
TON = os.getenv("TON_ADDRESS", "").strip()             # ваш TON-адрес для приёма платежей
ADMIN = int(os.getenv("ADMIN_ID", "0") or 0)           # ваш Telegram id (команда /give, заявки на вывод)
RATE = int(os.getenv("COINS_PER_TON") or os.getenv("STARS_PER_TON") or "200")   # сколько монет за 1 TON
CPS = 2                                                # монет за 1 Telegram Star (1 ⭐ = 2 монеты)
MIN_STARS, MAX_STARS = 20, 10000                       # минимум и максимум одного пополнения Stars
MINWD = int(os.getenv("MIN_WITHDRAW", "500"))          # минимум для вывода, монет
PORT = int(os.getenv("PORT", "8080"))
URL = (os.getenv("WEBAPP_URL")
       or (("https://" + os.getenv("RAILWAY_PUBLIC_DOMAIN")) if os.getenv("RAILWAY_PUBLIC_DOMAIN") else "")
       or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")
PROMOS = {"GRINCH": 10}                                # промокоды (один раз на игрока)
RTP = 0.88                                             # средний возврат кейса игроку (88%)
UP_K, UP_MAX = 90, 85                                  # апгрейд: шанс = 90% * цена/цена цели, максимум 85%

DB = sqlite3.connect(os.getenv("DB_PATH", str(BASE / "data.db")), isolation_level=None)
DB.execute("create table if not exists users(id integer primary key, data text)")
DB.execute("create table if not exists claims(h text primary key)")
SR = random.SystemRandom()
rnd = lambda: SR.random() * 100

# ---------- каталог: обычные подарки по официальным ценам Telegram, NFT по ориентиру рынка (🪙) ----------
BASE_GIFTS = [("Bear", "🧸", 15), ("Heart", "💝", 15), ("Gift", "🎁", 25), ("Rose", "🌹", 25), ("Cake", "🎂", 50),
              ("Bouquet", "💐", 50), ("Rocket", "🚀", 50), ("Champagne", "🍾", 50), ("Trophy", "🏆", 100),
              ("Ring", "💍", 100), ("Diamond", "💎", 100)]
NFTS = [("Gingerbread House", "🏠", 150), ("Icy Bell", "🔔", 250), ("Sugar Star", "⭐", 300), ("Mini Tree", "🎄", 350), ("Frost Crown", "👑", 400), ("Lol Pop", "🍭", 520), ("Candy Cane", "🍬", 560), ("Ginger Cookie", "🍪", 600), ("Santa Hat", "🎅", 697),
        ("Winter Wreath", "🎄", 710), ("Faith Amulet", "🧿", 772), ("Sleigh Bell", "🔔", 820), ("Berry Box", "🍓", 888),
        ("Snow Mittens", "🧤", 955), ("B-Day Candle", "🕯️", 980), ("Homemade Cake", "🍰", 1145), ("Toy Bear", "🐻", 1300),
        ("Jelly Bunny", "🐰", 1600), ("Easter Egg", "🥚", 1900), ("Desk Calendar", "🗓️", 2300), ("Spy Agaric", "🍄", 2800),
        ("Snow Globe", "❄️", 3400), ("Hex Pot", "⚗️", 4200), ("Jack-in-the-Box", "🤡", 5200), ("Evil Eye", "👁️", 6500),
        ("Love Potion", "🧪", 8000), ("Scared Cat", "🐱", 10000), ("Jester Hat", "🃏", 12500), ("Light Sword", "⚔️", 16000),
        ("Voodoo Doll", "🪆", 20000), ("Record Player", "📀", 26000), ("Neko Helmet", "🪖", 33000), ("Crystal Ball", "🔮", 42000),
        ("Genie Lamp", "🪔", 55000), ("Top Hat", "🎩", 70000), ("Perfume Bottle", "🧴", 90000), ("Mini Oscar", "🏅", 115000),
        ("Eternal Rose", "🥀", 150000), ("Swiss Watch", "⌚", 200000), ("Signet Ring", "💠", 260000), ("Astral Shard", "🔷", 340000),
        ("Precious Peach", "🍑", 440000), ("Heart Locket", "❤️", 600000), ("Diamond Ring", "💎", 800000),
        ("Durov's Cap", "🧢", 1200000), ("Plush Pepe", "🐸", 3000000)]
JUNK = [("Snowball", "⚪", 1), ("Pine Cone", "🌰", 2), ("Coal", "🪨", 3), ("Icicle", "🔹", 5), ("Old Sock", "🧦", 7),
        ("Cookie Crumb", "🍘", 9), ("Ribbon", "🎀", 12)]          # самые дешёвые призы, часто выпадают в недорогих кейсах
NEW_NFTS = [("Кабриолет", "🚗", 700), ("Пицца", "🍕", 90), ("Пальма", "🌴", 300), ("Неон", "💡", 1500),
            ("Вертолёт", "🚁", 2400), ("Танк", "🛡️", 9000), ("Бриллиант Вайс", "💎", 40000), ("Ключ от города", "🗝️", 21000),
            ("Snow Mittens · Frosty", "🧤", 1900), ("Santa Hat · Frosty", "🎅", 1400), ("Winter Wreath · Frosty", "🎄", 1400),
            ("Berry Box · Frosty", "🍓", 1800), ("Toy Bear · Golden", "🧸", 2600), ("Jack-in-the-Box · Frosty", "🤡", 10400),
            ("Evil Eye · Frosty", "👁️", 13000), ("Heart Locket · Gold", "❤️", 1200000), ("Durov's Cap · Gold", "🧢", 2400000),
            ("Plush Pepe · Gold", "🐸", 6000000)]
NFTS = NFTS + NEW_NFTS
CAT = sorted(JUNK + BASE_GIFTS + NFTS, key=lambda x: x[2])
BYNAME = {x[0]: x for x in CAT}
rar = lambda v: "c" if v < 100 else "u" if v < 1000 else "r" if v < 10000 else "e" if v < 100000 else "l"

# множители цены кейса и шансы по уровням; верхние три уровня выпадают крайне редко
TM = [.1, .3, 1.0, 2.0, 4, 10, 50, 250]
FP = [0, 30, 0, 7, 2.5, .7, .02, .002]


USE = {}                                           # сколько кейсов уже содержат предмет


def near(t, used):
    return min((x for x in CAT if x not in used), key=lambda x: abs(math.log(x[2] / t)))


def mk(i, price, name, ico, hue, target=0.88):
    """Подбирает шансы так, чтобы смесь 9 обычных и 1 гарантированного открытия давала возврат ровно 88%."""
    def build(m2, m3):
        used, its = [], []
        for k, m in enumerate(TM):
            mm = m2 if k == 2 else m3 if k == 3 else m
            if k == 2:                               # «средний» приз не ниже 80% цены кейса
                pool = [x for x in CAT if x not in used and x[2] >= price * 0.8] or [x for x in CAT if x not in used]
                x = min(pool, key=lambda x: abs(math.log(x[2] / (price * mm))))
            else:
                x = near(price * mm, used)
            used.append(x); its.append(x)
        s0 = 100 - sum(p for k, p in enumerate(FP) if k not in (0, 2))
        oth = sum(its[k][2] * FP[k] / 100 for k in range(8) if k not in (0, 2))
        v0, v2 = its[0][2], its[2][2]
        T = target
        for _ in range(12):
            a = s0 / 2 if v2 == v0 else (s0 * v2 / 100 + oth - T * price) / ((v2 - v0) / 100)
            a = max(0.5, min(s0 - 0.5, a))
            p = [a if k == 0 else s0 - a if k == 2 else FP[k] for k in range(8)]
            elig = [(its[k][2], p[k]) for k in range(8) if its[k][2] >= price]
            if elig:
                rg = sum(v * w for v, w in elig) / sum(w for _, w in elig) / price
                T = (target - 0.1 * rg) / 0.9
            else:
                T = target
        items = [[x[1], x[0], x[2], rar(x[2]), p[k]] for k, x in enumerate(its)]
        base = sum(i_[2] * i_[4] for i_ in items) / 100 / price
        rg_ = (sum(v * w for v, w in elig) / sum(w for _, w in elig) / price) if elig else base
        return abs(0.9 * base + 0.1 * rg_ - target), items, 0.9 * base + 0.1 * rg_
    best = min((build(0.5 + 0.05 * a, 0.8 + 0.05 * b) for a in range(40) for b in range(40)), key=lambda t: t[0])
    _, items, rtp_ = best
    for it_ in items: USE[it_[1]] = USE.get(it_[1], 0) + 1
    return {"id": f"c{i}", "name": name, "ico": ico, "hue": hue, "price": price, "items": items, "rtp": round(rtp_ * 100)}


RAW = """9|Фарм Кейс|🌾|95;15|Мандарин|🍊|30;19|Ириска|🍬|20;29|Снежок|⛄|200;39|Подснежник|🌼|160;49|Варежки|🧤|210;59|Ледышка|🧊|190;65|Ёлочка|🎄|150;79|Шишка|🌰|25;99|Пряник|🍪|25;
129|Гирлянда|💡|50;149|Метель|🌨️|215;179|Снеговик|☃️|205;199|Иней|❄️|190;249|Лыжи|🎿|205;299|Оленята|🦌|30;349|Шарфик|🧣|350;399|Каток|⛸️|195;
499|Камин|🔥|15;599|Варенье|🍓|340;699|Глинтвейн|🍷|345;799|Сани|🛷|20;999|Сугроб|🏔️|205;1499|Северное сияние|🌌|165;1999|Санта|🎅|355;
2499|Северный полюс|🧭|195;2999|Рождество|🔔|45;3999|Ледник|🧊|185;4999|Полярная ночь|🌙|250;6999|Хрусталь|🔮|275;9999|Зимняя сказка|✨|230;
14999|Королева льдов|👸|200;19999|Легенда Гринча|💚|120;29999|Бог метели|🌀|260;49999|Ледяной король|🤴|220;74999|Вечная зима|☄️|240;99999|Золотая метель|🏆|48;12|Снежинка|❄️|200;27|Какао|☕|20;35|Мини-ёлка|🎄|150;8999|Ледяной дворец|🏰|230;39999|Императрица зимы|👑|260;6|Крошка|🧁|210;20|Варежка-мини|🧤|230;45|Снежный кекс|🍰|200;12999|Туманный лес|🌲|160;24999|Северный каприз|🦄|260;59999|Ледяная корона|👑|230;149999|Ледяной титан|🗿|220;5|Снежная капля|💧|200;299999|Вечный лёд|🧊|230;7|Искорка|✨|200;8|Ягодка|🫐|350;11|Лесной чай|🍵|20;13|Зимний ёж|🦔|180;16|Пушистик|🐧|330;22|Ледяная рыбка|🐟|210;33|Снежный ангел|👼|160;38|Колокольчик|🛎️|40;55|Зимняя сова|🦉|190;68|Тёплый плед|🧣|240;85|Ледяная роза|🌸|330;110|Санный путь|🛝|200;160|Снеговой медведь|🐻‍❄️|250;230|Хрустальный лес|💠|160;330|Полярный волк|🐺|270;470|Ледяной замок|🏯|220;650|Ночной иней|🌠|180;880|Зимняя звезда|🌟|260;1250|Красный бант|🎀|240;1750|Ледяной фонарь|🏮|200;2600|Шоколадный замок|🍫|210;3600|Метеор|☄️|230;5200|Северный олень|🦌|190;7300|Ледяной кристалл|🔷|260;10500|Серебряная ель|🌲|170;17000|Зимний дракон|🐉|240;28000|Вьюжный трон|🪑|220;79999|Полярный принц|🤴|250;45000|Ледяной щит|🛡️|230;2222|Мубарак|🌙|260;3333|Pepe Mini|🐸|120;6000|NFT Маска Мини|🎭|180;12000|UFS Коллекция|🛸|210;69999|Вариации Pepe|🐸|290;89999|Мубарак Премиум|🕌|230;249999|NFT Маска|🎭|200;499999|UFS Элит|🛸|250;999999|Коллекция Легенд|🏛️|270;1999999|Коллекция Титанов|⚡|280;1500|Неоновый город|🌃|280;4500|Пляжный курорт|🏝️|190;9500|Угон|🚗|210;30000|Ограбление|💰|250;70000|Криминал|🕶️|270;150000|Ночная погоня|🚨|240;160000|Вертолёт GTA|🚁|230
"""
ROWS = sorted((l.split("|") for l in RAW.replace("\n", "").split(";") if l), key=lambda r: int(r[0]))
GTA = {"Неоновый город", "Пляжный курорт", "Угон", "Ограбление", "Вертолёт", "Грузовик", "Криминал", "Ночная погоня"}


def secof(name, price):
    if name in GTA: return "GTA VI"
    if price >= 100000: return "Легенды"
    return "Зима"


CASES = [dict(mk(i, int(p), n, e, int(h)), sec=secof(n, int(p))) for i, (p, n, e, h) in enumerate(ROWS)]
CASEBY = {c["id"]: c for c in CASES}

TIERS = [(200, "Bear"), (600, "Cake"), (2000, "Trophy"), (6000, "Snow Mittens"), (20000, "Homemade Cake"), (60000, "Jack-in-the-Box")]   # в монетах = 100, 300, 1000... Stars
TASKS = [("t1", "Открой 5 кейсов", "open", 5, 5), ("t2", "Сделай 3 апгрейда", "up", 3, 10), ("t3", "Сыграй 10 игр", "g", 10, 5)]
DAILY = [1, 2, 3, 4, 5, 7, 15]

# ---------- пользователи ----------
class Err(Exception): pass


def new_user():
    return {"coins": 0, "inv": [], "st": {"open": 0, "spent": 0, "won": 0, "best": None, "up": 0, "upw": 0, "g": 0, "gw": 0},
            "cl": {}, "streak": 0, "ld": 0, "dep": 0, "nid": 1, "name": ""}


def load(uid):
    r = DB.execute("select data from users where id=?", (uid,)).fetchone()
    return json.loads(r[0]) if r else new_user()


def save(uid, u):
    DB.execute("insert or replace into users(id,data) values(?,?)", (uid, json.dumps(u, ensure_ascii=False)))


def item(u, x, src=""):
    i = {"id": u["nid"], "e": x[1], "n": x[0], "v": x[2], "r": rar(x[2]), "num": SR.randint(100, 9999)}
    u["nid"] += 1
    return i


def best(u, i):
    if not u["st"]["best"] or i["v"] > u["st"]["best"]["v"]:
        u["st"]["best"] = i


# ---------- живая лента выигрышей ----------
FEED = deque(maxlen=40)                                 # последние выигрыши всех игроков (в памяти)
FEED_MIN = int(os.getenv("FEED_MIN", "50"))            # в ленту попадают призы от этой стоимости, монет


def feed_add(u, i, src):
    """Добавляет выигрыш в ленту, если он дорогой и игрок не скрыл себя."""
    if i["v"] < FEED_MIN or u.get("hidden"): return
    FEED.append({"name": str(u.get("name", ""))[:24], "photo": u.get("photo", ""), "e": i["e"], "n": i["n"],
                 "v": i["v"], "r": i["r"], "src": src, "t": int(time.time())})


def a_feed(u, b, uid):
    return {"feed": list(reversed(FEED))[:20]}


def a_hide(u, b, uid):
    u["hidden"] = bool(b.get("hidden"))


def tg_user(req):
    try:
        d = dict(parse_qsl(req.headers.get("X-Init", ""), keep_blank_values=True))
        h = d.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
        key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(key, check.encode(), hashlib.sha256).hexdigest(), h): return None
        if time.time() - int(d.get("auth_date", 0)) > 86400: return None
        return json.loads(d["user"])
    except Exception:
        return None


def pub(u):
    d = {k: u.get(k) for k in ("coins", "inv", "st", "cl", "streak", "ld", "dep")}
    d["hidden"] = bool(u.get("hidden"))
    g = u.get("mines")
    if g: d["mg"] = {"bet": g["bet"], "m": g["m"], "open": g["open"]}
    c = u.get("crash")
    if c: d["cr"] = {"bet": c["bet"], "t": time.time() - c["t0"]}
    return d


def api(fn):
    async def h(req):
        tu = tg_user(req)
        if not tu: return web.json_response({"ok": False, "err": "Откройте игру через Telegram"}, status=401)
        try: body = await req.json() if req.method == "POST" else {}
        except Exception: body = {}
        uid = tu["id"]; u = load(uid); u["name"] = tu.get("first_name", ""); u["photo"] = tu.get("photo_url", ""); settle(u)
        try:
            res = fn(u, body, uid) or {}
        except Err as e:
            return web.json_response({"ok": False, "err": str(e), "user": pub(u)})
        save(uid, u)
        return web.json_response({"ok": True, "user": pub(u), **res})
    return h


def num(b, k, lo, hi):
    try: v = int(b.get(k))
    except Exception: raise Err("Неверное значение")
    if not lo <= v <= hi: raise Err("Неверное значение")
    return v


# ---------- игровая логика ----------
def a_me(u, b, uid):
    return {}


def a_state(u, b, uid):
    return {"cases": CASES, "cat": [[x[0], x[1], x[2]] for x in CAT],
            "cfg": {"cps": CPS, "minstars": MIN_STARS, "rate": RATE, "ton": TON, "minwd": MINWD, "daily": DAILY, "upk": UP_K, "upmax": UP_MAX,
                    "tiers": [[n, g, BYNAME[g][1], BYNAME[g][2]] for n, g in TIERS],
                    "tasks": [list(t) for t in TASKS], "wheel": WHEEL, "crashk": CRASH_K}}


def roll_case(c):
    r, a = rnd(), 0
    for it in c["items"]:
        a += it[4]
        if r < a: return it
    return c["items"][0]


def roll_guar(c):
    """Гарантированный приз: из предметов не дешевле цены кейса, с их шансами."""
    pool = [it for it in c["items"] if it[2] >= c["price"]]
    tot = sum(it[4] for it in pool)
    if not pool or tot <= 0: return roll_case(c)
    r, a = rnd() * tot / 100, 0
    for it in pool:
        a += it[4]
        if r < a: return it
    return pool[-1]


def a_open(u, b, uid):
    c = CASEBY.get(b.get("case")); n = num(b, "n", 1, 5)
    if not c: raise Err("Кейс не найден")
    cost = c["price"] * n
    if u["coins"] < cost: raise Err("Не хватает 🪙")
    u["coins"] -= cost; u["st"]["spent"] += cost; u["st"]["open"] += n
    out = []
    for j in range(n):
        num_ = u["st"]["open"] - n + j + 1                      # порядковый номер открытия игрока
        pick = roll_guar(c) if num_ % 10 == 0 else roll_case(c)  # каждый 10-й кейс не дешевле своей цены
        i = item(u, BYNAME[pick[1]]); u["inv"].append(i); out.append(i); feed_add(u, i, "case")
        u["st"]["won"] += i["v"]; best(u, i)
    return {"items": out}


def a_sell(u, b, uid):
    ids = set(b.get("ids") or []); got = [i for i in u["inv"] if i["id"] in ids]
    if not got: raise Err("Предмет не найден")
    u["inv"] = [i for i in u["inv"] if i["id"] not in ids]; u["coins"] += sum(i["v"] for i in got)


def a_upgrade(u, b, uid):
    ids = list(dict.fromkeys(b.get("ids") or ([b["id"]] if "id" in b else [])))[:10]   # можно ставить до 10 предметов
    items = [i for i in u["inv"] if i["id"] in ids]; t = BYNAME.get(b.get("target"))
    if not items or len(items) != len(ids) or not t: raise Err("Нельзя улучшить")
    tot = sum(i["v"] for i in items)
    add = int(b.get("add") or 0)                          # монеты, добавленные к ставке (тратятся при любом исходе)
    if add < 0 or add > u["coins"]: raise Err("Не хватает 🪙")
    stake = tot + add
    if t[2] <= stake * 1.05: raise Err("Нельзя улучшить")
    ch = min(UP_MAX, UP_K * stake / t[2]); r = rnd(); win = r < ch
    u["coins"] -= add; u["st"]["spent"] += add
    u["inv"] = [i for i in u["inv"] if i["id"] not in ids]; u["st"]["up"] += 1; new = None
    if win:
        new = item(u, t); u["inv"].append(new); u["st"]["upw"] += 1; u["st"]["won"] += new["v"]; best(u, new); feed_add(u, new, "upgrade")
    return {"roll": r, "chance": ch, "win": win, "item": new, "total": tot}


def a_battle(u, b, uid):
    """Батл с ботом: вы и бот открываете один кейс. Приз дороже у вас: забираете оба. Дороже у бота: теряете свой. Ничья: оставляете свой."""
    c = CASEBY.get(b.get("case"))
    if not c: raise Err("Кейс не найден")
    if u["coins"] < c["price"]: raise Err("Не хватает 🪙")
    u["coins"] -= c["price"]; u["st"]["spent"] += c["price"]; u["st"]["open"] += 1
    mine = item(u, BYNAME[roll_case(c)[1]]); bot_ = item(u, BYNAME[roll_case(c)[1]])
    win, draw = mine["v"] > bot_["v"], mine["v"] == bot_["v"]
    if win:
        u["inv"] += [mine, bot_]; u["st"]["won"] += mine["v"] + bot_["v"]; best(u, mine); best(u, bot_); feed_add(u, mine, "battle")
    elif draw:
        u["inv"].append(mine); u["st"]["won"] += mine["v"]; best(u, mine)
    return {"mine": mine, "bot": bot_, "win": win, "draw": draw}


def a_coin(u, b, uid):
    bet = num(b, "bet", 1, 10**9); side = num(b, "side", 0, 1)
    if bet > u["coins"]: raise Err("Не хватает 🪙")
    u["coins"] -= bet; u["st"]["g"] += 1; res = SR.getrandbits(1); win = res == side; pay = int(bet * 1.8) if win else 0
    if win: u["coins"] += pay; u["st"]["gw"] += 1; u["st"]["won"] += pay
    return {"win": win, "pay": pay, "side": res}


def a_dice(u, b, uid):
    bet = num(b, "bet", 1, 10**9); ch = num(b, "chance", 5, 90)
    if bet > u["coins"]: raise Err("Не хватает 🪙")
    u["coins"] -= bet; u["st"]["g"] += 1; r = rnd(); win = r < ch; pay = int(bet * 90 / ch) if win else 0
    if win: u["coins"] += pay; u["st"]["gw"] += 1; u["st"]["won"] += pay
    return {"win": win, "pay": pay, "roll": r}


# ---------- новые игры со ставкой ----------
WHEEL = [(0, 41.8), (.5, 24), (1, 14), (2, 12), (3, 5), (5, 2.6), (10, .5), (50, .1)]   # возврат ≈ 88%
CRASH_K = 0.12                                                                            # рост множителя: e^(0.12·t)


def crash_now(c): return math.exp(CRASH_K * (time.time() - c["t0"]))


def settle(u):
    c = u.get("crash")
    if c and crash_now(c) >= c["cp"]:                 # ракета уже улетела
        u["crash_last"] = c["cp"]; u.pop("crash")


def take_bet(u, b):
    bet = num(b, "bet", 1, 10**9)
    if bet > u["coins"]: raise Err("Не хватает 🪙")
    u["coins"] -= bet; u["st"]["g"] += 1
    return bet


def payout(u, bet, pay):
    u["coins"] += pay; u["st"]["won"] += pay
    if pay > bet: u["st"]["gw"] += 1


def a_wheel(u, b, uid):
    bet = take_bet(u, b); r, a, idx = rnd(), 0, 0
    for k, (_, p) in enumerate(WHEEL):
        a += p
        if r < a: idx = k; break
    pay = int(bet * WHEEL[idx][0]); payout(u, bet, pay)
    return {"idx": idx, "mult": WHEEL[idx][0], "pay": pay}


def a_hilo(u, b, uid):
    """Больше/меньше: выпадает число 1–100. Ставка выигрывает, если число выше (больше) или ниже (меньше) порога t."""
    t = num(b, "t", 2, 98); d = b.get("dir")
    if d not in ("hi", "lo"): raise Err("Неверный выбор")
    bet = take_bet(u, b)
    r = SR.randint(1, 100)
    win = r > t if d == "hi" else r < t
    p = (100 - t) / 100 if d == "hi" else (t - 1) / 100
    mult = round(0.88 / p, 2)                      # ожидаемый возврат 88%
    pay = int(bet * mult) if win else 0
    payout(u, bet, pay)
    return {"r": r, "win": win, "mult": mult, "pay": pay}


def mines_mult(k, m):
    p = 1.0
    for j in range(k): p *= (25 - j) / (25 - m - j)
    return round(0.9 * p, 2)


def mines_cash(u):
    g = u.pop("mines"); pay = int(g["bet"] * mines_mult(len(g["open"]), g["m"])); payout(u, g["bet"], pay)
    return {"pay": pay, "mines": g["mines"], "open": g["open"]}


def a_mines_start(u, b, uid):
    if u.get("mines"): raise Err("Игра уже идёт")
    m = num(b, "m", 1, 10); bet = take_bet(u, b)
    u["mines"] = {"bet": bet, "m": m, "mines": SR.sample(range(25), m), "open": []}


def a_mines_pick(u, b, uid):
    g = u.get("mines")
    if not g: raise Err("Нет активной игры")
    i = num(b, "i", 0, 24)
    if i in g["open"]: raise Err("Уже открыто")
    if i in g["mines"]:
        u.pop("mines"); return {"boom": True, "mines": g["mines"], "open": g["open"], "hit": i}
    g["open"].append(i)
    if len(g["open"]) == 25 - g["m"]: return {"boom": False, "auto": True, **mines_cash(u)}
    return {"boom": False, "mult": mines_mult(len(g["open"]), g["m"])}


def a_mines_cash(u, b, uid):
    g = u.get("mines")
    if not g or not g["open"]: raise Err("Откройте хотя бы одну клетку")
    return mines_cash(u)


def a_crash_start(u, b, uid):
    if u.get("crash"): raise Err("Игра уже идёт")
    bet = take_bet(u, b); u.pop("crash_last", None)
    cp = max(1.0, math.floor(90 / (1 - SR.random())) / 100)      # P(ракета долетит до x) = 0.9 / x
    u["crash"] = {"bet": bet, "t0": time.time(), "cp": cp}


def a_crash_cash(u, b, uid):
    c = u.get("crash")
    if not c: raise Err("Ракета уже улетела")
    m = crash_now(c)
    if m >= c["cp"]:
        u.pop("crash"); return {"crashed": True, "cp": c["cp"]}
    m = math.floor(m * 100) / 100; pay = int(c["bet"] * m); u.pop("crash"); payout(u, c["bet"], pay)
    return {"crashed": False, "mult": m, "pay": pay}


def a_crash_poll(u, b, uid):
    if u.get("crash"): return {"running": True}
    return {"running": False, "cp": u.pop("crash_last", None)}


def a_daily(u, b, uid):
    d = int(time.time() // 86400)
    if u["ld"] == d: raise Err("Уже получено")
    u["streak"] = (u["streak"] + 1) if u["ld"] == d - 1 else 1; u["ld"] = d
    u["coins"] += DAILY[(u["streak"] - 1) % 7]


def a_tier(u, b, uid):
    k = num(b, "k", 0, len(TIERS) - 1)
    if u["dep"] < TIERS[k][0] or u["cl"].get(f"d{k}"): raise Err("Недоступно")
    u["cl"][f"d{k}"] = 1; u["inv"].append(item(u, BYNAME[TIERS[k][1]]))


def a_task(u, b, uid):
    t = next((t for t in TASKS if t[0] == b.get("id")), None)
    if not t or u["cl"].get(t[0]) or u["st"].get(t[2], 0) < t[3]: raise Err("Недоступно")
    u["cl"][t[0]] = 1; u["coins"] += t[4]


def a_promo(u, b, uid):
    c = str(b.get("code", "")).strip().upper()
    if c not in PROMOS or u["cl"].get("p" + c): raise Err("Неверный или уже использованный код")
    u["cl"]["p" + c] = 1; u["coins"] += PROMOS[c]


BOT = None
async def notify(text):
    if BOT and ADMIN:
        try: await BOT.send_message(ADMIN, text)
        except Exception: pass


def a_withdraw(u, b, uid):
    amt = num(b, "amount", MINWD, 10**9); addr = str(b.get("address", "")).strip()
    if amt > u["coins"]: raise Err("Не хватает 🪙")
    if not 40 <= len(addr) <= 70: raise Err("Проверьте адрес кошелька")
    u["coins"] -= amt
    asyncio.ensure_future(notify(f"💸 Заявка на вывод\nИгрок: {uid} ({u['name']})\n{amt} 🪙 ≈ {amt / RATE:.2f} TON\nАдрес: {addr}"))


def credit_stars(uid, stars, charge):
    """Зачисляет монеты за оплату Stars. Один платёж засчитывается только один раз."""
    try: DB.execute("insert into claims values(?)", ("tg" + charge,))
    except sqlite3.IntegrityError: return 0
    u = load(uid); coins = stars * CPS; u["coins"] += coins; u["dep"] += coins; save(uid, u)
    return coins


async def stars_invoice(req):
    from aiogram.types import LabeledPrice
    tu = tg_user(req)
    if not tu: return web.json_response({"ok": False, "err": "Откройте игру через Telegram"}, status=401)
    try: n = int((await req.json()).get("stars"))
    except Exception: return web.json_response({"ok": False, "err": "Неверная сумма"})
    if not MIN_STARS <= n <= MAX_STARS: return web.json_response({"ok": False, "err": f"От {MIN_STARS} до {MAX_STARS} ⭐"})
    link = await BOT.create_invoice_link(title="Пополнение баланса", description=f"{n} ⭐ = {n * CPS} монет в Grinch Battles",
                                         payload=f"dep:{tu['id']}:{n}", provider_token="", currency="XTR",
                                         prices=[LabeledPrice(label="Монеты", amount=n)])
    return web.json_response({"ok": True, "link": link})


async def ton_check(req):
    tu = tg_user(req); c = req.query.get("c", "")
    if not (TON and tu and c.startswith(f"gb-{tu['id']}-")): return web.json_response({"ok": False})
    try:
        async with ClientSession() as s:
            async with s.get("https://toncenter.com/api/v2/getTransactions", params={"address": TON, "limit": 50}) as r:
                data = await r.json()
    except Exception:
        return web.json_response({"ok": False})
    for tx in data.get("result", []):
        m = tx.get("in_msg") or {}
        if m.get("message") == c and m.get("source"):
            h = tx["transaction_id"]["hash"]
            if DB.execute("select 1 from claims where h=?", (h,)).fetchone(): return web.json_response({"ok": False, "used": True})
            DB.execute("insert into claims values(?)", (h,))
            u = load(tu["id"]); stars = int(int(m["value"]) / 1e9 * RATE); u["coins"] += stars; u["dep"] += stars; save(tu["id"], u)
            return web.json_response({"ok": True, "stars": stars, "user": pub(u)})
    return web.json_response({"ok": False})


async def index(_): return web.Response(text=(BASE / "index.html").read_text(encoding="utf-8"), content_type="text/html")
async def manifest(_): return web.json_response({"url": URL, "name": "Grinch Battles", "iconUrl": URL + "/icon.png"})
async def icon(_): return web.FileResponse(BASE / "icon.png")


def make_app():
    app = web.Application()
    app.add_routes([web.get("/", index), web.get("/tonconnect-manifest.json", manifest), web.get("/icon.png", icon),
                    web.get("/api/ton_check", ton_check), web.get("/api/state", api(a_state)), web.get("/api/feed", api(a_feed)), web.post("/api/hide", api(a_hide)), web.post("/api/me", api(a_me)), web.post("/api/stars_invoice", stars_invoice)] +
                   [web.post(f"/api/{n}", api(f)) for n, f in [("open", a_open), ("sell", a_sell), ("upgrade", a_upgrade),
                    ("coin", a_coin), ("dice", a_dice), ("daily", a_daily), ("tier", a_tier), ("task", a_task),
                    ("promo", a_promo), ("withdraw", a_withdraw), ("battle", a_battle), ("wheel", a_wheel), ("hilo", a_hilo), ("mines_start", a_mines_start), ("mines_pick", a_mines_pick), ("mines_cash", a_mines_cash), ("crash_start", a_crash_start), ("crash_cash", a_crash_cash), ("crash_poll", a_crash_poll)]])
    return app


async def main():
    global BOT
    from aiogram import Bot, Dispatcher, F
    from aiogram.filters import CommandStart, Command
    from aiogram.types import (Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, MenuButtonWebApp,
                               PreCheckoutQuery, LabeledPrice)
    runner = web.AppRunner(make_app()); await runner.setup(); await web.TCPSite(runner, "0.0.0.0", PORT).start()
    BOT = Bot(TOKEN); dp = Dispatcher()

    @dp.message(CommandStart())
    async def start(m: Message):
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎁 Играть", web_app=WebAppInfo(url=URL))]])
        await m.answer("❄️ Grinch Battles: кейсы с подарками, апгрейд, игры и бонусы. Только для 18+.", reply_markup=kb)

    @dp.message(Command("deposit"))
    async def deposit(m: Message):                    # /deposit 100: счёт на оплату Stars прямо в чате
        try: n = int(m.text.split()[1])
        except Exception: n = 0
        if not MIN_STARS <= n <= MAX_STARS:
            return await m.answer(f"Формат: /deposit 100. Минимум {MIN_STARS} ⭐, 1 ⭐ = {CPS} монеты.")
        await m.answer_invoice(title="Пополнение баланса", description=f"{n} ⭐ = {n * CPS} монет в Grinch Battles",
                               payload=f"dep:{m.from_user.id}:{n}", currency="XTR", prices=[LabeledPrice(label="Монеты", amount=n)])

    @dp.pre_checkout_query()
    async def pre(q: PreCheckoutQuery):
        await q.answer(ok=True)

    @dp.message(F.successful_payment)
    async def paid(m: Message):
        p = m.successful_payment
        if p.currency != "XTR": return
        coins = credit_stars(m.from_user.id, p.total_amount, p.telegram_payment_charge_id)
        if coins:
            await m.answer(f"✅ Зачислено {coins} 🪙 (оплачено {p.total_amount} ⭐). Откройте игру кнопкой «Играть».")
            await notify(f"⭐ Пополнение: {m.from_user.id} ({m.from_user.first_name}) +{p.total_amount} ⭐ = {coins} монет")

    @dp.message(Command("give"))
    async def give(m: Message):                       # /give <id> <звёзды>: пополнить баланс игроку вручную (только админ)
        if m.from_user.id != ADMIN: return
        try:
            _, uid, amt = m.text.split(); uid, amt = int(uid), int(amt)
            u = load(uid); u["coins"] += amt; save(uid, u); await m.answer(f"Готово: баланс {uid} = {u['coins']} 🪙")
        except Exception:
            await m.answer("Формат: /give 123456789 500")

    if URL: await BOT.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Играть", web_app=WebAppInfo(url=URL)))
    else: print("ВНИМАНИЕ: не найден публичный адрес. Задайте WEBAPP_URL.")
    await dp.start_polling(BOT)


if __name__ == "__main__":
    asyncio.run(main())
