const tg = Telegram.WebApp; tg.ready(); tg.expand();
let S = {}, cases = [], items = {}, tab = "low", sel = new Set(), busy = false;
const $ = s => document.querySelector(s);
const pic = i => i.img ? `<img src="${i.img}" loading="lazy">` : `<div class="coin">◉</div>`;
async function api(act, body = {}) {
  const r = await fetch("api/" + act, {method:"POST", headers:{"X-Init":tg.initData,"Content-Type":"application/json"}, body:JSON.stringify(body)});
  if (!r.ok) throw tg.showAlert("Открой игру через бота");
  const d = await r.json();
  if (d.error) throw tg.showAlert(d.error);
  S = {...S, ...d}; return d;
}
function render() {
  $("#bal").textContent = S.coins + " ◉ +";
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("on", b.dataset.t === tab));
  if (tab !== "inv") {
    $("#main").innerHTML = cases.filter(c => c.tier === tab).map(c =>
      `<div class="card" onclick="show('${c.id}')">${pic(items[c.cover])}<h4>${c.name}</h4><span class="price">${c.price} ◉</span></div>`).join("");
    return;
  }
  const total = S.inv.filter(x => sel.has(x.row)).reduce((a,x) => a + x.value, 0);
  $("#main").innerHTML = `<button class="wide main" onclick="withdraw()">Вывести выбранное: ${total} ◉ (от 200)</button>` + S.inv.map(x => {
    const i = items[x.item] || {name:x.item};
    return `<div class="card ${sel.has(x.row)?"sel":""}" onclick="pick(${x.row})">${pic(i)}<p>${i.name}</p>
    ${x.state === "wait" ? "<b>Ждёт отправки</b>" : `<button onclick="event.stopPropagation();sell(${x.row})">Продать ${x.value} ◉</button>`}</div>`;
  }).join("");
}
function open_(html) { $("#dlg").innerHTML = html + `<button onclick="if(!busy)dlg.close()">Закрыть</button>`; if (!$("#dlg").open) $("#dlg").showModal(); }
function show(id) {
  const c = cases.find(c => c.id === id);
  open_(`<h3>${c.name}</h3><div class="reel"><div class="strip">${c.drops.map(d => pic(items[d[0]])).join("")}</div></div>
  <button class="main" onclick="roll('${id}')">Открыть за ${c.price} ◉</button>
  <div class="odds">${c.drops.map(([k,p]) => `<div>${pic(items[k])}${items[k].value} ◉<br><b>${+(p*100).toPrecision(2)}%</b></div>`).join("")}</div>`);
}
async function roll(id) {
  if (busy) return; busy = true;
  const btn = $("#dlg .main"); btn.disabled = true;
  try {
    const {win} = await api("open", {id, ver:S.ver}), c = cases.find(c => c.id === id);
    // лента для красоты; результат уже решил сервер
    const line = Array.from({length:40}, (_,n) => n === 34 ? win : c.drops[Math.random()*c.drops.length|0][0]);
    const s = $(".strip"); s.innerHTML = line.map(k => pic(items[k])).join("");
    await s.animate([{transform:"translateX(0)"},{transform:`translateX(${$(".reel").clientWidth/2 - 34*90 - 45}px)`}],
      {duration:4500, easing:"cubic-bezier(.1,.7,.1,1)", fill:"forwards"}).finished;
    tg.HapticFeedback.notificationOccurred("success"); render();
    tg.showAlert("Выпало: " + items[win].name);
  } finally { busy = false; btn.disabled = false; }
}
function pay() {
  open_(`<h3>Пополнить</h3><p>1 ⭐ = 2 монеты. Минимум 40 ⭐.<br>Разово: от 100 ⭐ ракета, от 500 ⭐ алмаз.</p>
  <input id="st" type="number" min="40" value="100"><button class="main" onclick="invoice()">Оплатить звёздами</button>`);
}
async function invoice() {
  const {link} = await api("invoice", {stars:+$("#st").value});
  $("#dlg").close();
  tg.openInvoice(link, s => { if (s === "paid") [2,5,10].forEach(t => setTimeout(async () => { await api("init"); render(); }, t*1000)); });
}
const pick = r => { if (S.inv.find(x => x.row === r).state !== "own") return; sel.has(r) ? sel.delete(r) : sel.add(r); render(); };
async function sell(row) { if (!await new Promise(ok => tg.showConfirm("Продать предмет?", ok))) return; await api("sell", {row}); sel.delete(row); render(); }
async function withdraw() { if (busy) return; busy = true; try { await api("withdraw", {rows:[...sel]}); sel.clear(); render(); tg.showAlert("Заявка отправлена админу"); } finally { busy = false; } }
async function daily() { const d = await api("daily"); render(); tg.showAlert("+" + d.got + " монет"); }
$("#dlg").addEventListener("cancel", e => busy && e.preventDefault());
document.querySelectorAll("nav button").forEach(b => b.onclick = () => { tab = b.dataset.t; render(); });
api("init").then(d => { cases = d.cases; items = d.items; render();
  if (!localStorage.adult) tg.showConfirm("Тебе есть 18 лет?", ok => ok ? localStorage.adult = 1 : tg.close()); });
