"""GRINCH BATTLES: сервер игры + Telegram-бот в одном файле.
Все балансы, призы и броски считаются здесь, на сервере (SQLite)."""
import asyncio, os, re, json, hmac, hashlib, math, time, random, sqlite3
from collections import deque
from pathlib import Path
from urllib.parse import parse_qsl
from datetime import datetime, timedelta, timezone
from aiohttp import web, ClientSession

BASE = Path(__file__).parent
# распаковка картинок подарков из assets.zip при первом запуске (если папки assets ещё нет)
if not (BASE / "assets_v2" / "webp").is_dir() and (BASE / "assets_v2.zip").exists():
    import zipfile
    zipfile.ZipFile(BASE / "assets_v2.zip").extractall(BASE)
TOKEN = os.getenv("BOT_TOKEN", "")                     # токен от @BotFather
TON = os.getenv("TON_ADDRESS", "").strip()             # ваш TON-адрес для приёма платежей
GRAM_ADDR = os.getenv("GRAM_ADDRESS", "UQCrBxKkWgHwqRDdHR9W-PzKtpXX76UK1a3Upxfu-FR9xSCL").strip()  # кошелёк для пополнения GRAM
GRAM_RATE = int(os.getenv("COINS_PER_GRAM", "150"))   # ⭐ за 1 GRAM
GRAM_MIN_NANO = 600_000_000                           # минимум 0,60 GRAM (1 GRAM = 10^9 нано)
ADMIN = int(os.getenv("ADMIN_ID", "0") or 0)           # ваш Telegram id (команда /give, заявки на вывод)
RATE = int(os.getenv("COINS_PER_TON") or os.getenv("STARS_PER_TON") or "200")   # сколько звёзд за 1 TON
CPS = 2                                                # звёзд за 1 Telegram Star (1 ⭐ = 2 звёзды)
MIN_STARS, MAX_STARS = 30, 10000                       # минимум и максимум одного пополнения Stars
MINWD = max(500, int(os.getenv("MIN_WITHDRAW", "500")))   # вывод не меньше 500 звёзд, обрабатывается вручную
PORT = int(os.getenv("PORT", "8080"))
URL = (os.getenv("WEBAPP_URL")
       or (("https://" + os.getenv("RAILWAY_PUBLIC_DOMAIN")) if os.getenv("RAILWAY_PUBLIC_DOMAIN") else "")
       or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")
PROMOS = {
    "GRINCH": 10, "WINTER5": 5, "SNOW10": 10, "GIFT20": 20, "NEWYEAR50": 50,
    "FROST15": 15, "ELF25": 25, "MAGIC30": 30, "NORTH40": 40, "XMAS55": 50
}                                                      # стандартные промокоды (один раз на игрока)
REF_BONUS_COINS = 5                                    # реферал: реальные звёзды пригласившему за каждого друга
REF_MIN_OPEN = 3                                       # друг не пустой: открыл минимум 3 кейса или пополнил баланс
REF_MIN_WD = 30                                        # вывод реферальных звёзд от 30 (вручную)
CUSTOM_PROMO_OWNER_COINS = 20                          # создателю промокода при активации другим игроком
CUSTOM_PROMO_USER_COINS = 25                           # игроку, активировавшему чужой промокод
UP_K, UP_MAX = 90, 85                                  # апгрейд: шанс = 90% * цена/цена цели, максимум 85%
FREE_CASE_CD = 86400                                   # бесплатный кейс раз в 24 часа

DB = sqlite3.connect(os.getenv("DB_PATH", str(BASE / "data.db")), isolation_level=None)
DB.execute("create table if not exists users(id integer primary key, data text)")
DB.execute("create table if not exists claims(h text primary key)")
DB.execute("create table if not exists custom_promos(code text primary key, owner_id integer not null, uses integer not null default 0)")
SR = random.SystemRandom()
rnd = lambda: SR.random() * 100

# ---------- каталог призов ----------
BASE_GIFTS = [("Bear", "🧸", 15), ("Heart", "💝", 15), ("Gift", "🎁", 25), ("Rose", "🌹", 25), ("Cake", "🎂", 50),
              ("Bouquet", "💐", 50), ("Rocket", "🚀", 50), ("Champagne", "🍾", 50), ("Trophy", "🏆", 100),
              ("Ring", "💍", 100), ("Diamond", "💎", 100)]
NFTS = [(n, "🎁", 1) for n in ["Artisan Brick", "Astral Shard", "B-Day Candle", "Berry Box", "Big Year", "Bling Binky", "Bonded Ring", "Bow Tie", "Bunny Muffin", "Candy Cane", "Clover Pin", "Cookie Heart", "Crystal Ball", "Cupid Charm", "Desk Calendar", "Diamond Ring", "Durov's Cap", "Easter Egg", "Electric Skull", "Eternal Candle", "Eternal Rose", "Evil Eye", "Faith Amulet", "Flying Broom", "Fresh Socks", "Gem Signet", "Genie Lamp", "Ginger Cookie", "Hanging Star", "Happy Brownie", "Heart Locket", "Heroic Helmet", "Hex Pot", "Holiday Drink", "Homemade Cake", "Hypno Lollipop", "Ice Cream", "Input Key", "Instant Ramen", "Ion Gem", "Ionic Dryer", "Jack-in-the-Box", "Jelly Bunny", "Jester Hat", "Jingle Bells", "Jolly Chimp", "Joyful Bundle", "Khabib's Papakha", "Kissed Frog", "Light Sword", "Lol Pop", "Loot Bag", "Love Candle", "Love Potion", "Low Rider", "Lunar Snake", "Lush Bouquet", "Mad Pumpkin", "Magic Potion", "Mighty Arm", "Mini Oscar", "Money Pot", "Moon Pendant", "Mousse Cake", "Nail Bracelet", "Neko Helmet", "Party Sparkler", "Perfume Bottle", "Pet Snake", "Plush Pepe", "Precious Peach", "Pretty Posy", "Record Player", "Restless Jar", "Sakura Flower", "Santa Hat", "Scared Cat", "Sharp Tongue", "Signet Ring", "Skull Flower", "Sky Stilettos", "Sleigh Bell", "Snake Box", "Snoop Cigar", "Snoop Dogg", "Snow Globe", "Snow Mittens", "Spiced Wine", "Spring Basket", "Spy Agaric", "Star Notepad", "Stellar Rocket", "Swag Bag", "Swiss Watch", "Tama Gadget", "Top Hat", "Toy Bear", "Trapped Heart", "UFC Strike", "Valentine Box", "Vintage Cigar", "Voodoo Doll", "Westside Sign", "Whip Cupcake", "Winter Wreath", "Witch Hat", "Xmas Stocking", "Timeless Book", "Vice Cream", "Victory Medal", "Pool Float", "Surge Board", "Chill Flame", "Mood Pack", "Rare Bird", "Durov's Glasses", "Liberty Figure", "Triple Meow", "Algorithm Cup", "Intelligence Cup", "White Gilded", "The Creation", "Digital Rain", "Ghostface"]]  # все NFT из архива TelegramGiftsAssests (цена = MRKT, см. MARKET_GRAM)
NFTS2 = []
NFTS3 = []
JUNK = [("Snowball", "⚪", 1), ("Pine Cone", "🌰", 2), ("Coal", "🪨", 3), ("Icicle", "🔹", 5), ("Old Sock", "🧦", 7),
        ("Cookie Crumb", "🍘", 9), ("Ribbon", "🎀", 12)]
GIFT_MAP = json.loads((BASE / "gift_map.json").read_text(encoding="utf-8"))
# ---------- рыночные цены: floor в GRAM (Sales Tracker, 12.12.2026); звёзды = GRAM * курс ----------
MARKET_GRAM = {}
for _part in "Artisan Brick|81.2736;Astral Shard|132.5694;B-Day Candle|5.5284;Berry Box|10.302;Big Year|4.8348;Bling Binky|29.2434;Bonded Ring|47.7258;Bow Tie|6.5382;Bunny Muffin|9.4763;Candy Cane|4.7838;Clover Pin|5.8854;Cookie Heart|6.0078;Crystal Ball|14.5962;Cupid Charm|24.99;Desk Calendar|6.4668;Diamond Ring|39.372;Durov's Cap|424.32;Easter Egg|4.947;Electric Skull|30.8958;Eternal Candle|7.0686;Eternal Rose|30.8448;Evil Eye|9.588;Faith Amulet|6.5994;Flying Broom|13.6986;Fresh Socks|5.1816;Gem Signet|71.3184;Genie Lamp|38.454;Ginger Cookie|5.5284;Hanging Star|10.8018;Happy Brownie|5.1816;Heart Locket|1545.2898;Heroic Helmet|188.6796;Hex Pot|5.6916;Holiday Drink|5.2326;Homemade Cake|5.8038;Hypno Lollipop|5.3346;Ice Cream|4.7838;Input Key|7.0788;Instant Ramen|4.6716;Ion Gem|77.4792;Ionic Dryer|18.0234;Jack-in-the-Box|5.2938;Jelly Bunny|10.6386;Jester Hat|5.0388;Jingle Bells|10.71;Jolly Chimp|9.8838;Joyful Bundle|9.3432;Khabib's Papakha|29.733;Kissed Frog|55.9878;Light Sword|7.242;Lol Pop|4.7634;Loot Bag|140.5152;Love Candle|13.26;Love Potion|17.3196;Low Rider|80.5596;Lunar Snake|4.743;Lush Bouquet|6.528;Mad Pumpkin|13.6476;Magic Potion|68.3094;Mighty Arm|130.56;Mini Oscar|73.4298;Money Pot|5.661;Moon Pendant|7.1298;Mousse Cake|5.5794;Nail Bracelet|138.312;Neko Helmet|42.738;Party Sparkler|5.7018;Perfume Bottle|85.68;Pet Snake|5.0592;Plush Pepe|6936.0;Precious Peach|274.38;Pretty Posy|5.8038;Record Player|14.7084;Restless Jar|6.2065;Sakura Flower|12.1607;Santa Hat|8.9352;Scared Cat|287.2728;Sharp Tongue|52.7034;Signet Ring|38.556;Skull Flower|13.6476;Sky Stilettos|24.7044;Sleigh Bell|10.3038;Snake Box|4.7532;Snoop Cigar|17.3604;Snoop Dogg|6.63;Snow Globe|8.109;Snow Mittens|9.69;Spiced Wine|5.5896;Spring Basket|6.5076;Spy Agaric|7.4664;Star Notepad|5.3958;Stellar Rocket|5.6304;Swag Bag|6.6504;Swiss Watch|65.535;Tama Gadget|6.0384;Top Hat|10.7712;Toy Bear|38.7396;Trapped Heart|20.5632;UFC Strike|19.1964;Valentine Box|14.1286;Vintage Cigar|45.6756;Voodoo Doll|43.8396;Westside Sign|127.4898;Whip Cupcake|4.7634;Winter Wreath|5.8242;Witch Hat|6.5382;Xmas Stocking|4.7838;Timeless Book|5.3652;Vice Cream|4.7226;Victory Medal|5.2377;Pool Float|4.7838;Surge Board|7.8336;Chill Flame|4.7532;Mood Pack|5.1918;Rare Bird|31.8036;Durov's Glasses|141.831;Liberty Figure|6.4362;Triple Meow|0.0;Algorithm Cup|1754.9916;Intelligence Cup|1040.4;White Gilded|0.0;The Creation|0.0;Digital Rain|0.0;Ghostface|0.0".split(";"):
    _n, _v = _part.rsplit("|", 1)
    MARKET_GRAM[_n.strip()] = float(_v)
def _mkt(lst):
    return [(n, e, round(MARKET_GRAM[n] * RATE) if n in MARKET_GRAM else v) for n, e, v in lst]
NFTS = _mkt(NFTS); NFTS2 = _mkt(NFTS2); NFTS3 = _mkt(NFTS3)
NFT_SET = {x[0] for x in NFTS + NFTS2 + NFTS3}
BACKDROPS = ["Black", "Onyx Black", "Midnight Blue", "Emerald Green", "Ruby Red", "Sapphire", "Silver", "Gold", "Violet", "Sky Blue", "Sea Green", "Pearl White"]
CAT = sorted(JUNK + BASE_GIFTS + NFTS + NFTS2 + NFTS3, key=lambda x: x[2])
SCALE = 10000 / 150000                                 # самый дорогой кейс = 10 000 ⭐ (исходный максимум 150 000)
CASE_CAP = 13000                                       # самый дорогой кейс не больше 13 000 ⭐
def _cprice(p):
    x = p * SCALE
    if x > 1000: x = 1000 * (x / 1000) ** 0.524        # сжатие: 133 333 -> 12 990
    return min(CASE_CAP, max(50, round(x)))
def _val(v):
    x = v * SCALE
    if x > 15000: x = 15000 * (x / 15000) ** 0.5
    return max(1, round(x))
CAT = [(n, e, _val(v)) for n, e, v in CAT]
BYNAME = {x[0]: x for x in CAT}
assert len(BYNAME) == len(CAT), "дубли названий в каталоге"
rar = lambda v: "c" if v < 100 else "u" if v < 1000 else "r" if v < 10000 else "e" if v < 100000 else "l"

# ---------- кейсы ----------
SLOT_M = [0.15, 0.4, 0.8, 1.3, 2.2, 4.0, 10.0, 25.0]
TOP_P = [0, 0, 0, 0, 0, 0.3, 0.02, 0.002]
TARGET = 0.88
MAX_OVERLAP = 3


def _pick_items(P, rng, usage, prev, pool=None):
    src = CAT if pool is None else pool
    cand = [sorted(src, key=lambda x: abs(math.log(x[2] / (P * m))) + 0.35 * usage.get(x[0], 0))[:6] for m in SLOT_M]
    for _ in range(300):
        ch = []
        for opts in cand:
            free = [x for x in opts if x not in ch]
            if not free: break
            ch.append(rng.choice(free[:4]))
        if len(ch) < 8: continue
        ch.sort(key=lambda x: x[2])
        if len({x[2] for x in ch}) < 3: continue
        if any(len(set(ch) & set(p)) > MAX_OVERLAP for p in prev): continue
        return ch
    return None


def _solve(vals, P):
    S = 100 - sum(TOP_P[5:])
    top = sum(TOP_P[k] * vals[k] for k in range(5, 8)) / 100
    tgt = TARGET * P - top
    if not (vals[0] * S / 100 < tgt < vals[4] * S / 100): return None
    a, b = -12.0, 12.0
    for _ in range(100):
        g = (a + b) / 2
        w = [v ** -g for v in vals[:5]]; s = sum(w)
        ev = sum(S * x / s * v for x, v in zip(w, vals[:5])) / 100
        if ev > tgt: a = g
        else: b = g
    w = [v ** -g for v in vals[:5]]; s = sum(w)
    p = [round(S * x / s, 3) for x in w] + TOP_P[5:]
    i = p.index(max(p[:5]))
    p[i] = round(p[i] + 100 - sum(p), 3)
    return p


def make_case(i, price, name, ico, hue, rng, usage, prev, pool=None):
    items = _pick_items(price, rng, usage, prev, pool)
    if not items: return None
    vals = [x[2] for x in items]
    p = _solve(vals, price)
    if p is None: return None
    rtp = sum(pi * v for pi, v in zip(p, vals)) / 100 / price
    if abs(rtp - TARGET) > 0.002: return None
    for x in items: usage[x[0]] = usage.get(x[0], 0) + 1
    prev.append(items)
    return {"id": f"c{i}", "name": name, "ico": ico, "hue": hue, "price": price,
            "items": [[x[1], x[0], x[2], rar(x[2]), pi] for x, pi in zip(items, p)], "rtp": round(rtp * 100)}


RAW = """9|Фарм Кейс|🌾|95;15|Мандарин|🍊|30;19|Ириска|🍬|20;29|Снежок|⛄|200;39|Подснежник|🌼|160;49|Варежки|🧤|210;59|Ледышка|🧊|190;65|Ёлочка|🎄|150;79|Шишка|🌰|25;99|Пряник|🍪|25;
129|Гирлянда|💡|50;149|Метель|🌨️|215;179|Снеговик|☃️|205;199|Иней|❄️|190;249|Лыжи|🎿|205;299|Оленята|🦌|30;349|Шарфик|🧣|350;399|Каток|⛸️|195;
499|Камин|🔥|15;599|Варенье|🍓|340;699|Глинтвейн|🍷|345;799|Сани|🛷|20;999|Сугроб|🏔️|205;1499|Северное сияние|🌌|165;1999|Санта|🎅|355;
2499|Северный полюс|🧭|195;2999|Рождество|🔔|45;3999|Ледник|🧊|185;4999|Полярная ночь|🌙|250;6999|Хрусталь|🔮|275;9999|Зимняя сказка|✨|230;
14999|Королева льдов|👸|200;19999|Легенда Гринча|💚|120;29999|Бог метели|🌀|260;49999|Ледяной король|🤴|220;74999|Вечная зима|☄️|240;99999|Золотая метель|🏆|48;12|Снежинка|❄️|200;27|Какао|☕|20;35|Мини-ёлка|🎄|150;8999|Ледяной дворец|🏰|230;39999|Императрица зимы|👑|260;6|Крошка|🧁|210;20|Варежка-мини|🧤|230;45|Снежный кекс|🍰|200;12999|Туманный лес|🌲|160;24999|Северный каприз|🦄|260;59999|Ледяная корона|👑|230;149999|Ледяной титан|🗿|220;5|Снежная капля|💧|200;299999|Вечный лёд|🧊|230;7|Искорка|✨|200;8|Ягодка|🫐|350;11|Лесной чай|🍵|20;13|Зимний ёж|🦔|180;16|Пушистик|🐧|330;22|Ледяная рыбка|🐟|210;33|Снежный ангел|👼|160;38|Колокольчик|🛎️|40;55|Зимняя сова|🦉|190;68|Тёплый плед|🧣|240;85|Ледяная роза|🌸|330;110|Санный путь|🛝|200;160|Снеговой медведь|🐻‍❄️|250;230|Хрустальный лес|💠|160;330|Полярный волк|🐺|270;470|Ледяной замок|🏯|220;650|Ночной иней|🌠|180;880|Зимняя звезда|🌟|260;1250|Красный бант|🎀|240;1750|Ледяной фонарь|🏮|200;2600|Шоколадный замок|🍫|210;3600|Метеор|☄️|230;5200|Северный олень|🦌|190;7300|Ледяной кристалл|🔷|260;10500|Серебряная ель|🌲|170;17000|Зимний дракон|🐉|240;28000|Вьюжный трон|🪑|220;79999|Полярный принц|🤴|250;45000|Ледяной щит|🛡️|230;2222|Мубарак|🌙|260;3333|Pepe Mini|🐸|120;6000|NFT Маска Мини|🎭|180;12000|UFS Коллекция|🛸|210;69999|Вариации Pepe|🐸|290;89999|Мубарак Премиум|🕌|230;249999|NFT Маска|🎭|200;499999|UFS Элит|🛸|250;999999|Коллекция Легенд|🏛️|270;1999999|Коллекция Титанов|⚡|280;1500|Неоновый город|🌃|280;4500|Пляжный курорт|🏝️|190;9500|Угон|🚗|210;30000|Ограбление|💰|250;70000|Криминал|🕶️|270;150000|Ночная погоня|🚨|240;160000|Вертолёт GTA|🚁|230;10|Мини-подарок|🎀|210;12|Сладкий набор|🍬|330;
75|Открытка|💌|300;189|Снежные шары|🔮|210;275|Пуховик|🧥|200;520|Снежный барс|🐆|40;890|Ледокол|🚢|210;1350|Полярная сова|🦉|250;2750|Фейерверк|🎆|300;4250|Бенгальский огонь|🎇|45;7700|Королевский олень|🦌|300;11500|Ледяная гавань|⚓|200;18500|Чёрный лёд|🖤|270;34000|Гринч-босс|👹|120;2500|Бандитский гараж|🔧|250;16000|Ограбление банка|🏦|230;52000|Вечерний Вегас|🎰|45
"""
ROWS = sorted((l.split("|") for l in RAW.replace("\n", "").split(";") if l.strip()), key=lambda r: int(r[0]))
GTA = {"Неоновый город", "Пляжный курорт", "Угон", "Ограбление", "Криминал", "Ночная погоня", "Вертолёт GTA", "Бандитский гараж", "Ограбление банка", "Вечерний Вегас"}


def secof(name, price):
    if name in GTA: return "GTA VI"
    if price >= 100000: return "Легенды"
    return "Зима"


_rng, _usage, _prev = random.Random(2031), {}, []
CASES = []
_low = 0
for i, (p, n, e, h) in enumerate(ROWS):
    pp = int(p)
    if pp * SCALE < 50:                       # самые дешёвые кейсы: разносим цены от 50 до ~75 звёзд
        pp = 750 + 25 * _low; _low += 1
    c = make_case(i, _cprice(pp), n, e, int(h), _rng, _usage, _prev)
    if c:
        c["sec"] = secof(n, c["price"])
        CASES.append(c)
# Новые кейсы: генерируются ПОСЛЕ основных, поэтому состав старых кейсов не меняется
RAW_NEW = """350|Новогодний микс|🎁|200;1800|Северный ветер|🌬️|190;4000|Снежный трон|👑|250;15000|Гринч и звёзды|⭐|260;60000|Королевская коллекция|🏰|240;"""
_rng2 = random.Random(2027)
for k, line in enumerate(l for l in RAW_NEW.replace("\n", "").split(";") if l.strip()):
    p, n, e, h = line.split("|")
    c = make_case(100 + k, _cprice(int(p)), n, e, int(h), _rng2, _usage, _prev)
    if c:
        c["sec"] = secof(n, c["price"])
        CASES.append(c)
# ---------- новые NFT и кейсы без повторов ----------
# Каждый новый кейс берёт только предметы, которых нет ни в одном другом кейсе.
# Новые NFT-коллекции (названия из публичных каталогов, картинки рисуем сами)
# формат: (название, эмодзи-заглушка, внутренняя стоимость в звёздах)
NFTS4 = []
NFTS5 = []
NFTS4 = NFTS4 + NFTS5
# ---------- все подарки из архива cdn-telegram-gifts (gift_map.json): новые NFT ----------
GIFT_MAP = json.loads((BASE / "gift_map.json").read_text(encoding="utf-8"))
_known = set(BYNAME) | {x[0] for x in NFTS4}
NFTS4 = NFTS4 + [(n, "🎁", max(1, int(g["stars"] or 10))) for n, g in GIFT_MAP.items() if n not in _known]
NFTS4 = _mkt(NFTS4)
NEW_POOL = [(n, e, _val(v)) for n, e, v in NFTS4]
assert not ({x[0] for x in NEW_POOL} & set(BYNAME)), "дубли названий новых NFT"
NFT_SET.update(x[0] for x in NEW_POOL)
BYNAME.update({x[0]: x for x in NEW_POOL})
RAW_UNIQUE = """1800|Снежный сундук|🎁|205;2400|Ледяной кубок|🏆|230;3100|Полярный замок|🏰|215;4100|Звёздный ларец|🌟|240;6400|Северное сокровище|💎|250;8600|Морозный трон|👑|225;12000|Сказочная шкатулка|🧸|235;350|Ледяная шкатулка|📦|200;1200|Полярный сундук|🧰|210;2800|Северная казна|⭐|230;5500|Зимний караван|🐪|190;11000|Вьюжная башня|🗼|250;22000|Королевский сани|🛷|240;40000|Ледяной престол|🪄|260;75000|Вечная аврора|🌌|270;110000|Снежный чертог|🏛️|210;160000|Зимний трон|👑|230;"""
USED = {it[1] for c in CASES for it in c["items"]}
for k, line in enumerate(l for l in RAW_UNIQUE.replace("\n", "").split(";") if l.strip()):
    p, n, e, h = line.split("|")
    pool = [x for x in NEW_POOL if x[0] not in USED]
    c = make_case(200 + k, _cprice(int(p)), n, e, int(h), random.Random(3000 + k), {}, [], pool)
    if c:
        c["sec"] = secof(n, c["price"])
        CASES.append(c)
        USED.update(it[1] for it in c["items"])
# ---------- кейсы из подарков архива: каждый кейс собирается из новых NFT ----------
ZIP_POOL = [x for x in NEW_POOL if x[0] in GIFT_MAP]
ZIP_CASE_NAMES = ["Архивный ларец", "Подарочный кейс", "Ледяная коробка", "Звёздная шкатулка", "Северный сундук", "Зимний сейф",
                  "Снежный мешок", "Морозный сундук", "Кристальный ларец", "Праздничный кейс", "Вьюжный ящик", "Полярный ларец",
                  "Сказочный сундук", "Золотой кейс", "Ночной ларец", "Санный кейс", "Ёлочный кейс", "Метельный сейф",
                  "Королевский ларец", "Ледяной арсенал", "Легенда архива", "Царский кейс", "Вечный сундук", "Титановый ларец"]
_zip_usage = {}
for _k, _nm in enumerate(ZIP_CASE_NAMES):
    _zc = None
    for _t in range(400):
        _zc = make_case(300 + _k, 40 + 9 * _k + (_t % 40) * 4, _nm, "🎁", 200 + (_k * 23) % 70,
                        random.Random(5000 + _k * 97 + _t), _zip_usage, [], ZIP_POOL)
        if _zc: break
    if _zc:
        _zc["sec"] = secof(_nm, _zc["price"])
        CASES.append(_zc)
# ---------- 5 бонусных кейсов из подарков архива (дорогие) ----------
BONUS_CASE_NAMES = ["Королевский ледник", "Легенда полюса", "Алмазная вьюга", "Императорский сундук", "Звёздный трон"]
for _k, _nm in enumerate(BONUS_CASE_NAMES):
    _zc = None
    for _t in range(400):
        _zc = make_case(400 + _k, 200 + 50 * _k + (_t % 40) * 3, _nm, "👑", 210 + _k * 17,
                        random.Random(7000 + _k * 131 + _t), {}, [], ZIP_POOL)
        if _zc: break
    if _zc:
        _zc["sec"] = secof(_nm, _zc["price"])
        CASES.append(_zc)
# ---------- уникальные цены кейсов: от 5 до 15 000 звёзд, ни одна не совпадает ----------
PRICE_MIN, PRICE_MAX = 5, 15000
_meta = sorted(CASES, key=lambda c: c["price"])
_meta += [{"name": f"Кейс {k}", "ico": "🎁", "hue": (k * 53) % 360, "price": 0} for k in range(70)]  # запас: больше кейсов
_meta.sort(key=lambda c: c["price"])
_targets = []
for _k in range(len(_meta)):
    _t = round(PRICE_MIN * (PRICE_MAX / PRICE_MIN) ** (_k / max(1, len(_meta) - 1)))
    while _targets and _t <= _targets[-1]: _t = _targets[-1] + 1
    _targets.append(_t)
_rng3, _usage3, _all = random.Random(4041), {}, CAT + NEW_POOL
_rebuilt = []
_taken = set()  # наполнение кейсов не совпадает ни с одним другим кейсом
for _k, (_old, _t) in enumerate(zip(_meta, _targets)):
    _c = None
    for _ in range(120):
        _cand = make_case(_k, _t, _old["name"], _old["ico"], _old["hue"], _rng3, _usage3, [], _all)
        if _cand and frozenset(x[1] for x in _cand["items"]) not in _taken:
            _c = _cand
            break
    if _c:
        _taken.add(frozenset(x[1] for x in _c["items"]))
        _c["sec"] = secof(_old["name"], _c["price"])
        _rebuilt.append(_c)
CASES = _rebuilt
assert len({c["price"] for c in CASES}) == len(CASES), "цены кейсов должны быть уникальны"
CASES.sort(key=lambda c: c["price"])
# названия кейсов = название самого дорогого предмета внутри (чтобы название соответствовало содержимому)
_seen = {}
for _c in CASES:
    _top = max(_c["items"], key=lambda i: i[2])
    _nm = _top[1]
    _seen[_nm] = _seen.get(_nm, 0) + 1
    _c["name"] = _nm if _seen[_nm] == 1 else f"{_nm} #{_seen[_nm]}"
    _c["ico"] = _top[0]
# ---------- особые кейсы: 2 NFT, дешёвый (99,5%) ниже цены кейса, дорогой (0,5%) выше ----------
_sp_pool = sorted([(n, e, v) for n, e, v in CAT + NEW_POOL if n in NFT_SET], key=lambda x: x[2])
_used_prices = {c["price"] for c in CASES}
for _k, (_nm, _ico) in enumerate([("Персик", "🍑"), ("Медальон", "🏅"), ("Золотой персик", "🍊"), ("Королевский медальон", "🥇")]):
    _cheap = _sp_pool[len(_sp_pool) // 3 + _k * 5]
    _big = _sp_pool[-(3 + _k * 2)]
    _P = round((0.995 * _cheap[2] + 0.005 * _big[2]) / 0.88)
    while _P in _used_prices or _P <= _cheap[2]: _P += 1
    assert _big[2] > _P, "дорогой предмет должен быть выше цены кейса"
    _used_prices.add(_P)
    _sp = {"id": f"sp{_k}", "name": _nm, "ico": _ico, "hue": (330 + _k * 40) % 360, "price": _P,
           "items": [[_cheap[1], _cheap[0], _cheap[2], rar(_cheap[2]), 99.5], [_big[1], _big[0], _big[2], rar(_big[2]), 0.5]],
           "rtp": 88, "sec": secof(_nm, _P)}
    CASES.append(_sp)
CASES.sort(key=lambda c: c["price"])
CASEBY = {c["id"]: c for c in CASES}

TIERS = [(200, "Bear"), (600, "Cake"), (2000, "Trophy"), (6000, "Snow Mittens"), (20000, "Homemade Cake"), (60000, "Jack-in-the-Box")]
TASKS = [("t1", "Открой 5 кейсов", "open", 5, 5), ("t2", "Сделай 3 апгрейда", "up", 3, 10), ("t3", "Сыграй 10 игр", "g", 10, 5)]
DAILY = [1, 2, 3, 4, 5, 7, 15]

# Ежедневный бесплатный кейс (от 4 до 70 звёзд)
FREE_CASE_ITEMS = [
    ["⭐", "4 Монеты", 4, "c", 32.0],
    ["⭐", "8 Монет", 8, "c", 26.0],
    ["⭐", "15 Монет", 15, "u", 18.0],
    ["⭐", "25 Монет", 25, "u", 12.0],
    ["⭐", "35 Монет", 35, "r", 6.5],
    ["⭐", "50 Монет", 50, "e", 3.5],
    ["⭐", "60 Монет", 60, "e", 1.5],
    ["⭐", "70 Монет", 70, "l", 0.5],
]

# ---------- пользователи ----------
class Err(Exception): pass


def new_user():
    return {"coins": 0, "inv": [], "st": {"open": 0, "spent": 0, "won": 0, "best": None, "up": 0, "upw": 0, "g": 0, "gw": 0,
                                         "refs": 0, "ref_coins": 0, "promo_uses": 0, "promo_coins": 0},
            "cl": {}, "streak": 0, "ld": 0, "dep": 0, "nid": 1, "name": "", "fc_ts": 0,
            "ref_by": None, "ref_done": False, "custom_promo": "", "ref_stars": 0}


def load(uid):
    r = DB.execute("select data from users where id=?", (uid,)).fetchone()
    u = json.loads(r[0]) if r else new_user()
    if "fc_ts" not in u: u["fc_ts"] = 0
    if "ref_by" not in u: u["ref_by"] = None
    if "ref_done" not in u: u["ref_done"] = False
    if "ref_stars" not in u: u["ref_stars"] = 0
    if "custom_promo" not in u: u["custom_promo"] = ""
    st = u.setdefault("st", {})
    for k in ("refs", "ref_coins", "promo_uses", "promo_coins"):
        if k not in st: st[k] = 0
    return u


def save(uid, u):
    DB.execute("insert or replace into users(id,data) values(?,?)", (uid, json.dumps(u, ensure_ascii=False)))


def apply_ref_start(uid, u, ref_code):
    if not ref_code or u.get("ref_by") or u.get("ref_done"):
        return
    s = str(ref_code).strip()
    if not s.startswith("ref_"):
        return
    try:
        inv_id = int(s[4:])
    except ValueError:
        return
    if inv_id <= 0 or inv_id == uid:
        return
    if DB.execute("select 1 from users where id=?", (inv_id,)).fetchone():
        u["ref_by"] = inv_id


def check_ref_reward(uid, u, case_price=None):
    if u.get("ref_done") or not u.get("ref_by"):
        return False
    if not (u["st"]["open"] >= REF_MIN_OPEN or u.get("dep", 0) > 0):
        return False  # приглашённый пустой: ещё не открыл 3 кейса и не пополнял
    inv_id = int(u["ref_by"])
    u["ref_done"] = True
    if inv_id == uid:
        return False
    inv = load(inv_id)
    inv["ref_stars"] = inv.get("ref_stars", 0) + REF_BONUS_COINS
    inv["st"]["refs"] += 1
    inv["st"]["ref_coins"] += REF_BONUS_COINS
    save(inv_id, inv)
    return True


def item(u, x, src=""):
    i = {"id": u["nid"], "e": x[1], "n": x[0], "v": x[2], "r": rar(x[2]), "num": SR.randint(100, 9999),
         "bd": SR.choice(BACKDROPS) if x[0] in NFT_SET else ""}
    u["nid"] += 1
    return i


def best(u, i):
    if not u["st"]["best"] or i["v"] > u["st"]["best"]["v"]:
        u["st"]["best"] = i


# ---------- живая лента выигрышей ----------
FEED = deque(maxlen=40)
ONLINE = {}                                            # uid -> время последнего запроса
FEED_MIN = int(os.getenv("FEED_MIN", "50"))


def feed_add(u, i, src):
    if i["v"] < FEED_MIN or u.get("hidden"): return
    FEED.append({"name": str(u.get("name", ""))[:24], "photo": u.get("photo", ""), "e": i["e"], "n": i["n"],
                 "v": i["v"], "r": i["r"], "src": src, "t": int(time.time())})


def a_online(u, b, uid):
    now = time.time()
    for k in [k for k, t in ONLINE.items() if now - t > 180]: del ONLINE[k]
    return {"online": len(ONLINE)}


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


BOT_USERNAME = os.getenv("BOT_USERNAME", "").strip().lstrip("@")


def pub(u):
    d = {k: u.get(k) for k in ("coins", "inv", "st", "cl", "streak", "ld", "dep", "fc_ts", "ref_by", "ref_done", "custom_promo", "ref_stars")}
    d["hidden"] = bool(u.get("hidden"))
    d["now"] = int(time.time())
    g = u.get("mines")
    if g:
        k = len(g["open"])
        d["mg"] = {"bet": g["bet"], "m": g["m"], "open": g["open"],
                   "mult": mines_mult(k, g["m"]) if k else 1.0,
                   "next": mines_mult(k + 1, g["m"]) if k + 1 <= 25 - g["m"] else None}
    c = u.get("crash")
    if c: d["cr"] = {"bet": c["bet"], "t": time.time() - c["t0"]}
    t = u.get("tower")
    if t: d["tw"] = {"bet": t["bet"], "k": t["k"], "picks": t.get("picks", []), "mult": tower_mult(t["k"]) if t["k"] else 1.0}
    return d


VISITS = {}                                            # uid -> когда в последний раз слали вам уведомление о заходе
VISIT_PAUSE = int(os.getenv("VISIT_PAUSE_MIN", "30")) * 60   # не чаще 1 уведомления на игрока за N минут (по умолчанию 30)
VISIT_SELF = os.getenv("VISIT_NOTIFY_SELF", "") == "1"       # =1 чтобы получать уведомления и о своих заходах (для проверки)


def visit_text(tu, is_new):
    name = " ".join(x for x in (tu.get("first_name", ""), tu.get("last_name", "")) if x).strip() or "без имени"
    lines = ["🆕 Новый игрок зашёл в игру" if is_new else "👋 Игрок зашёл в игру", f"Имя: {name}"]
    if tu.get("username"): lines.append(f"Ник: @{tu['username']}")
    lines.append(f"ID: {tu['id']}")
    if tu.get("language_code"): lines.append(f"Язык: {tu['language_code']}")
    if tu.get("is_premium"): lines.append("Telegram Premium: да")
    lines.append(f"Сейчас в игре: {len(ONLINE)}")
    return "\n".join(lines)


def api(fn):
    async def h(req):
        tu = tg_user(req)
        if not tu: return web.json_response({"ok": False, "err": "Откройте игру через Telegram"}, status=401)
        try: body = await req.json() if req.method == "POST" else {}
        except Exception: body = {}
        if not isinstance(body, dict): body = {}
        uid = tu["id"]
        now = time.time()
        if ADMIN and (uid != ADMIN or VISIT_SELF) and now - VISITS.get(uid, 0) > VISIT_PAUSE:
            VISITS[uid] = now
            is_new = DB.execute("select 1 from users where id=?", (uid,)).fetchone() is None
            asyncio.ensure_future(notify(visit_text(tu, is_new)))
        ONLINE[uid] = time.time(); u = load(uid); u["name"] = tu.get("first_name", ""); u["photo"] = tu.get("photo_url", "")
        if body.get("start_param"):
            apply_ref_start(uid, u, body.get("start_param"))
        settle(u)
        try:
            res = fn(u, body, uid) or {}
        except Err as e:
            save(uid, u)
            return web.json_response({"ok": False, "err": str(e), "user": pub(u)})
        except Exception:
            import traceback; traceback.print_exc()
            return web.json_response({"ok": False, "err": "Ошибка сервера, попробуйте ещё раз"})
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
    return {"cases": CASES, "cat": [[x[0], x[1], x[2]] for x in CAT], "nft": sorted(NFT_SET),
            "cfg": {"cps": CPS, "minstars": MIN_STARS, "rate": RATE, "ton": TON, "minwd": MINWD, "daily": DAILY, "upk": UP_K, "upmax": UP_MAX,
                    "tiers": [[n, g, BYNAME[g][1], BYNAME[g][2]] for n, g in TIERS],
                    "tasks": [list(t) for t in TASKS], "wheel": WHEEL, "crashk": CRASH_K, "slots": [[s, m] for s, _, m in SLOT_SYM],
                    "tw": [tower_mult(k) for k in range(1, TOWER_K + 1)], "plinko": PLINKO, "gram": {"addr": GRAM_ADDR, "memo": f"GB:{uid}", "rate": GRAM_RATE, "min": round(GRAM_MIN_NANO / 1e9, 2)} if GRAM_ADDR else None, "freecase": FREE_CASE_ITEMS, "freecd": FREE_CASE_CD, "bot_user": BOT_USERNAME,
                    "ref_bonus": REF_BONUS_COINS, "ref_min_wd": REF_MIN_WD, "ref_min_open": REF_MIN_OPEN,
                    "promo_owner_coins": CUSTOM_PROMO_OWNER_COINS, "promo_user_coins": CUSTOM_PROMO_USER_COINS}}


def roll_case(c):
    r, a = rnd(), 0
    for it in c["items"]:
        a += it[4]
        if r < a: return it
    return c["items"][0]


PITY_EVERY = int(os.getenv("PITY_EVERY", "10"))


def roll_pity(c):
    a, b = roll_case(c), roll_case(c)
    return a if a[2] >= b[2] else b


def roll_guar(c):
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
    if u["coins"] < cost: raise Err("Не хватает ⭐")
    u["coins"] -= cost; u["st"]["spent"] += cost; u["st"]["open"] += n
    ref_paid = check_ref_reward(uid, u, c["price"])
    out = []
    pity = u.setdefault("pity", {})
    for j in range(n):
        pity[c["id"]] = pity.get(c["id"], 0) + 1
        pick = roll_pity(c) if PITY_EVERY and pity[c["id"]] % PITY_EVERY == 0 else roll_case(c)
        i = item(u, BYNAME[pick[1]]); u["inv"].append(i); out.append(i); feed_add(u, i, "case")
        u["st"]["won"] += i["v"]; best(u, i)
    return {"items": out, "ref_paid": ref_paid}


def a_free_case(u, b, uid):
    now = int(time.time())
    last = int(u.get("fc_ts") or 0)
    if now - last < FREE_CASE_CD:
        rem = FREE_CASE_CD - (now - last)
        raise Err(f"Бесплатный кейс будет доступен через {rem // 3600}ч {(rem % 3600) // 60}м")
    r, a = rnd(), 0
    pick = FREE_CASE_ITEMS[0]
    for it in FREE_CASE_ITEMS:
        a += it[4]
        if r < a:
            pick = it
            break
    val = pick[2]
    u["fc_ts"] = now
    u["coins"] += val
    u["st"]["open"] += 1
    u["st"]["won"] += val
    win_item = {"id": 0, "e": pick[0], "n": pick[1], "v": val, "r": pick[3], "num": SR.randint(100, 9999), "bd": ""}
    feed_add(u, win_item, "free_case")
    return {"item": win_item, "coins": val}


# ---------- адвент-календарь до Нового года (по московскому времени, призы считаются на сервере) ----------
ADV_PRIZES = [("c", 2, 30), ("c", 3, 25), ("c", 5, 20), ("c", 10, 12), ("c", 15, 7), ("c", 20, 4), ("rose", 50, 2)]
ROSE = ("Букет роз", "💐", 50)


def adv_today():
    return datetime.now(timezone(timedelta(hours=3))).date()


def a_advent(u, b, uid):
    today = adv_today()
    first = today.day if today.month == 12 else 1
    got = u.get("adv") or {}
    days = []
    for d in range(first, 32):
        p = got.get(f"{today.year}-{d}")
        st = "done" if p else ("open" if today.month == 12 and d == today.day else "locked")
        days.append({"d": d, "st": st, "prize": p})
    return {"days": days}


def a_advent_open(u, b, uid):
    today = adv_today(); d = num(b, "day", 1, 31); key = f"{today.year}-{d}"
    if today.month != 12 or d != today.day: raise Err("Этот день ещё не открыт")
    got = u.setdefault("adv", {})
    if key in got: raise Err("Уже открыто")
    r, a, pick = rnd(), 0, ADV_PRIZES[0]
    for p in ADV_PRIZES:
        a += p[2]
        if r < a:
            pick = p
            break
    if pick[0] == "c":
        u["coins"] += pick[1]; u["st"]["won"] += pick[1]
        prize = {"k": "c", "v": pick[1], "e": "⭐", "n": f"{pick[1]} звёзд"}
    else:
        it = item(u, ROSE); u["inv"].append(it); u["st"]["won"] += ROSE[2]; best(u, it)
        prize = {"k": "r", "v": ROSE[2], "e": ROSE[1], "n": ROSE[0]}
    got[key] = prize
    return {"prize": prize}


def _int_list(v, cap):
    if not isinstance(v, list): return []
    out = []
    for x in v:
        if isinstance(x, int) and not isinstance(x, bool) and x not in out: out.append(x)
    return out[:cap]


def a_sell(u, b, uid):
    ids = set(_int_list(b.get("ids"), 100000)); got = [i for i in u["inv"] if i["id"] in ids]
    if not got: raise Err("Предмет не найден")
    u["inv"] = [i for i in u["inv"] if i["id"] not in ids]; u["coins"] += sum(i["v"] for i in got)


def a_upgrade(u, b, uid):
    ids = _int_list(b.get("ids") or ([b["id"]] if "id" in b else []), 10)
    items = [i for i in u["inv"] if i["id"] in ids]; t = BYNAME.get(b.get("target"))
    try: add = int(b.get("add") or 0)
    except Exception: raise Err("Неверное значение")
    # апгрейд либо предметами, либо только звёздами (тогда ids пустой, add > 0)
    if (ids and len(items) != len(ids)) or (not ids and add <= 0) or not t: raise Err("Нельзя улучшить")
    tot = sum(i["v"] for i in items)
    if add < 0 or add > u["coins"]: raise Err("Не хватает ⭐")
    stake = tot + add
    if t[2] <= stake * 1.05: raise Err("Нельзя улучшить")
    ch = min(UP_MAX, UP_K * stake / t[2]); r = rnd(); win = r < ch
    u["coins"] -= add; u["st"]["spent"] += add
    u["inv"] = [i for i in u["inv"] if i["id"] not in ids]; u["st"]["up"] += 1; new = None
    if win:
        new = item(u, t); u["inv"].append(new); u["st"]["upw"] += 1; u["st"]["won"] += new["v"]; best(u, new); feed_add(u, new, "upgrade")
    return {"roll": r, "chance": ch, "win": win, "item": new, "total": tot}


def a_battle(u, b, uid):
    c = CASEBY.get(b.get("case"))
    if not c: raise Err("Кейс не найден")
    if u["coins"] < c["price"]: raise Err("Не хватает ⭐")
    u["coins"] -= c["price"]; u["st"]["spent"] += c["price"]; u["st"]["open"] += 1
    check_ref_reward(uid, u, c["price"])
    mine = item(u, BYNAME[roll_case(c)[1]]); bot_ = item(u, BYNAME[roll_case(c)[1]])
    win, draw = mine["v"] > bot_["v"], mine["v"] == bot_["v"]
    if win:
        u["inv"] += [mine, bot_]; u["st"]["won"] += mine["v"] + bot_["v"]; best(u, mine); best(u, bot_); feed_add(u, mine, "battle")
    elif draw:
        u["inv"].append(mine); u["st"]["won"] += mine["v"]; best(u, mine)
    return {"mine": mine, "bot": bot_, "win": win, "draw": draw}


def a_coin(u, b, uid):
    bet = num(b, "bet", 1, 10**9); side = num(b, "side", 0, 1)
    if bet > u["coins"]: raise Err("Не хватает ⭐")
    u["coins"] -= bet; u["st"]["g"] += 1; res = SR.getrandbits(1); win = res == side; pay = int(bet * 1.8) if win else 0
    if win: u["coins"] += pay; u["st"]["gw"] += 1; u["st"]["won"] += pay
    return {"win": win, "pay": pay, "side": res}


def a_dice(u, b, uid):
    bet = num(b, "bet", 1, 10**9); ch = num(b, "chance", 5, 80)
    if bet > u["coins"]: raise Err("Не хватает ⭐")
    u["coins"] -= bet; u["st"]["g"] += 1; r = rnd(); win = r < ch; pay = int(bet * 88 / ch) if win else 0
    if win: u["coins"] += pay; u["st"]["gw"] += 1; u["st"]["won"] += pay
    return {"win": win, "pay": pay, "roll": r}


SLOT_SYM = [("🍬", 0.40, 6), ("🎁", 0.25, 13), ("🔔", 0.15, 34), ("⭐", 0.10, 80), ("🎅", 0.07, 200), ("💎", 0.03, 1200)]   # символ, вероятность, множитель за три в ряд (RTP ≈ 88%)


def slot_pick():
    r, a = rnd(), 0
    for s, p, m in SLOT_SYM:
        a += p * 100
        if r < a: return s, m
    return SLOT_SYM[0][0], SLOT_SYM[0][2]


def a_slots(u, b, uid):
    bet = take_bet(u, b)
    picks = [slot_pick() for _ in range(3)]
    syms = [p[0] for p in picks]
    win = len(set(syms)) == 1
    mult = picks[0][1] if win else 0
    pay = int(bet * mult)
    payout(u, bet, pay)
    return {"reels": syms, "mult": mult, "pay": pay}


WHEEL = [(0, 41.8), (.5, 24), (1, 14), (2, 12), (3, 5), (5, 2.6), (10, .5), (50, .1)]
CRASH_K = 0.12


def crash_now(c): return math.exp(CRASH_K * (time.time() - c["t0"]))


def settle(u):
    c = u.get("crash")
    if c and crash_now(c) >= c["cp"]:
        u["crash_last"] = c["cp"]; u.pop("crash")


def take_bet(u, b):
    bet = num(b, "bet", 1, 10**9)
    if bet > u["coins"]: raise Err("Не хватает ⭐")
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
    t = num(b, "t", 2, 98); d = b.get("dir")
    if d not in ("hi", "lo"): raise Err("Неверный выбор")
    bet = take_bet(u, b)
    r = SR.randint(1, 100)
    win = r > t if d == "hi" else r < t
    p = (100 - t) / 100 if d == "hi" else (t - 1) / 100
    mult = round(0.88 / p, 2)
    pay = int(bet * mult) if win else 0
    payout(u, bet, pay)
    return {"r": r, "win": win, "mult": mult, "pay": pay}


def mines_mult(k, m):
    p = 1.0
    for j in range(k): p *= (25 - j) / (25 - m - j)
    return round(0.88 * p, 2)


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
    cp = max(1.0, math.floor(88 / (1 - SR.random())) / 100)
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


def a_create_promo(u, b, uid):
    if u.get("custom_promo"):
        raise Err(f"Промокод уже создан: {u['custom_promo']}")
    c = re.sub(r"[^A-Z0-9]", "", str(b.get("code", "")).strip().upper())
    if not 3 <= len(c) <= 16:
        raise Err("Код должен быть от 3 до 16 символов (A-Z, 0-9)")
    if c in PROMOS:
        raise Err("Этот код занят")
    try:
        DB.execute("insert into custom_promos(code, owner_id, uses) values(?, ?, 0)", (c, uid))
    except sqlite3.IntegrityError:
        raise Err("Этот промокод уже занят")
    u["custom_promo"] = c
    return {"code": c}


def a_promo(u, b, uid):
    c = re.sub(r"[^A-Z0-9]", "", str(b.get("code", "")).strip().upper())
    if not c:
        raise Err("Введите промокод")
    if u["cl"].get("p" + c):
        raise Err("Вы уже активировали этот промокод")
    row = DB.execute("select owner_id from custom_promos where code=?", (c,)).fetchone()
    if row:
        owner_id = int(row[0])
        if owner_id == uid:
            raise Err("Нельзя активировать свой промокод")
        u["cl"]["p" + c] = 1
        u["coins"] += CUSTOM_PROMO_USER_COINS
        DB.execute("update custom_promos set uses = uses + 1 where code=?", (c,))
        owner = load(owner_id)
        owner["coins"] += CUSTOM_PROMO_OWNER_COINS
        owner["st"]["promo_uses"] += 1
        owner["st"]["promo_coins"] += CUSTOM_PROMO_OWNER_COINS
        save(owner_id, owner)
        return {"reward": CUSTOM_PROMO_USER_COINS, "msg": f"Промокод активирован! Вам +{CUSTOM_PROMO_USER_COINS} ⭐, создателю +{CUSTOM_PROMO_OWNER_COINS} ⭐"}
    if c not in PROMOS:
        raise Err("Неверный или уже использованный код")
    v = min(PROMOS[c], 50)
    u["cl"]["p" + c] = 1; u["coins"] += v
    return {"reward": v, "msg": f"Промокод активирован! +{v} ⭐"}


# ---------- Скретч-карта: 3 клетки, выигрыш если все три одинаковые (RTP ≈ 88%) ----------
SCRATCH = [("🎄", 0.50, 4), ("🎁", 0.30, 10), ("⭐", 0.15, 30), ("👑", 0.05, 100)]

def scratch_pick():
    r, a = rnd(), 0
    for s, p, m in SCRATCH:
        a += p * 100
        if r < a: return s, m
    return SCRATCH[-1][0], SCRATCH[-1][2]

def a_scratch(u, b, uid):
    bet = take_bet(u, b)
    picks = [scratch_pick() for _ in range(3)]
    syms = [p[0] for p in picks]
    win = len(set(syms)) == 1
    mult = picks[0][1] if win else 0
    pay = int(bet * mult); payout(u, bet, pay)
    return {"cells": syms, "mult": mult, "pay": pay}

# ---------- Наперстки: 3 стакана, шанс 1/3, выплата x2.64 (RTP ≈ 88%) ----------
SHELL_MULT = 2.64

def a_shell(u, b, uid):
    i = num(b, "i", 0, 2)
    bet = take_bet(u, b)
    ball = SR.randrange(3)
    win = i == ball
    pay = int(bet * SHELL_MULT) if win else 0
    payout(u, bet, pay)
    return {"ball": ball, "win": win, "pay": pay}

# ---------- Башня: 6 уровней, на каждом 1 ловушка из 3 проходов (шанс 2/3, RTP ≈ 88%) ----------
TOWER_K = 6

def tower_mult(k):
    return round(0.88 * 1.5 ** k, 2)

def tower_cash(u):
    t = u.pop("tower"); pay = int(t["bet"] * tower_mult(t["k"])); payout(u, t["bet"], pay)
    return {"pay": pay}

def a_tower_start(u, b, uid):
    if u.get("tower"): raise Err("Игра уже идёт")
    bet = take_bet(u, b)
    u["tower"] = {"bet": bet, "k": 0, "traps": [SR.randrange(3) for _ in range(TOWER_K)], "picks": []}

def a_tower_pick(u, b, uid):
    t = u.get("tower")
    if not t: raise Err("Нет активной игры")
    i = num(b, "i", 0, 2)
    if i == t["traps"][t["k"]]:
        u.pop("tower")
        return {"boom": True, "traps": t["traps"]}
    t["picks"].append(i); t["k"] += 1
    if t["k"] == TOWER_K:
        return {"boom": False, "auto": True, **tower_cash(u)}
    return {"boom": False, "k": t["k"], "mult": tower_mult(t["k"])}

def a_tower_cash(u, b, uid):
    t = u.get("tower")
    if not t or t["k"] == 0: raise Err("Пройдите хотя бы один уровень")
    return tower_cash(u)


# ---------- Ледопад (plinko): 8 рядов колышков, лунка = число правых отскоков (RTP ≈ 88%) ----------
PLINKO = [6.6, 2.5, 1.2, 0.7, 0.4, 0.7, 1.2, 2.5, 6.6]

def a_plinko(u, b, uid):
    bet = take_bet(u, b)
    k = bin(SR.getrandbits(8)).count("1")              # биномиальное распределение 8 бросков
    mult = PLINKO[k]; pay = int(bet * mult); payout(u, bet, pay)
    return {"k": k, "mult": mult, "pay": pay}

# ---------- Дуэль кубиков: 2 кубика против 2 кубиков бота (выигрыш ≈ 44%, ничья ≈ 11%, RTP ≈ 88%) ----------
DUEL_MULT = 1.73

def a_duel(u, b, uid):
    bet = take_bet(u, b)
    me = [SR.randint(1, 6), SR.randint(1, 6)]
    bot_ = [SR.randint(1, 6), SR.randint(1, 6)]
    s1, s2 = sum(me), sum(bot_)
    win, draw = s1 > s2, s1 == s2
    pay = int(bet * DUEL_MULT) if win else (bet if draw else 0)
    payout(u, bet, pay)
    return {"me": me, "bot": bot_, "win": win, "draw": draw, "pay": pay}


BOT = None
async def notify(text):
    if BOT and ADMIN:
        try: await BOT.send_message(ADMIN, text)
        except Exception: pass


def a_ref_withdraw(u, b, uid):
    amt = num(b, "amount", REF_MIN_WD, 10**9); addr = str(b.get("address", "")).strip().lstrip("@")
    if amt > u.get("ref_stars", 0): raise Err("Не хватает реферальных звёзд")
    if not re.fullmatch(r"[A-Za-z0-9_]{4,32}", addr): raise Err("Укажите @username в Telegram")
    u["ref_stars"] -= amt
    asyncio.ensure_future(notify(f"⭐ Заявка на вывод реферальных звёзд\nИгрок: {uid} ({u['name']})\nСумма: {amt} ⭐ (реальные)\nПолучатель: @{addr}\nВыплатите вручную."))

def a_withdraw(u, b, uid):
    amt = num(b, "amount", MINWD, 10**9); addr = str(b.get("address", "")).strip().lstrip("@")
    if amt > u["coins"]: raise Err("Не хватает ⭐")
    if not re.fullmatch(r"[A-Za-z0-9_]{4,32}", addr): raise Err("Укажите @username в Telegram")
    u["coins"] -= amt
    asyncio.ensure_future(notify(f"🎁 Новая заявка на вывод\nИгрок: {uid} ({u['name']})\nСумма: {amt} ⭐\nПолучатель: @{addr}\nОбработайте вручную."))


def credit_stars(uid, stars, charge):
    try: DB.execute("insert into claims values(?)", ("tg" + charge,))
    except sqlite3.IntegrityError: return 0
    u = load(uid); coins = stars * CPS; u["coins"] += coins; u["dep"] += coins; check_ref_reward(uid, u); save(uid, u)
    return coins


async def stars_invoice(req):
    from aiogram.types import LabeledPrice
    tu = tg_user(req)
    if not tu: return web.json_response({"ok": False, "err": "Откройте игру через Telegram"}, status=401)
    try: n = int((await req.json()).get("stars"))
    except Exception: return web.json_response({"ok": False, "err": "Неверная сумма"})
    if not MIN_STARS <= n <= MAX_STARS: return web.json_response({"ok": False, "err": f"От {MIN_STARS} до {MAX_STARS} ⭐"})
    link = await BOT.create_invoice_link(title="Пополнение баланса", description=f"{n} ⭐ = {n * CPS} звёзд в Grinch Battles",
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
            u = load(tu["id"]); stars = int(int(m["value"]) / 1e9 * RATE); u["coins"] += stars; u["dep"] += stars; check_ref_reward(tu["id"], u); save(tu["id"], u)
            return web.json_response({"ok": True, "stars": stars, "user": pub(u)})
    return web.json_response({"ok": False})


async def _toncenter_txs(addr):
    async with ClientSession() as s:
        async with s.get("https://toncenter.com/api/v2/getTransactions", params={"address": addr, "limit": 100}) as r:
            return (await r.json()).get("result", [])


async def gram_check(req):
    """Пополнение GRAM: игрок переводит GRAM на GRAM_ADDR с комментарием GB:<id>. Зачисляем GRAM_RATE ⭐ за 1 GRAM."""
    tu = tg_user(req)
    if not tu: return web.json_response({"ok": False, "err": "Откройте игру через Telegram"}, status=401)
    uid = tu["id"]; memo = f"GB:{uid}"
    try:
        txs = await _toncenter_txs(GRAM_ADDR)
    except Exception:
        return web.json_response({"ok": False, "err": "Сеть не ответила, попробуйте через минуту"})
    total, credited, u = 0, 0, None
    for tx in txs:
        m = tx.get("in_msg") or {}
        if (m.get("message") or "").strip() != memo or not m.get("source"): continue
        try: nano = int(m["value"])
        except Exception: continue
        if nano < GRAM_MIN_NANO: continue
        h = "gram" + tx["transaction_id"]["hash"]
        if DB.execute("select 1 from claims where h=?", (h,)).fetchone(): continue
        DB.execute("insert into claims values(?)", (h,))
        stars = nano * GRAM_RATE // 10**9
        if u is None: u = load(uid)
        u["coins"] += stars; u["dep"] += stars; total += stars; credited += 1
    if not credited:
        return web.json_response({"ok": False, "err": "Перевод не найден. Проверьте комментарий и сумму от 0,60 GRAM, подождите 1–2 минуты"})
    check_ref_reward(uid, u); save(uid, u)
    return web.json_response({"ok": True, "stars": total, "user": pub(u)})


async def index(_): return web.Response(text=(BASE / "index.html").read_text(encoding="utf-8"), content_type="text/html")
async def manifest(_): return web.json_response({"url": URL, "name": "Grinch Battles", "iconUrl": URL + "/icon.png"})
async def icon(_): return web.FileResponse(BASE / "icon.png")


def make_app():
    app = web.Application()
    if (BASE / "assets_v2").is_dir():  # картинки подарков; если папки нет в деплое, бот всё равно запустится
        app.router.add_static("/assets_v2/", BASE / "assets_v2")
    app.add_routes([web.get("/", index), web.get("/tonconnect-manifest.json", manifest), web.get("/icon.png", icon),
                    web.get("/api/ton_check", ton_check), web.post("/api/gram_check", gram_check), web.get("/api/state", api(a_state)), web.get("/api/feed", api(a_feed)), web.get("/api/online", api(a_online)), web.get("/api/advent", api(a_advent)), web.post("/api/advent_open", api(a_advent_open)), web.post("/api/hide", api(a_hide)), web.post("/api/me", api(a_me)), web.post("/api/stars_invoice", stars_invoice)] +
                   [web.post(f"/api/{n}", api(f)) for n, f in [("open", a_open), ("free_case", a_free_case), ("sell", a_sell), ("upgrade", a_upgrade),
                    ("coin", a_coin), ("dice", a_dice), ("daily", a_daily), ("tier", a_tier), ("task", a_task),
                    ("promo", a_promo), ("create_promo", a_create_promo), ("withdraw", a_withdraw), ("ref_withdraw", a_ref_withdraw), ("battle", a_battle), ("wheel", a_wheel), ("hilo", a_hilo), ("slots", a_slots), ("mines_start", a_mines_start), ("mines_pick", a_mines_pick), ("mines_cash", a_mines_cash), ("crash_start", a_crash_start), ("crash_cash", a_crash_cash), ("crash_poll", a_crash_poll), ("scratch", a_scratch), ("shell", a_shell), ("tower_start", a_tower_start), ("tower_pick", a_tower_pick), ("tower_cash", a_tower_cash), ("plinko", a_plinko), ("duel", a_duel)]])
    return app


async def main():
    global BOT, BOT_USERNAME
    from aiogram import Bot, Dispatcher, F
    from aiogram.filters import CommandStart, Command
    from aiogram.types import (Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, MenuButtonWebApp,
                               PreCheckoutQuery, LabeledPrice)
    runner = web.AppRunner(make_app()); await runner.setup(); await web.TCPSite(runner, "0.0.0.0", PORT).start()
    BOT = Bot(TOKEN); dp = Dispatcher()
    if not BOT_USERNAME:
        try:
            me = await BOT.get_me()
            BOT_USERNAME = (me.username or "").strip()
        except Exception:
            pass

    @dp.message(CommandStart())
    async def start(m: Message):
        parts = (m.text or "").split(maxsplit=1)
        ref_param = parts[1].strip() if len(parts) > 1 else ""
        if ref_param.startswith("ref_"):
            u = load(m.from_user.id)
            u["name"] = m.from_user.first_name or ""
            apply_ref_start(m.from_user.id, u, ref_param)
            save(m.from_user.id, u)
        app_url = f"{URL}?startapp={ref_param}" if (URL and ref_param) else URL
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎁 Играть", web_app=WebAppInfo(url=app_url))]])
        await m.answer("❄️ Grinch Battles: кейсы с подарками, апгрейд, игры и бонусы. Только для 18+.", reply_markup=kb)

    @dp.message(Command("deposit"))
    async def deposit(m: Message):
        try: n = int(m.text.split()[1])
        except Exception: n = 0
        if not MIN_STARS <= n <= MAX_STARS:
            return await m.answer(f"Формат: /deposit 100. Минимум {MIN_STARS} ⭐, 1 ⭐ = {CPS} звёзды.")
        await m.answer_invoice(title="Пополнение баланса", description=f"{n} ⭐ = {n * CPS} звёзд в Grinch Battles",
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
            await m.answer(f"✅ Зачислено {coins} ⭐ (оплачено {p.total_amount} ⭐). Откройте игру кнопкой «Играть».")
            await notify(f"⭐ Пополнение: {m.from_user.id} ({m.from_user.first_name}) +{p.total_amount} ⭐ = {coins} звёзд")

    @dp.message(Command("give"))
    async def give(m: Message):
        if m.from_user.id != ADMIN: return
        try:
            _, uid, amt = m.text.split(); uid, amt = int(uid), int(amt)
            u = load(uid); u["coins"] += amt; save(uid, u); await m.answer(f"Готово: баланс {uid} = {u['coins']} ⭐")
        except Exception:
            await m.answer("Формат: /give 123456789 500")

    if URL: await BOT.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Играть", web_app=WebAppInfo(url=URL)))
    else: print("ВНИМАНИЕ: не найден публичный адрес. Задайте WEBAPP_URL.")
    await dp.start_polling(BOT)


if __name__ == "__main__":
    asyncio.run(main())
