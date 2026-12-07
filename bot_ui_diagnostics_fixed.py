"""GRINCH BATTLES: сервер игры + Telegram-бот в одном файле.
Все балансы, призы и броски считаются здесь, на сервере (SQLite)."""
import asyncio, os, json, hmac, hashlib, math, time, random, sqlite3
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
PROMOS = {"GRINCH": 10, "WINTER26": 25}                # промокоды (один раз на игрока)
RTP = 0.88                                             # средний возврат кейса игроку (88%)
UP_K, UP_MAX = 90, 85                                  # апгрейд: шанс = 90% * цена/цена цели, максимум 85%
CRASH_K = 0.065

DB = sqlite3.connect(os.getenv("DB_PATH", str(BASE / "data.db")), isolation_level=None)
DB.execute("create table if not exists users(id integer primary key, data text)")
DB.execute("create table if not exists claims(h text primary key)")
SR = random.SystemRandom()
rnd = lambda: SR.random() * 100

# ---------- каталог: обычные подарки и коллекционные NFT (🪙) ----------
BASE_GIFTS = [("Bear", "🧸", 15), ("Heart", "💝", 15), ("Gift", "🎁", 25), ("Rose", "🌹", 25), ("Cake", "🎂", 50),
              ("Bouquet", "💐", 50), ("Rocket", "🚀", 50), ("Champagne", "🍾", 50), ("Trophy", "🏆", 100),
              ("Ring", "💍", 100), ("Diamond", "💎", 100)]
