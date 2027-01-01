import os, json, time, hmac, hashlib, sqlite3, random, asyncio, secrets
from urllib.parse import parse_qsl
from aiohttp import web, ClientSession

TOKEN = os.environ["BOT_TOKEN"]
ADMIN = int(os.environ["ADMIN_ID"])          # твой Telegram ID
URL = os.environ["APP_URL"].rstrip("/")      # https-адрес этого сервера
API = f"https://api.telegram.org/bot{TOKEN}/"
IMG = "https://raw.githubusercontent.com/ssamy2/TG_Photos/main/webp/by_name/"
DATA = "https://raw.githubusercontent.com/Atlannn/telegram-gifts-floor-price/main/data/"
COIN_USD, RTP, MIN_DEP, MIN_OUT = 0.0075, 0.90, 40, 200   # 1⭐ = 2 монеты

os.chdir(os.path.dirname(os.path.abspath(__file__)))
VER = 0
db = sqlite3.connect("game.db", isolation_level=None)
db.executescript("""
create table if not exists users(id integer primary key,name text,coins int default 0,daily int default 0,bonus text default '');
create table if not exists inv(id integer primary key,uid int,item text,value int,state text default 'own',wid text);
create table if not exists pays(charge text primary key,uid int,stars int,ts int);
""")

# обычные подарки: (картинка, название, цена в звёздах)
REG = [("5170145012310081615","Сердце",15),("5170233102089322756","Мишка",15),
 ("5170250947678437525","Коробка",25),("5168103777563050263","Роза",25),
 ("5170144170496491616","Торт",50),("5170314324215857265","Букет",50),
 ("5170564780938756245","Ракета",50),("5170690322832818290","Кольцо",100),
 ("5168043875654172773","Кубок",100),("5170521118301225164","Алмаз",100)]
ITEMS, CASES = {}, []

def item(key, name, value, img):
    ITEMS[key] = dict(id=key, name=name, value=value, img=img)

for i, n, s in REG:
    item("g"+i, n, s*2, IMG+f"gift_{i}.webp")

NFT = """durovs_cap plush_pepe heart_locket precious_peach swiss_watch mighty_arm nail_bracelet astral_shard
ion_gem magic_potion mini_oscar genie_lamp khabibs_papakha scared_cat vintage_cigar signet_ring diamond_ring
bonded_ring toy_bear eternal_rose perfume_bottle neko_helmet loot_bag electric_skull kissed_frog sharp_tongue
voodoo_doll record_player love_potion top_hat crystal_ball jelly_bunny evil_eye lol_pop berry_box bday_candle
candy_cane desk_calendar homemade_cake cookie_heart spiced_wine lunar_snake swag_bag low_rider westside_sign""".split()

async def load_prices():
    async with ClientSession() as s:
        async with s.get(DATA+"latest.json") as r: floors = json.loads(await r.text())["floors"]
        async with s.get(DATA+"rates.csv") as r: usd = float((await r.text()).split()[-1].split(",")[1])
    for n in NFT:
        gram = floors.get(n.replace("_",""))
        if gram:
            item(n, n.replace("_"," ").title().replace("Durovs","Durov's"), round(gram*usd/COIN_USD), IMG+n+".webp")
    build_cases()

def odds(values, target):
    # чем дороже приз, тем реже; средний выигрыш = target
    lo, hi = -20.0, 20.0
    for _ in range(60):
        a = (lo+hi)/2
        w = [v**-a for v in values]
        ev = sum(v*x for v,x in zip(values,w))/sum(w)
        lo, hi = (a, hi) if ev > target else (lo, a)
    return [x/sum(w) for x in w]

def make_case(cid, name, tier, price, ids):
    ids = sorted(ids, key=lambda k: ITEMS[k]["value"])
    vals = [ITEMS[k]["value"] for k in ids]
    if not vals[0] < price*RTP < vals[-1]: return
    CASES.append(dict(id=cid, name=name, tier=tier, price=price, cover=ids[-1],
        drops=[[k,p] for k,p in zip(ids, odds(vals, price*RTP))]))

