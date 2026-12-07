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
STARS_OUT_CPS = CPS                                    # сколько монет = 1 звезда при ручной выдаче (по умолчанию 2 монеты = 1 ⭐)
MIN_STARS, MAX_STARS = 20, 10000                       # минимум и максимум одного пополнения Stars
MINWD = int(os.getenv("MIN_WITHDRAW", "500"))          # минимум для вывода, монет
PORT = int(os.getenv("PORT", "8080"))
URL = (os.getenv("WEBAPP_URL")
       or (("https://" + os.getenv("RAILWAY_PUBLIC_DOMAIN")) if os.getenv("RAILWAY_PUBLIC_DOMAIN") else "")
       or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")
PROMOS = {"GRINCH": 10}                                # промокоды (один раз на игрока)
RTP = 0.72                                             # средний возврат кейса игроку (~72%)
UP_K, UP_MAX = 50, 50                                  # апгрейд: шанс = 50% * цена/цена цели, максимум 50%

DB = sqlite3.connect(os.getenv("DB_PATH", str(BASE / "data.db")), isolation_level=None)
DB.execute("create table if not exists users(id integer primary key, data text)")
DB.execute("create table if not exists claims(h text primary key)")
SR = random.SystemRandom()
rnd = lambda: SR.random() * 100

# ---------- каталог: обычные подарки по официальным ценам Telegram, NFT по ориентиру рынка (🪙) ----------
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

# множители цены кейса и шансы по уровням; верхние три уровня выпадают крайне редко
TM = [.25, .5, .9, 1.4, 3, 8, 40, 200]
FP = [0, 20, 0, 1.5, 0.7, 0.2, 0.03, 0.004]


def near(t, used):
    return min((x for x in CAT if x not in used), key=lambda x: abs(math.log(x[2] / t)))


def mk(i, price, name, ico, hue):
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
    return {"id": f"c{i}", "name": name, "ico": ico, "hue": hue, "price": price, "items": items, "rtp": round(rtp)}


RAW = """9|Фарм кейс|🌾|135;19|Льдинка|🧊|195;29|Снежок|⛄|200;39|Подснежник|🌼|160;49|Варежки|🧤|210;65|Ёлочка|🎄|150;85|Снегопад|🌨️|225;99|Пряник|🍪|25;149|Метель|🌨️|215;
199|Иней|❄️|190;249|Лыжи|🎿|205;299|Оленята|🦌|30;350|Эльфийский тайник|🧝|145;399|Каток|⛸️|195;499|Камин|🔥|15;590|Полярная звезда|⭐|52;699|Глинтвейн|🍷|345;
799|Сани|🛷|20;999|Сугроб|🏔️|205;1250|Волшебный фонарь|🏮|35;1499|Северное сияние|🌌|165;1999|Санта|🎅|355;2499|Северный полюс|🧭|195;
2999|Рождество|🔔|45;3999|Ледник|🧊|185;4999|Полярная ночь|🌙|250;6999|Хрусталь|🔮|275;8500|Сейф Санты|🔐|285;9999|Зимняя сказка|✨|230;
14999|Королева льдов|👸|200;19999|Легенда Гринча|💚|120;29999|Бог метели|🌀|260;49999|Сокровище Дурова|🧢|215;79999|Империя Пепе|🐸|130;149999|Абсолют Гринча|👑|48"""
CASES = [mk(i, int(p), n, e, int(h)) for i, (p, n, e, h) in enumerate(l.split("|") for l in RAW.replace("\n", "").split(";") if l)]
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
    return {k: u[k] for k in ("coins", "inv", "st", "cl", "streak", "ld", "dep")}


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


# ---------- игровая логика ----------
def a_me(u, b, uid):
    return {}


def a_state(u, b, uid):
    return {"cases": CASES, "cat": [[x[0], x[1], x[2]] for x in CAT],
            "cfg": {"cps": CPS, "stars_out_cps": STARS_OUT_CPS, "minstars": MIN_STARS, "rate": RATE, "ton": TON, "minwd": MINWD,
                    "daily": DAILY, "upk": UP_K, "upmax": UP_MAX,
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
        r, a, pick = rnd(), 0, c["items"][0]
        for it in c["items"]:
            a += it[4]
            if r < a: pick = it; break
        i = item(u, BYNAME[pick[1]]); u["inv"].append(i); out.append(i)
        u["st"]["won"] += i["v"]; best(u, i)
    return {"items": out}


def a_sell(u, b, uid):
    ids = set(b.get("ids") or []); got = [i for i in u["inv"] if i["id"] in ids]
    if not got: raise Err("Предмет не найден")
    u["inv"] = [i for i in u["inv"] if i["id"] not in ids]; u["coins"] += sum(i["v"] for i in got)


def a_upgrade(u, b, uid):
    ids = b.get("ids") or ([b.get("id")] if b.get("id") is not None else [])
    sel_items = [i for i in u["inv"] if i["id"] in set(ids)]
    t = BYNAME.get(b.get("target"))
    total_v = sum(i["v"] for i in sel_items)
    if not sel_items or not t or t[2] <= total_v * 1.05: raise Err("Нельзя улучшить")
    ch = min(UP_MAX, UP_K * total_v / t[2]); r = rnd(); win = r < ch
    for it_ in sel_items: u["inv"].remove(it_)
    u["st"]["up"] += 1; new = None
    if win:
        new = item(u, t); u["inv"].append(new); u["st"]["upw"] += 1; u["st"]["won"] += new["v"]; best(u, new)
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
    amt = num(b, "amount", MINWD, 10**9)
    if amt > u["coins"]:
        raise Err("Не хватает 🪙")

    kind = str(b.get("kind") or b.get("mode") or "stars").strip().lower()  # "stars" или "gift"/"nft"
    gift_name = str(b.get("gift") or "").strip()
    inv_id = b.get("inv_id")
    note = str(b.get("note") or b.get("contact") or "").strip()[:120]
    uname = f"@{b['username'].lstrip('@')}" if b.get("username") else (u.get("name") or f"id{uid}")

    # 1. Вывод конкретного подарка или NFT из инвентаря игрока
    if inv_id is not None:
        it = next((i for i in u["inv"] if i["id"] == inv_id), None)
        if not it:
            raise Err("Предмет не найден в инвентаре")
        if amt < it["v"]:
            raise Err(f"Нужно минимум {it['v']} 🪙 для вывода этого предмета")
        u["inv"].remove(it)
        u["coins"] -= it["v"]
        msg = (
            f"📩 Заявка на ручной вывод (NFT / подарок из инвентаря)\n"
            f"Игрок: {uname} (ID: {uid})\n"
            f"Предмет: {it['e']} {it['n']} #{it['num']} ({it['v']} 🪙)\n"
            f"Остаток баланса: {u['coins']} 🪙"
        )
        if note:
            msg += f"\nКомментарий/контакт: {note}"
        asyncio.ensure_future(notify(msg))
        return {"spent": it["v"], "kind": "gift", "gift": it["n"]}

    # 2. Вывод подарка или NFT из каталога по названию (например Bear, Cake, Toy Bear и др.)
    if kind in ("gift", "nft") and gift_name:
        if gift_name not in BYNAME:
            raise Err("Подарок или NFT не найден")
        g_name, g_ico, g_val = BYNAME[gift_name]
        if amt < g_val:
            raise Err(f"Для {g_ico} {g_name} нужно минимум {g_val} 🪙")
        u["coins"] -= g_val
        is_nft = g_name not in {x[0] for x in BASE_GIFTS}
        msg = (
            f"📩 Заявка на ручной вывод ({'NFT' if is_nft else 'Подарок'})\n"
            f"Игрок: {uname} (ID: {uid})\n"
            f"Выбрал: {g_ico} {g_name}\n"
            f"Списано: {g_val} 🪙 | Остаток: {u['coins']} 🪙"
        )
        if note:
            msg += f"\nКомментарий/контакт: {note}"
        asyncio.ensure_future(notify(msg))
        return {"spent": g_val, "kind": kind, "gift": g_name}

    # 3. Вывод в звёздах (по умолчанию)
    stars_cnt = amt // STARS_OUT_CPS
    if stars_cnt < 1:
        raise Err(f"Минимум для вывода в звёздах: {STARS_OUT_CPS} 🪙")
    spend = stars_cnt * STARS_OUT_CPS
    u["coins"] -= spend
    msg = (
        f"📩 Заявка на ручной вывод в ЗВЁЗДАХ\n"
        f"Игрок: {uname} (ID: {uid})\n"
        f"Списано: {spend} 🪙 → К выдаче: {stars_cnt} ⭐\n"
        f"Остаток баланса: {u['coins']} 🪙"
    )
    if note:
        msg += f"\nКомментарий/контакт: {note}"
    asyncio.ensure_future(notify(msg))
    return {"spent": spend, "kind": "stars", "stars": stars_cnt}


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
                    web.get("/api/ton_check", ton_check), web.get("/api/state", api(a_state)), web.post("/api/me", api(a_me)), web.post("/api/stars_invoice", stars_invoice)] +
                   [web.post(f"/api/{n}", api(f)) for n, f in [("open", a_open), ("sell", a_sell), ("upgrade", a_upgrade),
                    ("coin", a_coin), ("dice", a_dice), ("daily", a_daily), ("tier", a_tier), ("task", a_task),
                    ("promo", a_promo), ("withdraw", a_withdraw)]])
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
    async def give(m: Message):                       # /give <id> <монеты>: пополнить/вернуть баланс игроку вручную (только админ)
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