NFTS = [("Lol Pop", "🍭", 520), ("Candy Cane", "🍬", 560), ("Ginger Cookie", "🍪", 600), ("Santa Hat", "🎅", 697),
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
CAT = sorted(BASE_GIFTS + NFTS, key=lambda x: x[2])
BYNAME = {x[0]: x for x in CAT}
rar = lambda v: "c" if v < 100 else "u" if v < 1000 else "r" if v < 10000 else "e" if v < 100000 else "l"

TM = [.25, .5, .9, 1.4, 3, 8, 40, 200]
FP = [0, 22, 0, 6, 2.2, .6, .08, .008]
WHEEL = [[0, 32.0], [0.5, 28.0], [1, 18.0], [2, 12.0], [3, 6.0], [5, 2.8], [10, 1.0], [50, 0.2]]


def near(t, used):
    return min((x for x in CAT if x not in used), key=lambda x: abs(math.log(x[2] / t)))


def mk(i, price, name, ico, hue, group="winter", sub=""):
    used, its = [], []
    for m in TM:
        x = near(price * m, used); used.append(x); its.append(x)
    s0 = 100 - sum(p for k, p in enumerate(FP) if k not in (0, 2))
    oth = sum(its[k][2] * FP[k] / 100 for k in range(8) if k not in (0, 2))
    v0, v2 = its[0][2], its[2][2]
    a = s0 / 2 if v2 == v0 else (s0 * v2 / 100 + oth - price * RTP) / ((v2 - v0) / 100)
    a = max(3, min(s0 - 3, a))
    p = [a if k == 0 else s0 - a if k == 2 else FP[k] for k in range(8)]
    items = [[x[1], x[0], x[2], rar(x[2]), p[k]] for k, x in enumerate(its)]
    rtp = sum(i_[2] * i_[4] for i_ in items) / price
    return {"id": f"c{i}", "name": name, "ico": ico, "hue": hue, "price": price, "items": items, "rtp": round(rtp), "grp": group, "sub": sub}


def mk50(i, price, name, ico, hue, low_name, high_name, sub="50/50"):
    lo, hi = BYNAME[low_name], BYNAME[high_name]
    p_hi = round(min(49.0, max(10.0, (price * RTP - lo[2]) / (hi[2] - lo[2]) * 100)), 2)
    p_lo = round(100.0 - p_hi, 2)
    items = [[hi[1], hi[0], hi[2], rar(hi[2]), p_hi], [lo[1], lo[0], lo[2], rar(lo[2]), p_lo]]
    rtp = sum(i_[2] * i_[4] for i_ in items) / price
    return {"id": f"c{i}", "name": name, "ico": ico, "hue": hue, "price": price, "items": items, "rtp": round(rtp), "grp": "5050", "sub": sub}


# Расширенный каталог из 44 кейсов по тематическим категориям
RAW = """
29|Снежок|⛄|195|winter|Новый год;
39|Подснежник|🌼|155|winter|Новый год;
49|Варежки|🧤|210|winter|Новый год;
65|Ёлочка|🎄|145|winter|Новый год;
89|Снеговики|☃️|200|winter|Новый год;
119|Мороз|❄️|190|winter|Новый год;
149|Метель|🌨️|215|winter|Новый год;
230|Санта|🎅|355|winter|Новый год;
349|Лыжный склон|🎿|205|winter|Новый год;
499|Камин|🔥|18|winter|Новый год;
699|Глинтвейн|🍷|340|winter|Новый год;
999|Сугроб|🏔️|205|winter|Новый год;
1499|Северное сияние|🌌|168|winter|Новый год;
2499|Северный полюс|🧭|195|winter|Новый год;
2999|Рождество|🔔|45|winter|Новый год;

55|Сладкая вата|🍭|320|sweet|Сладости;
75|Вязание|🧶|280|sweet|Сладости;
99|Пряник|🍪|28|sweet|Сладости;
160|Карамель|🍬|335|sweet|Сладости;
260|Ягодный микс|🍓|348|sweet|Сладости;
420|Праздничный торт|🎂|35|sweet|Сладости;
780|Домашний пирог|🍰|25|sweet|Сладости;
1590|Волшебный эликсир|🧪|295|sweet|Сладости;

110|Горошек|🤡|275|memes|Мемы и люкс;
180|Чёрный кот|🐱|260|memes|Мемы и люкс;
290|Удача Гринча|💚|130|memes|Мемы и люкс;
450|Джокер|🃏|285|memes|Мемы и люкс;
650|Вуду|🪆|310|memes|Мемы и люкс;
1150|Винил|📀|245|memes|Мемы и люкс;
1850|Неко Шлем|🪖|330|memes|Мемы и люкс;
2800|Роскошь|⌚|42|memes|Мемы и люкс;
4900|Парфюм|🧴|210|memes|Мемы и люкс;
8900|Золотой Оскар|🏅|48|memes|Мемы и люкс;

220|Амулет веры|🧿|225|magic|Космос и мифы;
380|Грибной лес|🍄|15|magic|Космос и мифы;
590|Алхимия|⚗️|175|magic|Космос и мифы;
890|Дурной глаз|👁️|265|magic|Космос и мифы;
1350|Световой меч|⚔️|200|magic|Космос и мифы;
2200|Хрустальный шар|🔮|270|magic|Космос и мифы;
3600|Лампа Джинна|🪔|38|magic|Космос и мифы;
6999|Астральный осколок|🔷|215|magic|Космос и мифы;
14999|Королева льдов|👸|195|magic|Космос и мифы;
24999|Бог метели|🌀|255|magic|Космос и мифы
"""

CASES = [mk(i, int(p), n, e, int(h), g, sb) for i, (p, n, e, h, g, sb) in enumerate(
    l.strip().split("|") for l in RAW.strip().split(";") if l.strip()
)]

# Добавляем 4 эксклюзивных кейса 50/50 (риск / крупный куш)
BASE_IDX = len(CASES)
CASES.extend([
    mk50(BASE_IDX + 0, 550, "Мишка или Кот", "🐱", 285, "Bear", "Scared Cat"),
    mk50(BASE_IDX + 1, 4500, "Торт или Часы", "⌚", 42, "Cake", "Swiss Watch"),
    mk50(BASE_IDX + 2, 48000, "Персик или Медальон", "🍑", 345, "Precious Peach", "Heart Locket"),
    mk50(BASE_IDX + 3, 280000, "Кепка или Пепе", "🐸", 135, "Durov's Cap", "Plush Pepe"),
])
CASEBY = {c["id"]: c for c in CASES}

TIERS = [(200, "Bear"), (600, "Cake"), (2000, "Trophy"), (6000, "Snow Mittens"), (20000, "Homemade Cake"), (60000, "Jack-in-the-Box")]
TASKS = [("t1", "Открой 5 кейсов", "open", 5, 5), ("t2", "Сделай 3 апгрейда", "up", 3, 10), ("t3", "Сыграй 10 игр", "g", 10, 5)]
DAILY = [1, 2, 3, 4, 5, 7, 15]

# Живая лента последних дропов (в памяти сервера + пополняется реальными выигрышами)
BOT_NAMES = ["Алекс", "Макс", "Дима", "Кирилл", "Артём", "Соня", "Влад", "Илья", "Егор", "Даня", "Никита", "Марк"]
LIVE_FEED = []
for _ in range(14):
    _c = SR.choice(CASES[:30])
    _it = SR.choice(_c["items"][:5])
    LIVE_FEED.append({"u": SR.choice(BOT_NAMES), "e": _it[0], "n": _it[1], "v": _it[2], "r": _it[3]})


def push_live(name, it_obj):
    LIVE_FEED.insert(0, {"u": (name or "Игрок")[:12], "e": it_obj["e"], "n": it_obj["n"], "v": it_obj["v"], "r": it_obj["r"]})
    del LIVE_FEED[20:]


# ---------- пользователи ----------
class Err(Exception): pass


def new_user():
    return {"coins": 0, "inv": [], "st": {"open": 0, "spent": 0, "won": 0, "best": None, "up": 0, "upw": 0, "g": 0, "gw": 0},
            "cl": {}, "streak": 0, "ld": 0, "dep": 0, "nid": 1, "name": "", "mg": None, "cr": None}


def load(uid):
    r = DB.execute("select data from users where id=?", (uid,)).fetchone()
    u = json.loads(r[0]) if r else new_user()
    u.setdefault("mg", None)
    u.setdefault("cr", None)
    return u


def save(uid, u):
    DB.execute("insert or replace into users(id,data) values(?,?)", (uid, json.dumps(u, ensure_ascii=False)))


def item(u, x, src=""):
    i = {"id": u["nid"], "e": x[1], "n": x[0], "v": x[2], "r": rar(x[2]), "num": SR.randint(100, 9999)}
    u["nid"] += 1
    return i


def best(u, i):
    if not u["st"]["best"] or i["v"] > u["st"]["best"]["v"]:
        u["st"]["best"] = i


def tg_user(req):
    try:
        d = dict(parse_qsl(req.headers.get("X-Init", ""), keep_blank_values=True))
        h = d.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
        key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(key, check.encode(), hashlib.sha256).hexdigest(), h): return None
        auth_date = int(d.get("auth_date", 0))
        # Telegram initData не должно быть старше суток или приходить из будущего.
        age = time.time() - auth_date
        if auth_date <= 0 or age > 86400 or age < -60: return None
        user = json.loads(d["user"])
        if not isinstance(user, dict) or not isinstance(user.get("id"), int): return None
        return user
    except Exception:
        return None


