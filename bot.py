#!/usr/bin/env python3
"""
Скрипт обновления серверной (bot.py) и клиентской (index.html) частей проекта giftcase
для поддержки пополнения баланса через Telegram Stars (XTR) и конвертации в монеты.
"""

import os
import re
import sys
import subprocess


def apply_patch():
    """Применяет патч к файлам bot.py и index.html."""
    target_dir = "/mnt/user-data/outputs/giftcase"
    if os.path.exists(target_dir):
        os.chdir(target_dir)

    # ================= SERVER (bot.py) =================
    with open("bot.py", encoding="utf-8") as f:
        s = f.read()

    # Убеждаемся, что в каталоге NFTS нет конфликтующего эмодзи монеты
    assert "🪙" not in s.split("NFTS")[1].split("CAT =")[0], "В каталоге NFTS обнаружен символ 🪙"

    # Заменяем старую валюту (звёзды) на монеты
    s = s.replace("⭐", "🪙")

    def rep(old, new):
        """Безопасная замена с проверкой на уникальность вхождения."""
        nonlocal s
        assert s.count(old) == 1, f"Ожидалось 1 вхождение, найдено {s.count(old)}: {old[:60]}"
        s = s.replace(old, new)

    # Обновляем константы курса и лимитов
    rep(
        'RATE = int(os.getenv("STARS_PER_TON", "100"))          # сколько 🪙 за 1 TON',
        'RATE = int(os.getenv("COINS_PER_TON") or os.getenv("STARS_PER_TON") or "200")   # сколько монет за 1 TON\n'
        'CPS = 2                                                # монет за 1 Telegram Star (1 ⭐ = 2 монеты)\n'
        'MIN_STARS, MAX_STARS = 20, 10000                       # минимум и максимум одного пополнения Stars',
    )

    rep(
        'MINWD = int(os.getenv("MIN_WITHDRAW", "500"))          # минимум для вывода, 🪙',
        'MINWD = int(os.getenv("MIN_WITHDRAW", "500"))          # минимум для вывода, монет',
    )

    # Пересчитываем пороги наград (tiers) в монеты
    rep(
        'TIERS = [(100, "Bear"), (300, "Cake"), (1000, "Trophy"), (3000, "Snow Mittens"), (10000, "Homemade Cake"), (30000, "Jack-in-the-Box")]',
        'TIERS = [(200, "Bear"), (600, "Cake"), (2000, "Trophy"), (6000, "Snow Mittens"), (20000, "Homemade Cake"), (60000, "Jack-in-the-Box")]   # в монетах = 100, 300, 1000... Stars',
    )

    # Передаём новые параметры конфигурации на фронтенд
    rep(
        '"cfg": {"rate": RATE,',
        '"cfg": {"cps": CPS, "minstars": MIN_STARS, "rate": RATE,',
    )

    # Добавляем пустой обработчик a_me для обновления состояния пользователя
    rep(
        "def a_state(u, b, uid):",
        "def a_me(u, b, uid):\n    return {}\n\n\ndef a_state(u, b, uid):",
    )

    # Добавляем логику зачисления Stars и генерации инвойс-ссылок
    rep(
        """async def ton_check(req):""",
        '''def credit_stars(uid, stars, charge):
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


async def ton_check(req):''',
    )

    # Регистрируем новые API-маршруты
    rep(
        'web.get("/api/state", api(a_state))]',
        'web.get("/api/state", api(a_state)), web.post("/api/me", api(a_me)), web.post("/api/stars_invoice", stars_invoice)]',
    )

    # Импортируем необходимые классы aiogram для работы с платежами XTR
    rep(
        """    from aiogram import Bot, Dispatcher
    from aiogram.filters import CommandStart, Command
    from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, MenuButtonWebApp""",
        """    from aiogram import Bot, Dispatcher, F
    from aiogram.filters import CommandStart, Command
    from aiogram.types import (Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, MenuButtonWebApp,
                               PreCheckoutQuery, LabeledPrice)""",
    )

    # Добавляем команду /deposit и обработчики pre_checkout_query и successful_payment
    rep(
        '''    @dp.message(Command("give"))''',
        '''    @dp.message(Command("deposit"))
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

    @dp.message(Command("give"))''',
    )

    with open("bot.py", "w", encoding="utf-8") as f:
        f.write(s)

    # ================= CLIENT (index.html) =================
    with open("index.html", encoding="utf-8") as f:
        c = f.read()

    c = c.replace("⭐", "🪙")

    def r2(old, new):
        """Безопасная замена в клиентском коде."""
        nonlocal c
        assert c.count(old) == 1, (old[:60], c.count(old))
        c = c.replace(old, new)

    r2('gsel="coin",', 'gsel="coin",starsAmt=100,')
    r2("Пополнение от ${fmt(t[0])} 🪙", "Пополнение от ${fmt(t[0]/CFG.cps)} ⭐ Stars")

    # Новый интерфейс окна пополнения баланса (Stars + TON) и логика tg.openInvoice
    MONEY = """function money(){
 const gain=Math.round(ton*CFG.rate),nb=CFG.tiers.filter(t=>U.dep<t[0]&&U.dep+gain>=t[0]).map(t=>t[2]+" "+t[1]);
 const sb=CFG.tiers.filter(t=>U.dep<t[0]&&U.dep+starsAmt*CFG.cps>=t[0]).map(t=>t[2]+" "+t[1]);
 show(`<h2>Пополнение</h2><div class="card res"><div class="big">🪙 ${fmt(U.coins)}</div></div>
 <div class="card"><h3>⭐ Telegram Stars</h3><p>1 ⭐ = ${CFG.cps} 🪙. Минимум ${CFG.minstars} ⭐. Оплата внутри Telegram.</p>
 <div class="chips" style="padding-top:0">${[20,50,100,250,500,1000].map(n=>`<button data-sx="${n}" class="${n===starsAmt?"on":""}">${n} ⭐</button>`).join("")}</div>
 <input type="number" id="sain" min="${CFG.minstars}" value="${starsAmt}">
 <p>Вы получите: <b id="sget">${fmt(starsAmt*CFG.cps)}</b> 🪙</p>${sb.length?`<p style="color:var(--grn)">Бонус: ${sb.join(", ")}</p>`:""}
 <div class="row"><button class="g" id="paystars">Оплатить звёздами</button></div></div>`+(CFG.ton?`<div class="card"><h3>💎 TON</h3><div id="tcbtn" style="display:flex;justify-content:center;margin-bottom:10px"></div>
 <div class="chips" style="padding-top:2px">${[.5,1,2,5,10,25].map(n=>`<button data-ton="${n}" class="${n===ton?"on":""}">${n} TON</button>`).join("")}</div>
 <p>Вы получите: <b>${fmt(gain)} 🪙</b> (1 TON = ${CFG.rate} 🪙)</p>${nb.length?`<p style="color:var(--grn)">Бонус: ${nb.join(", ")}</p>`:""}
 <div class="row"><button class="g" id="pay">Оплатить ${ton} TON</button></div></div>`:"")+`<div class="row"><button class="o" id="wd">Вывести</button><button class="o" id="no">Закрыть</button></div>`);
 $("no").onclick=close;$("wd").onclick=wd;$("paystars").onclick=payStars;
 $("sain").oninput=()=>{starsAmt=Math.floor(+$("sain").value)||0;$("sget").textContent=fmt(starsAmt*CFG.cps)};
 if(CFG.ton){$("pay").onclick=()=>payTon(ton);tcInit()}}
async function payStars(){
 const n=Math.floor(+$("sain").value);if(!(n>=CFG.minstars)){note("Минимум "+CFG.minstars+" ⭐");return}
 starsAmt=n;const j=await api("/api/stars_invoice",{stars:n});if(!j.link)return;const before=U.coins;
 if(!(tg&&tg.openInvoice)){window.open(j.link);return}
 tg.openInvoice(j.link,async st=>{
  if(st==="paid"){close();note("Оплата получена, зачисляем…");
   for(let i=0;i<20;i++){await sleep(1000);await api("/api/me",{});if(U.coins>before){note("Баланс пополнен: +"+fmt(U.coins-before)+" 🪙");render();return}}
   note("Платёж обработается в течение минуты")}
  else if(st==="cancelled")note("Платёж отменён");else if(st==="failed")note("Платёж не прошёл")})}
"""

    c, n = re.subn(r"function money\(\)\{[\s\S]*?(?=function wd\(\))", lambda m: MONEY, c)
    assert n == 1, "Не удалось заменить функцию money()"

    r2(
        'if(x=q("[data-ton]")){ton=+x.dataset.ton;return money()}',
        'if(x=q("[data-ton]")){ton=+x.dataset.ton;return money()}\n if(x=q("[data-sx]")){starsAmt=+x.dataset.sx;return money()}',
    )

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(c)

    print("patched")


