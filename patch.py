import re, sys
W = "/home/claude/work/"
src = open(W + "index.orig.html", encoding="utf-8").read()
L = src.split("\n")           # L[n-1] == строка n оригинала

def chk(n, start):
    assert L[n - 1].startswith(start), (n, L[n - 1][:60])

def cut(a, b, new=None):
    """заменить строки a..b (включительно) на new (список строк) или удалить"""
    global L
    L = L[:a - 1] + (new or []) + L[b:]

# --- снизу вверх, чтобы номера строк оригинала не плыли ---
chk(999, "/* Снег */"); chk(1003, "rs();addEventListener"); cut(999, 1003)
chk(909, ' if(e.target.id==="dr")'); L[908] = "});"
chk(878, ' if(x=q("[data-b]"))'); chk(890, ' if(q("[data-dice]"))'); cut(878, 890)
chk(827, ' if(q("[data-due]"))'); cut(827, 827)
assert L[825].rstrip().endswith('if(q("[data-pls]"))return doPlinko();'), L[825][-80:]
L[825] = L[825].replace('  if(q("[data-pls]"))return doPlinko();', '')
chk(813, ' if(q("[data-sc]"))'); chk(825, ' if(q("[data-twc]"))'); cut(813, 825)
chk(594, "/* ---------- Скретч-карта"); chk(705, ""); chk(706, "/* ---------- Бонусы"); cut(594, 705)
chk(524, "const GAMES=["); chk(566, " head();j.win?sfx.win()"); chk(567, "/* ---------- Апгрейд")
cut(524, 566, open(W + "new_games.js", encoding="utf-8").read().rstrip("\n").split("\n"))
chk(426, '<canvas id="snow">'); cut(426, 426)
chk(410, "</style></head><body>")
L[409] = open(W + "new_games.css", encoding="utf-8").read() + "\n</style></head><body>"

out = "\n".join(L)

def rep(old, new, count=1):
    global out
    assert out.count(old) == count, (old[:70], out.count(old))
    out = out.replace(old, new)

# обработчик игр первым + навигация
rep('if(q("button,[data-c],[data-u],[data-s]")){startAudio();sfx.click()}',
    'if(q("button,[data-c],[data-u],[data-s]")){startAudio();sfx.click()}\n if(gameClick(q))return;')
rep('if(x=q("[data-tab]")){tab=x.dataset.tab;cur=null;upmsg="";return render()}',
    'if(x=q("[data-tab]")){if(x.dataset.tab==="games"&&tab==="games"&&gview&&!cur){gview=false;crStop()}tab=x.dataset.tab;cur=null;upmsg="";return render()}')
# системная кнопка «назад» в Telegram работает и внутри игры
rep('try{cur?tg.BackButton.show():tg.BackButton.hide()}catch(e){}',
    'try{(cur||(tab==="games"&&gview))?tg.BackButton.show():tg.BackButton.hide()}catch(e){}')
rep('tg.BackButton.onClick(()=>{cur=null;render()})',
    'tg.BackButton.onClick(()=>{if(busy)return;if(cur)cur=null;else if(tab==="games"&&gview){gview=false;crStop()}render()})')
# XSS: имя игрока попадало в innerHTML (лента выигрышей видна всем)
rep('<b>${f.name||"Игрок"}</b>', '<b>${esc(f.name)||"Игрок"}</b>')
rep('${user.first_name||"Игрок"}', '${esc(user.first_name)||"Игрок"}', 2)
rep('(user.first_name||"G")[0].toUpperCase()', 'esc(Array.from(user.first_name||"G")[0].toUpperCase())')
rep('const sleep=ms=>new Promise(r=>setTimeout(r,ms));',
    'const sleep=ms=>new Promise(r=>setTimeout(r,ms));\nconst esc=s=>String(s==null?"":s).replace(/[&<>"\']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",\'"\':"&quot;","\'":"&#39;"}[c]));')
# минимум Stars = 30, а первая кнопка была 20
rep('[20,50,100,250,500,1000].map(n=>`<button data-sx', '[30,50,100,250,500,1000].map(n=>`<button data-sx')
open(W + "out_index.html", "w", encoding="utf-8").write(out)
print("index ok", len(out))

# ---------------- bot.py ----------------
b = open(W + "bot.orig.py", encoding="utf-8").read()
def brep(old, new):
    global b
    assert b.count(old) == 1, (old[:70], b.count(old))
    b = b.replace(old, new)

# кубик: при шансе 89–90% «выигрыш» платил меньше ставки (88/ch < 1)
brep('ch = num(b, "chance", 5, 90)', 'ch = num(b, "chance", 5, 80)')
# мины/башня: сервер сам отдаёт множители, чтобы клиент не считал по другой формуле
brep('''    if g: d["mg"] = {"bet": g["bet"], "m": g["m"], "open": g["open"]}''',
'''    if g:
        k = len(g["open"])
        d["mg"] = {"bet": g["bet"], "m": g["m"], "open": g["open"],
                   "mult": mines_mult(k, g["m"]) if k else 1.0,
                   "next": mines_mult(k + 1, g["m"]) if k + 1 <= 25 - g["m"] else None}''')
brep('''    if t: d["tw"] = {"bet": t["bet"], "k": t["k"], "picks": t.get("picks", [])}''',
'''    if t: d["tw"] = {"bet": t["bet"], "k": t["k"], "picks": t.get("picks", []), "mult": tower_mult(t["k"]) if t["k"] else 1.0}''')
brep('"freecase": FREE_CASE_ITEMS,', '"tw": [tower_mult(k) for k in range(1, TOWER_K + 1)], "plinko": PLINKO, "freecase": FREE_CASE_ITEMS,')
# обёртка api: мусор в теле запроса больше не даёт 500
brep('''        except Exception: body = {}
        uid = tu["id"]''', '''        except Exception: body = {}
        if not isinstance(body, dict): body = {}
        uid = tu["id"]''')
brep('''            return web.json_response({"ok": False, "err": str(e), "user": pub(u)})
        save(uid, u)''', '''            return web.json_response({"ok": False, "err": str(e), "user": pub(u)})
        except Exception:
            import traceback; traceback.print_exc()
            return web.json_response({"ok": False, "err": "Ошибка сервера, попробуйте ещё раз"})
        save(uid, u)''')
brep('''def a_sell(u, b, uid):
    ids = set(b.get("ids") or []); got''', '''def _int_list(v, cap):
    if not isinstance(v, list): return []
    out = []
    for x in v:
        if isinstance(x, int) and not isinstance(x, bool) and x not in out: out.append(x)
    return out[:cap]


def a_sell(u, b, uid):
    ids = set(_int_list(b.get("ids"), 100000)); got''')
brep('''    ids = list(dict.fromkeys(b.get("ids") or ([b["id"]] if "id" in b else [])))[:10]''',
     '''    ids = _int_list(b.get("ids") or ([b["id"]] if "id" in b else []), 10)''')
brep('''    add = int(b.get("add") or 0)
''', '''    try: add = int(b.get("add") or 0)
    except Exception: raise Err("Неверное значение")
''')
open(W + "out_bot.py", "w", encoding="utf-8").write(b)
print("bot ok")