def pub(u):
    cr_pub = None
    if u.get("cr"):
        cr_pub = {"bet": u["cr"]["bet"], "t": round(time.time() - u["cr"]["t0"], 2)}
    mg_pub = None
    if u.get("mg"):
        mg_pub = {"bet": u["mg"]["bet"], "m": u["mg"]["m"], "open": u["mg"]["open"]}
    return {"coins": u["coins"], "inv": u["inv"], "st": u["st"], "cl": u["cl"],
            "streak": u["streak"], "ld": u["ld"], "dep": u["dep"], "mg": mg_pub, "cr": cr_pub}


def api(fn):
    async def h(req):
        tu = tg_user(req)
        if not tu: return web.json_response({"ok": False, "err": "Откройте игру через Telegram"}, status=401)
        try: body = await req.json() if req.method == "POST" else {}
        except Exception: body = {}
        uid = tu["id"]; u = load(uid); u["name"] = tu.get("first_name", "")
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


def roll_case(c):
    r, a, pick = rnd(), 0, c["items"][0]
    for it in c["items"]:
        a += it[4]
        if r < a: pick = it; break
    return BYNAME[pick[1]]


# ---------- игровая логика ----------
def a_me(u, b, uid):
    return {"live": LIVE_FEED[:12]}


def a_state(u, b, uid):
    return {"cases": CASES, "cat": [[x[0], x[1], x[2]] for x in CAT], "live": LIVE_FEED[:12],
            "cfg": {"cps": CPS, "minstars": MIN_STARS, "rate": RATE, "ton": TON, "minwd": MINWD, "daily": DAILY,
                    "upk": UP_K, "upmax": UP_MAX, "wheel": WHEEL, "crashk": CRASH_K,
                    "tiers": [[n, g, BYNAME[g][1], BYNAME[g][2]] for n, g in TIERS],
                    "tasks": [list(t) for t in TASKS]}}


def a_open(u, b, uid):
    c = CASEBY.get(b.get("case")); n = num(b, "n", 1, 5)
    if not c: raise Err("Кейс не найден")
    cost = c["price"] * n
    if u["coins"] < cost: raise Err("Не хватает 🪙")
    u["coins"] -= cost; u["st"]["spent"] += cost; u["st"]["open"] += n
    out = []
    for _ in range(n):
        i = item(u, roll_case(c)); u["inv"].append(i); out.append(i)
        u["st"]["won"] += i["v"]; best(u, i); push_live(u["name"], i)
    return {"items": out, "live": LIVE_FEED[:12]}