def run_tests():
    """Выполняет компиляцию, проверку синтаксиса JS и модульные тесты."""
    import py_compile
    import types

    # 1. Проверка компиляции bot.py
    py_compile.compile("bot.py", doraise=True)
    print("bot.py compiles")

    # 2. Проверка синтаксиса клиентского JS через Node.js
    node_check = (
        "const s=require('fs').readFileSync('index.html','utf8');"
        "const m=s.match(/<script>([\\s\\S]*)<\\/script>/);"
        "try{new Function(m[1]);console.log('client syntax ok')}catch(e){console.log(e.message);process.exit(1)}"
    )
    subprocess.run(["node", "-e", node_check], check=True)

    # 3. Подсчёт вхождений ⭐
    for fname in ("index.html", "bot.py"):
        with open(fname, encoding="utf-8") as f:
            print(f"{fname}: {f.read().count('⭐')}")

    # 4. Модульный тест зачисления платежей
    os.environ["DB_PATH"] = "/tmp/t11.db"
    if os.path.exists("/tmp/t11.db"):
        os.remove("/tmp/t11.db")

    m = types.ModuleType("aiohttp")
    m.web = types.SimpleNamespace()
    m.ClientSession = None
    sys.modules["aiohttp"] = m
    sys.path.insert(0, ".")

    import bot

    print("credit 50 stars ->", bot.credit_stars(777, 50, "abc123"), "coins")
    print("same payment again ->", bot.credit_stars(777, 50, "abc123"), "(должно быть 0)")
    print("new payment 20 stars ->", bot.credit_stars(777, 20, "abc124"))

    u = bot.load(777)
    print("balance", u["coins"], "dep", u["dep"])
    bot.a_tier(u, {"k": 0}, 777) if u["dep"] >= 200 else print("tier not yet")
    print("tier gift after 70 stars (140 coins):", "locked" if u["dep"] < 200 else "open")
    print(
        bot.a_state(u, {}, 1)["cfg"]["cps"],
        bot.a_state(u, {}, 1)["cfg"]["minstars"],
        bot.a_state(u, {}, 1)["cfg"]["tiers"][0],
    )


if __name__ == "__main__":
    apply_patch()
    run_tests()