def build_cases():
    global VER
    VER = int(time.time())
    CASES.clear()
    for v in (2, 4): item(f"$c{v}", f"{v} монеты", v, "")
    make_case("up9","Подъём за 9","up",9,["$c2","g5170233102089322756"])
    make_case("up49","Подъём за 49","up",49,["$c4","g5170564780938756245","g5170521118301225164"])
    tiers = [("low","Двор Гараж Ларёк Пикник Ромашка Кисель Сквер Трамвай Чердак Пломбир Фантик Значок Кеды Маяк Дача Компот",20,150),
             ("mid","Неон Бархат Полночь Янтарь Комета Сафари Винил Джаз Мята Шторм Орбита Лагуна Кактус Вулкан Север Графит Ирис",200,1500),
             ("rich","Кепка_Дурова Сейф Пентхаус Яхта Корона Слиток Магнат Рубин Платина Олимп Карат Империя Феникс Легенда Абсолют",2000,20000)]
    for tier, names, a, b in tiers:
        names = names.split()
        for n, name in enumerate(names):
            price = int(round(a*(b/a)**(n/(len(names)-1))))
            rnd = random.Random(name)
            pool = [k for k,i in ITEMS.items() if price*0.1 <= i["value"] <= price*12 and k[0]!="$" or k=="durovs_cap" and name=="Кепка_Дурова"]
            low, high = f"$l{price}", [k for k,i in ITEMS.items() if i["value"] > price and k[0]!="$"]
            if not high: continue
            ITEMS[low] = dict(id=low, name=f"{max(1,price//4)} монет", value=max(1,price//4), img="")
            pick = set(rnd.sample(pool, min(7,len(pool)))) | {low, rnd.choice(sorted(high, key=lambda k: ITEMS[k]["value"])[:8])}
            if name=="Кепка_Дурова" and "durovs_cap" in ITEMS: pick.add("durovs_cap")
            make_case(f"{tier}{n}", name.replace("_"," "), tier, price, pick)

async def tg(method, **data):
    async with ClientSession() as s:
        async with s.post(API+method, json=data) as r: return await r.json()

def auth(req):
    d = dict(parse_qsl(req.headers.get("X-Init", "")))
    h = d.pop("hash", "")
    key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    check = "\n".join(f"{k}={d[k]}" for k in sorted(d))
    if not hmac.compare_digest(h, hmac.new(key, check.encode(), hashlib.sha256).hexdigest()) or time.time()-int(d.get("auth_date",0)) > 86400:
        raise web.HTTPUnauthorized()
    u = json.loads(d["user"])
    db.execute("insert or ignore into users(id,name) values(?,?)", (u["id"], u.get("username") or u.get("first_name","")))
    return u["id"]

def state(uid):
    c = db.execute("select coins from users where id=?", (uid,)).fetchone()[0]
    inv = [dict(row=r, item=i, value=v, state=s) for r,i,v,s in db.execute("select id,item,value,state from inv where uid=? and state in('own','wait') order by id desc",(uid,))]
    return dict(coins=c, inv=inv)

def give(uid, key):
    i = ITEMS[key]
    if key[0]=="$": db.execute("update users set coins=coins+? where id=?", (i["value"], uid))
    else: db.execute("insert into inv(uid,item,value) values(?,?,?)", (uid, key, i["value"]))

async def api(req):
    uid, act = auth(req), req.match_info["act"]
    body = await req.json() if req.can_read_body else {}
    extra = {}
    if act == "init": extra = dict(cases=CASES, items=ITEMS, ver=VER)
    elif act == "open":
        if body.get("ver") != VER: return web.json_response({"error":"Цены обновились, перезайди в игру"})
        c = next((c for c in CASES if c["id"] == body["id"]), None)
        if not c or not db.execute("update users set coins=coins-? where id=? and coins>=?", (c["price"],uid,c["price"])).rowcount:
            return web.json_response({"error":"Не хватает монет"})
        keys, w = zip(*c["drops"])
        win = secrets.SystemRandom().choices(keys, w)[0]
        give(uid, win); extra = dict(win=win)
    elif act == "invoice":
        stars = int(body["stars"])
        if not MIN_DEP <= stars <= 10000: return web.json_response({"error":f"От {MIN_DEP} до 10000 ⭐"})
        r = await tg("createInvoiceLink", title="Пополнение", description=f"{stars*2} монет", payload=str(uid),
                     currency="XTR", prices=[{"label":"Монеты","amount":stars}])
        if not r.get("ok"): return web.json_response({"error":"Telegram не создал счёт, попробуй позже"})
        extra = dict(link=r["result"])
    elif act == "sell":
        row = db.execute("select value from inv where id=? and uid=? and state='own'", (body["row"],uid)).fetchone()
        if row:
            db.execute("update inv set state='sold' where id=?", (body["row"],))
            db.execute("update users set coins=coins+? where id=?", (row[0],uid))
    elif act == "daily":
        n = random.randint(1,5)
        if db.execute("update users set coins=coins+?,daily=? where id=? and daily<?", (n,int(time.time()),uid,int(time.time())-86400)).rowcount: extra = dict(got=n)
        else: return web.json_response({"error":"Приходи завтра"})
    elif act == "withdraw":
        rows = [r for r in db.execute("select id,item,value from inv where uid=? and state='own'",(uid,)) if r[0] in body["rows"]]
        total = sum(r[2] for r in rows)
        if total < MIN_OUT: return web.json_response({"error":f"Вывод от {MIN_OUT} монет"})
        wid = secrets.token_hex(4)
        for r in rows: db.execute("update inv set state='wait',wid=? where id=?", (wid,r[0]))
        name = db.execute("select name from users where id=?", (uid,)).fetchone()[0]
        lst = "\n".join(f"• {ITEMS.get(r[1],{}).get('name',r[1])} — {r[2]}" for r in rows)
        sent = await tg("sendMessage", chat_id=ADMIN, text=f"Заявка на вывод {wid}\n@{name} (id {uid})\n{lst}\nИтого: {total} монет",
            reply_markup={"inline_keyboard":[[{"text":"✅ Отправил","callback_data":"ok:"+wid},{"text":"❌ Отклонить","callback_data":"no:"+wid}]]})
        if not sent.get("ok"):
            db.execute("update inv set state='own' where wid=?", (wid,))
            return web.json_response({"error":"Не удалось отправить заявку, попробуй позже"})
    return web.json_response({**state(uid), **extra})

async def handle(u):
    if q := u.get("pre_checkout_query"):
        await tg("answerPreCheckoutQuery", pre_checkout_query_id=q["id"], ok=q["currency"]=="XTR" and q["total_amount"]>=MIN_DEP, error_message="Неверная сумма")
    if cb := u.get("callback_query"):
        if cb["from"]["id"] == ADMIN:
            act, wid = cb["data"].split(":")
            row = db.execute("select uid from inv where wid=? and state='wait'", (wid,)).fetchone()
            if row:
                db.execute("update inv set state=? where wid=? and state='wait'", ("sent" if act=="ok" else "own", wid))
                await tg("sendMessage", chat_id=row[0], text="Подарок отправлен 🎁" if act=="ok" else "Вывод отклонён, предметы вернулись в инвентарь.")
        await tg("answerCallbackQuery", callback_query_id=cb["id"])
    m = u.get("message") or {}
    if p := m.get("successful_payment"):
        uid, stars = int(p["invoice_payload"]), p["total_amount"]
        db.execute("begin")   # платёж и начисление сохраняются только вместе
        try: db.execute("insert into pays values(?,?,?,?)", (p["telegram_payment_charge_id"],uid,stars,int(time.time())))
        except sqlite3.IntegrityError: return db.execute("rollback")
        db.execute("update users set coins=coins+? where id=?", (stars*2,uid))
        got = db.execute("select bonus from users where id=?", (uid,)).fetchone()[0].split()
        # бонусы выдаются один раз на игрока, чтобы не уйти в минус
        for need, key in ((100,"g5170564780938756245"), (500,"g5170521118301225164")):
            if stars >= need and str(need) not in got:
                give(uid,key); got.append(str(need))
        db.execute("update users set bonus=? where id=?", (" ".join(got),uid))
        db.execute("commit")
        await tg("sendMessage", chat_id=uid, text=f"Баланс пополнен на {stars*2} монет")
    elif (t := m.get("text","")).startswith("/start"):
        await tg("sendMessage", chat_id=m["chat"]["id"], text="КЕПКА DROP — кейсы с подарками. 18+",
                 reply_markup={"inline_keyboard":[[{"text":"Играть","web_app":{"url":URL}}]]})
    elif t.startswith(("/paysupport","/terms")):
        await tg("sendMessage", chat_id=m["chat"]["id"], text="18+. Призы случайны, шансы указаны в каждом кейсе. Вопросы по оплате пишите сюда, админ ответит.")
        await tg("sendMessage", chat_id=ADMIN, text=f"Поддержка от id {m['chat']['id']}: {t}")

async def poll():
    off = 0
    while True:
        try:
            r = await tg("getUpdates", offset=off, timeout=30)
            if not r.get("ok"): raise RuntimeError(r)
            for u in r["result"]:
                try: await handle(u)
                except Exception as e:
                    if db.in_transaction: db.execute("rollback")
                    if "successful_payment" in u.get("message", {}): raise   # повторим, деньги не теряем
                    print(e)
                off = u["update_id"]+1
        except Exception as e:
            print(e); await asyncio.sleep(3)

async def refresh():
    while True:
        await asyncio.sleep(21600)
        try: await load_prices()
        except Exception as e: print(e)

async def start(app):
    await load_prices()
    await tg("deleteWebhook")
    app["tasks"] = [asyncio.create_task(poll()), asyncio.create_task(refresh())]

app = web.Application()
app.router.add_post("/api/{act}", api)
for path, f in (("/","index.html"),("/style.css","style.css"),("/app.js","app.js")):
    app.router.add_get(path, lambda r, f=f: web.FileResponse(f))
app.on_startup.append(start)
web.run_app(app, port=int(os.environ.get("PORT", 8080)))