def a_battle(u, b, uid):
    c = CASEBY.get(b.get("case"))
    if not c: raise Err("Кейс не найден")
    if u["coins"] < c["price"]: raise Err("Не хватает 🪙")
    u["coins"] -= c["price"]; u["st"]["spent"] += c["price"]; u["st"]["open"] += 1
    mine = item(u, roll_case(c))
    bot_x = roll_case(c)
    bot_i = {"id": 0, "e": bot_x[1], "n": bot_x[0], "v": bot_x[2], "r": rar(bot_x[2]), "num": SR.randint(100, 9999)}
    win = mine["v"] > bot_i["v"]
    draw = mine["v"] == bot_i["v"]
    if win:
        b_won = item(u, bot_x)
        u["inv"].extend([mine, b_won])
        u["st"]["won"] += mine["v"] + b_won["v"]
        best(u, mine); best(u, b_won)
        push_live(u["name"], mine if mine["v"] >= b_won["v"] else b_won)
    elif draw:
        u["inv"].append(mine)
        u["st"]["won"] += mine["v"]
        best(u, mine)
    return {"win": win, "draw": draw, "mine": mine, "bot": bot_i, "live": LIVE_FEED[:12]}


def a_sell(u, b, uid):
    ids = set(b.get("ids") or []); got = [i for i in u["inv"] if i["id"] in ids]
    if not got: raise Err("Предмет не найден")
    u["inv"] = [i for i in u["inv"] if i["id"] not in ids]; u["coins"] += sum(i["v"] for i in got)


def a_upgrade(u, b, uid):
    ids = set(b.get("ids") or ([b.get("id")] if b.get("id") is not None else []))
    picked = [i for i in u["inv"] if i["id"] in ids]
    t = BYNAME.get(b.get("target"))
    tot_v = sum(i["v"] for i in picked)
    if not picked or not t or t[2] <= tot_v * 1.05: raise Err("Нельзя улучшить")
    ch = min(UP_MAX, UP_K * tot_v / t[2]); r = rnd(); win = r < ch
    u["inv"] = [i for i in u["inv"] if i["id"] not in ids]; u["st"]["up"] += 1; new = None
    if win:
        new = item(u, t); u["inv"].append(new); u["st"]["upw"] += 1; u["st"]["won"] += new["v"]; best(u, new); push_live(u["name"], new)
    return {"roll": r, "chance": ch, "win": win, "item": new}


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


def a_wheel(u, b, uid):
    bet = num(b, "bet", 1, 10**9)
    if bet > u["coins"]: raise Err("Не хватает 🪙")
    u["coins"] -= bet; u["st"]["g"] += 1
    r, a, idx = rnd(), 0, 0
    for k, (_, prob) in enumerate(WHEEL):
        a += prob
        if r < a: idx = k; break
    m = WHEEL[idx][0]; pay = int(bet * m)
    if pay > 0:
        u["coins"] += pay
        if pay > bet: u["st"]["gw"] += 1
        u["st"]["won"] += pay
    return {"idx": idx, "mult": m, "pay": pay}


def mines_mult(m, opened):
    p = 1.0
    for j in range(opened):
        p *= (25 - j) / (25 - m - j)
    return round(90 * p) / 100


def a_mines_start(u, b, uid):
    if u.get("mg"): raise Err("Сначала завершите текущую игру")
    bet = num(b, "bet", 1, 10**9); m = num(b, "m", 1, 20)
    if bet > u["coins"]: raise Err("Не хватает 🪙")
    u["coins"] -= bet; u["st"]["g"] += 1
    u["mg"] = {"bet": bet, "m": m, "mines": SR.sample(range(25), m), "open": []}


def a_mines_pick(u, b, uid):
    g = u.get("mg")
    if not g: raise Err("Игра не запущена")
    idx = num(b, "i", 0, 24)
    if idx in g["open"]: raise Err("Клетка уже открыта")
    if idx in g["mines"]:
        mines = g["mines"]; u["mg"] = None
        return {"boom": True, "mines": mines}
    g["open"].append(idx)
    if len(g["open"]) >= 25 - g["m"]:
        pay = int(g["bet"] * mines_mult(g["m"], len(g["open"])))
        mines = g["mines"]; op = list(g["open"]); u["mg"] = None
        u["coins"] += pay; u["st"]["gw"] += 1; u["st"]["won"] += pay
        return {"boom": False, "auto": True, "mines": mines, "open": op, "pay": pay}
    return {"boom": False}


def a_mines_cash(u, b, uid):
    g = u.get("mg")
    if not g or not g["open"]: raise Err("Нечего забирать")
    pay = int(g["bet"] * mines_mult(g["m"], len(g["open"])))
    mines = g["mines"]; op = list(g["open"]); u["mg"] = None
    u["coins"] += pay; u["st"]["gw"] += 1; u["st"]["won"] += pay
    return {"mines": mines, "open": op, "pay": pay}


def a_crash_start(u, b, uid):
    if u.get("cr"): raise Err("Полёт уже идёт")
    bet = num(b, "bet", 1, 10**9)
    if bet > u["coins"]: raise Err("Не хватает 🪙")
    u["coins"] -= bet; u["st"]["g"] += 1
    r = max(1e-6, SR.random())
    cp = 1.0 if r < 0.08 else round(min(100.0, 0.90 / r), 2)
    u["cr"] = {"bet": bet, "t0": time.time(), "cp": max(1.01, cp)}


def a_crash_poll(u, b, uid):
    c = u.get("cr")
    if not c: return {"running": False}
    cur_m = math.exp(CRASH_K * (time.time() - c["t0"]))
    if cur_m >= c["cp"]:
        cp = c["cp"]; u["cr"] = None
        return {"running": False, "cp": cp}
    return {"running": True}


def a_crash_cash(u, b, uid):
    c = u.get("cr")
    if not c: raise Err("Ракета уже улетела")
    cur_m = round(math.exp(CRASH_K * (time.time() - c["t0"])), 2)
    cp = c["cp"]; u["cr"] = None
    if cur_m >= cp:
        return {"crashed": True, "cp": cp}
    pay = int(c["bet"] * cur_m)
    u["coins"] += pay; u["st"]["gw"] += 1; u["st"]["won"] += pay
    return {"crashed": False, "mult": cur_m, "pay": pay}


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


async def index(_):
    # Поддерживаем распространённые имена файла главной страницы.
    candidates = (
        BASE / "index.html",
        BASE / "index(2).html",
        BASE / "index_ui_fixed.html",
    )
    page = next((p for p in candidates if p.is_file()), None)
    if page is None:
        found = sorted(p.name for p in BASE.glob("index*.html") if p.is_file())
        details = ", ".join(found) if found else "файлы index*.html не найдены"
        return web.Response(
            text=("Главная страница не найдена. Положите index.html рядом с bot.py. "
                  f"Папка сервера: {BASE}. Найдено: {details}"),
            status=500,
            content_type="text/plain",
        )
    try:
        html = page.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return web.Response(
            text=f"Не удалось прочитать {page.name}: {exc}",
            status=500,
            content_type="text/plain",
        )
    return web.Response(text=html, content_type="text/html; charset=utf-8")


async def health(_):
    return web.json_response({"ok": True, "service": "grinch-battles", "html_found": any(
        (BASE / name).is_file() for name in ("index.html", "index(2).html", "index_ui_fixed.html")
    )})
async def manifest(_): return web.json_response({"url": URL, "name": "Grinch Battles", "iconUrl": URL + "/icon.png"})
async def icon(_): return web.FileResponse(BASE / "icon.png")


def make_app():
    app = web.Application()
    app.add_routes([web.get("/", index), web.get("/health", health), web.get("/tonconnect-manifest.json", manifest), web.get("/icon.png", icon),
                    web.get("/api/ton_check", ton_check), web.get("/api/state", api(a_state)),
                    web.post("/api/me", api(a_me)), web.post("/api/stars_invoice", stars_invoice)] +
                   [web.post(f"/api/{n}", api(f)) for n, f in [
                       ("open", a_open), ("battle", a_battle), ("sell", a_sell), ("upgrade", a_upgrade),
                       ("coin", a_coin), ("dice", a_dice), ("wheel", a_wheel),
                       ("mines_start", a_mines_start), ("mines_pick", a_mines_pick), ("mines_cash", a_mines_cash),
                       ("crash_start", a_crash_start), ("crash_poll", a_crash_poll), ("crash_cash", a_crash_cash),
                       ("daily", a_daily), ("tier", a_tier), ("task", a_task), ("promo", a_promo), ("withdraw", a_withdraw)
                   ]])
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
    async def deposit(m: Message):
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
    async def give(m: Message):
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
