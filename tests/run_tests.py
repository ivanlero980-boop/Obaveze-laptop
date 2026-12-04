#!/usr/bin/env python3
"""
Obaveze (laptop) — automatski testovi (end-to-end, u pravom pregledaču).

Svaki test otvara index.html u čistom pregledaču (prazan localStorage, ekran
1536×870 kao na Ivanovom laptopu sa uvećanjem 125%), pravi sintetičke podatke i
provjerava ponašanje aplikacije. Lični podaci se ne koriste.

Pokretanje:
    pip install playwright && python -m playwright install chromium
    python tests/run_tests.py             # svi testovi
    python tests/run_tests.py nedjelj     # samo testovi čije ime sadrži "nedjelj"

Opciono: CHROME_PATH=/putanja/do/chrome za sistemski Chrome umjesto Playwright Chromium-a.
"""
import asyncio, datetime, functools, http.server, json, os, pathlib, re, sys, tempfile, threading, traceback
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
KEY = "obaveze_laptop_v1"

PROXY = {"stale": False}
# An old service worker as a company proxy might keep it: network first, wipes every cache.
OLD_SW = """self.addEventListener('install',e=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.map(x=>caches.delete(x)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{if(e.request.mode==='navigate')e.respondWith(fetch(e.request))});"""

def serve_repo():
    """Serves the repository over http://127.0.0.1 (service worker, PDF canvas and offline mode need http)."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a, **k): pass
        def do_GET(self):
            # Simulated company proxy: keeps an old index.html and ignores no-cache headers; only an address it has not seen gets through.
            path, _, query = self.path.partition("?")
            if PROXY.get("stale_sw") and path.endswith("/sw.js"):
                body = OLD_SW.encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "text/javascript"); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body); return
            if (PROXY["stale"] and path.endswith(("/", "/index.html")) and ("_fresh=" not in query or PROXY.get("ignore_query"))) or (PROXY.get("newer") and path.endswith(("/", "/index.html"))):
                body = (ROOT / "index.html").read_text(encoding="utf-8")
                body = re.sub(r'const APP_VERSION="[^"]*"', 'const APP_VERSION="v999 · novo"' if PROXY.get("newer") else 'const APP_VERSION="v001 · staro"', body, count=1).encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body); return
            return super().do_GET()
    handler = functools.partial(Quiet, directory=str(ROOT))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/index.html"

# The app shows an install page in a normal browser tab; tests run it as the installed app.
STANDALONE = """(()=>{const mm=window.matchMedia.bind(window);
 window.matchMedia=q=>q.includes('standalone')?{matches:true,media:q,addListener(){},removeListener(){},addEventListener(){},removeEventListener(){}}:mm(q)})();"""

T = datetime.date.today()
def d(n): return (T + datetime.timedelta(days=n)).isoformat()
MON = T - datetime.timedelta(days=T.weekday())
def pw(n): return (MON - datetime.timedelta(days=7) + datetime.timedelta(days=n)).isoformat()   # previous week

def A(i, z, who, rok, **k):
    return {"ID": i, "Tip": "Akcija", "Zadatak": z, "Odgovoran": who, "Rok": rok, "Status": "Otvoreno",
            "Oblast": "Poslovno", "Znacaj": "Operativno", "Prioritet": "Normalan", **k}

def state(items=(), meetings=(), series=(), **extra):
    s = {"items": list(items), "people": [], "meetings": list(meetings), "meetingSeries": list(series),
         "lastId": 100, "lastMeetingId": 20, "lastSeriesId": 20, "lastZakljucakId": 50, "_lastBackup": T.isoformat()}
    s.update(extra); return s

TESTS = []
def test(fn):
    TESTS.append(fn); return fn

class Ctx:
    def __init__(self, page, errors, url): self.pg, self.errors, self.url = page, errors, url
    async def ev(self, js, arg=None):
        return await (self.pg.evaluate(js, arg) if arg is not None else self.pg.evaluate(js))
    async def wait(self, ms=150): await self.pg.wait_for_timeout(ms)
    async def load(self, s=None, key=KEY):
        """Seeds localStorage (or leaves it empty) and (re)starts the app."""
        await self.ev("([k,v])=>{localStorage.clear();if(v!==null)localStorage.setItem(k,v)}", [key, None if s is None else json.dumps(s)])
        await self.pg.reload(); await self.wait(400)
    async def nav(self, name): await self.pg.click(f'[data-nav="{name}"]'); await self.wait()
    async def pdf_bytes(self, click_selector):
        async with self.pg.expect_download() as dl: await self.pg.click(click_selector)
        path = await (await dl.value).path(); return pathlib.Path(path).read_bytes()

def check(cond, msg):
    if not cond: raise AssertionError(msg)

# ---------------------------------------------------------------- osnovno

@test
async def new_install_opens_my_week(t: Ctx):
    await t.load(None)
    check(await t.ev("route") == "nedjelja", "nova instalacija se ne otvara na Mojoj nedjelji")
    check(await t.pg.locator('[data-nav="pregled"]').count() == 0, "Pregled je i dalje u meniju")
    check(await t.ev("S.items.length") == 0, "nova instalacija nije prazna")
    check("Nema obaveza" in await t.pg.inner_text("#view"), "prazno stanje Moje nedjelje nije prikazano")

@test
async def all_screens_render(t: Ctx):
    m = {"ID": 1, "SerijaID": None, "Naslov": "Sastanak", "Datum": d(0), "Ucesnici": ["Ana"], "Status": "Aktivan"}
    await t.load(state([A(1, "Obaveza", "Ivan", d(1))], [m]))
    for n in ["nedjelja", "akcije", "projekti", "sastanci", "privatno", "beleske"]:
        await t.nav(n)
        check(len(await t.pg.inner_text("#view")) > 20, f"ekran {n} je prazan")
    await t.ev("meetingDialog(1)"); await t.wait()
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    await t.ev("closeDlg();startLive(1)"); await t.wait(300)
    check(await t.ev("route") == "uzivo", "vođenje uživo se ne otvara")

@test
async def old_data_without_new_fields_loads(t: Ctx):
    """Records written by earlier versions (single Zakljucak text, typed series, strategic flag, mobile key)."""
    old = state(
        [{"ID": 1, "Tip": "Akcija", "Zadatak": "Stara akcija", "Odgovoran": "Marko", "Rok": d(-3), "Status": "Otvoreno", "Oblast": "Poslovno", "Znacaj": "Strateško", "KolegijumID": 1},
         {"ID": 2, "Tip": "Beleška", "Zadatak": "Stara tema", "AgendaStavka": True, "KolegijumID": 1, "Status": "Aktivna", "Zakljucak": "Stari zaključak", "Oblast": "Poslovno"},
         {"ID": 3, "Tip": "Beleška", "Zadatak": "Stara beleška", "Status": "Aktivna"}],
        [{"ID": 1, "SerijaID": 1, "Datum": d(-7), "Ucesnici": ["Marko"], "Status": "Završen"}],
        [{"ID": 1, "Naziv": "Kolegijum", "Tip": "Redovna", "Status": "Aktivan", "Ucesnici": []}])
    await t.load(old, key="obaveze_app_v1")           # migration from the mobile key on first start
    check(await t.ev("S.items.length") == 3, "podaci iz starog ključa nisu preuzeti")
    check(await t.ev("(S.items.find(x=>x.ID===2).Zakljucci||[]).length") == 1, "stari tekst zaključka nije pretvoren u listu")
    for n in ["nedjelja", "akcije", "sastanci", "beleske"]:
        await t.nav(n)
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    check("Stari zaključak" in await t.pg.inner_text("#dlgBody"), "stari zaključak se ne vidi u zapisniku")

@test
async def backup_roundtrip(t: Ctx):
    s = state([A(1, "Za backup", "Ivan", d(2)), A(2, "Delegirano", "Ana", d(3), DelegNacin="Mail", DelegDatum=d(-1))])
    await t.load(s)
    before = await t.ev("JSON.stringify(S.items)")
    async with t.pg.expect_download() as dl: await t.ev("exportData()")
    path = await (await dl.value).path()
    await t.wait(500); await t.pg.click("#backupOk"); await t.wait()
    check(await t.ev("S._lastBackup") == T.isoformat(), "potvrda backupa nije upisana")
    await t.ev("S.items=[];save()")
    # the app's file input is not attached to the page; attach it so the test browser delivers the change event
    await t.ev("(()=>{const c=HTMLInputElement.prototype.click;HTMLInputElement.prototype.click=function(){if(!this.isConnected){this.hidden=true;document.body.appendChild(this)}return c.call(this)}})()")
    async with t.pg.expect_file_chooser() as fc: await t.ev("importData()")
    await (await fc.value).set_files(path); await t.wait(500)
    check(await t.pg.locator("#importYes").count() == 1, "dijalog za vraćanje backupa se nije otvorio: " + (await t.ev("document.getElementById('dlgBody')?.innerText||''"))[:120])
    await t.pg.click("#importYes"); await t.wait()
    check(await t.ev("JSON.stringify(S.items)") == before, "vraćeni backup se razlikuje od izvezenog")

@test
async def offline_start_and_use(t: Ctx):
    await t.load(state([A(1, "Offline obaveza", "Ivan", d(1))]))
    await t.ev("navigator.serviceWorker.ready.then(()=>true)"); await t.wait(800)
    await t.pg.reload(); await t.wait(500)                  # second load is controlled by the service worker
    await t.pg.context.set_offline(True)
    try:
        await t.pg.reload(); await t.wait(600)
        check("Offline obaveza" in await t.pg.inner_text("#view"), "aplikacija se ne pokreće bez interneta")
    finally:
        await t.pg.context.set_offline(False)

@test
async def company_proxy_does_not_serve_old_version(t: Ctx):
    """v139: a proxy on the company network that keeps an old index.html must not bring back an old version once the app is installed."""
    await t.load(state())
    await t.ev("navigator.serviceWorker.ready.then(()=>true)"); await t.wait(800)
    await t.pg.reload(); await t.wait(500)
    current = await t.ev("APP_VERSION")
    PROXY["stale"] = True
    try:
        for _ in range(2):
            await t.pg.reload(); await t.wait(500)
            check(await t.ev("APP_VERSION") == current, f"preko proksija se otvorila stara verzija: {await t.ev('APP_VERSION')}")
    finally:
        PROXY["stale"] = False
    # v151: a proxy that ignores the query string too — the app must not go back to an older version
    PROXY["stale"] = True; PROXY["ignore_query"] = True
    try:
        for _ in range(2):
            await t.pg.reload(); await t.wait(500)
            check(await t.ev("APP_VERSION") == current, f"proksi koji ignoriše upit vratio je staru verziju: {await t.ev('APP_VERSION')}")
    finally:
        PROXY["stale"] = False; PROXY["ignore_query"] = False
    # v152: the proxy also keeps an old sw.js (whatever the ?v=): the browser's update check must not bring it back
    PROXY["stale"] = True; PROXY["ignore_query"] = True; PROXY["stale_sw"] = True
    try:
        await t.ev("navigator.serviceWorker.getRegistration().then(r=>r&&r.update()).then(()=>true,()=>true)"); await t.wait(1200)
        for _ in range(2):
            await t.pg.reload(); await t.pg.wait_for_load_state("load"); await t.wait(800)
            ver = await t.pg.evaluate("typeof APP_VERSION==='string'?APP_VERSION:''")
            check(ver == current, f"stari service worker sa proksija vratio je staru verziju: {ver}")
    finally:
        PROXY["stale"] = False; PROXY["ignore_query"] = False; PROXY["stale_sw"] = False
    # v153: the update check shows what the network gives and what is kept
    d = await t.ev("swDiag()")
    check(d and d["network"].startswith("v") and d["kept"].startswith("v") and d["worker"].startswith("sw-v"), f"dijagnostika: {d}")
    # a genuinely newer version still replaces the kept one
    PROXY["newer"] = True
    try:
        await t.pg.reload(); await t.pg.wait_for_load_state("load"); await t.wait(1500)
        ver = await t.pg.evaluate("typeof APP_VERSION==='string'?APP_VERSION:''")
        check(ver.startswith("v999"), f"novija verzija sa mreže ne zamjenjuje sačuvanu: {ver}")
    finally:
        PROXY["newer"] = False

# ---------------------------------------------------------------- moja nedjelja

@test
async def quick_add_mine_and_complete(t: Ctx):
    await t.load(state())
    await t.pg.fill("#wkInput", "Napisati tekst plana"); await t.pg.press("#wkInput", "Enter"); await t.wait()
    x = await t.ev("S.items.find(x=>x.Zadatak==='Napisati tekst plana')")
    check(x and x["Odgovoran"] == "Ivan" and x["Rok"], "brzi unos ne pravi moju obavezu sa rokom")
    await t.pg.click(f'[data-wk-done="{x["ID"]}"]'); await t.wait()
    await t.pg.fill("#cadDate", d(0)); await t.pg.click("#cadSave"); await t.wait()
    y = await t.ev(f"S.items.find(x=>x.ID==={x['ID']})")
    check(y["Status"] == "Završeno" and y["ZavrsenDatum"] == d(0), "završavanje sa datumom ne radi")
    check("100%" in await t.pg.inner_text(".wkKpis"), "realizacija nedjelje se nije ažurirala")

@test
async def delegate_with_channel_and_follow_up(t: Ctx):
    await t.load(state())
    await t.pg.click('[data-wk-kind="deleg"]'); await t.wait()
    await t.pg.fill("#wkInput", "Ponuda za tender"); await t.pg.fill("#wkWho", "Marko")
    await t.pg.click('.wkQuick .delegSeg label:has-text("Telefon")'); await t.pg.press("#wkWho", "Enter"); await t.wait()
    x = await t.ev("S.items.find(x=>x.Zadatak==='Ponuda za tender')")
    check(x["DelegNacin"] == "Telefon" and x["DelegDatum"] == d(0), "način i datum delegiranja nisu sačuvani")
    check("telefonom" in await t.pg.inner_text("#view"), "u redu obaveze ne piše kako je delegirano")
    await t.pg.click(f'[data-wk-done="{x["ID"]}"]'); await t.wait(); await t.pg.click("#cadSave"); await t.wait()
    check("završeno" in (await t.pg.inner_text("#view")).lower(), "završena delegirana obaveza nije ostala vidljiva")

@test
async def ivan_variants_count_as_mine(t: Ctx):
    await t.load(state([A(1, "Moja sa prezimenom", "Ivan Lero", d(1)), A(2, "Tuđa", "Ana", d(1)), A(3, "Imenjak", "Ivan Marković", d(1)), A(4, "Samo ime", "  ivan ", d(2))]))
    mine = await t.ev("wkData(wkMonday(today())).mineOpen.map(x=>x.ID).sort()")
    check(mine == [1, 4], f"'Ivan Lero' i 'Ivan' su moji, 'Ivan Marković' nije: {mine}")
    check(3 in await t.ev("wkData(wkMonday(today())).deleg.map(x=>x.ID)"), "'Ivan Marković' nije u delegiranim")

@test
async def private_is_separate(t: Ctx):
    await t.load(state([A(1, "Poslovno", "Ivan", d(1)), A(2, "Servis auta", "Ivan", d(1), Oblast="Privatno")]))
    check("Servis auta" not in await t.pg.inner_text("#view"), "privatna obaveza se vidi u Mojoj nedjelji")
    await t.nav("privatno")
    check("Servis auta" in await t.pg.inner_text("#view"), "privatna obaveza nije u tabu Privatno")

@test
async def pinned_item_stays_visible_next_week(t: Ctx):
    await t.load(state([A(1, "Uzeta prošle nedjelje", "Ivan", d(40), UNedjelji=pw(0))]))
    check("ostalo iz nedjelje" in await t.pg.inner_text("#view"), "ručno uzeta nezavršena obaveza nestala je u novoj nedjelji")

@test
async def week_list_most_overdue_first(t: Ctx):
    """v156: within My week the most overdue comes first, then by deadline; entry order no longer decides."""
    await t.load(state([A(1, "Kasni dan", "Ivan", d(-1)), A(2, "Kasni dvanaest", "Ivan", d(-12)), A(3, "Danas", "Ivan", d(0)), A(4, "Kasni pet", "Ivan", d(-5))]))
    rows = await t.ev("[...document.querySelector('.wkPanel').querySelectorAll('.wkRow b')].map(b=>b.textContent)")
    check(rows[:4] == ["Kasni dvanaest", "Kasni pet", "Kasni dan", "Danas"], f"redoslijed nije po kašnjenju: {rows}")

@test
async def close_week_snapshot_and_report(t: Ctx):
    items = [A(1, "Završiti", "Ivan", pw(4)), A(2, "Sljedeća", "Ivan", pw(4)), A(3, "Novi rok", "Ivan", pw(4)),
             A(4, "Otkazati", "Ivan", pw(4)), A(5, "Bez odluke", "Ivan", pw(4)), A(6, "Kod Marka", "Marko", pw(3))]
    await t.load(state(items))
    await t.pg.click("#wkPrev"); await t.wait(); await t.pg.click("#wkClose"); await t.wait()
    for i, v in [(1, "done"), (2, "next"), (3, "rok"), (4, "cancel")]: await t.pg.click(f'[data-wc="{i}:{v}"]')
    await t.pg.fill('[data-wc-date="3"]', d(20)); await t.pg.dispatch_event('[data-wc-date="3"]', "change")
    await t.pg.click("#wcApply"); await t.wait(300)
    it = {x["ID"]: x for x in await t.ev("S.items")}
    check(it[1]["Status"] == "Završeno" and it[4].get("Otkazano"), "Završeno/Otkaži nisu primijenjeni")
    check(it[2]["Rok"] == pw(4) and it[2]["UNedjelji"] == MON.isoformat(), "'Sljedeća nedjelja' je promijenila rok")
    check(it[3]["Rok"] == d(20) and len(it[3]["RokIstorija"]) == 1, "'Novi rok' nije upisan u istoriju roka")
    snap = await t.pg.inner_text(".wkSnapStats")
    await t.ev("(()=>{const x=S.items.find(z=>z.ID===2);x.Status='Završeno';x.ZavrsenDatum=today();save();vNedjelja()})()")
    check(await t.pg.inner_text(".wkSnapStats") == snap, "zapis zatvorene nedjelje se mijenja posle kasnijih izmjena")
    # v154: on the laptop the PDF is downloaded even where the system share sheet exists
    await t.ev("navigator.share=async()=>{window.__shared=true};navigator.canShare=()=>true;true")
    pdf = await t.pdf_bytes("#wkRep")
    check(pdf[:5] == b"%PDF-" and len(pdf) > 20000, "izvještaj nedjelje nije ispravan PDF")
    check(not await t.ev("!!window.__shared"), "na laptopu se otvara dijeljenje umjesto preuzimanja PDF-a")
    # v154: carried items are marked in the week they moved to
    await t.ev("(()=>{const x=S.items.find(z=>z.ID===2);x.Status='Otvoreno';delete x.ZavrsenDatum;save();true})()")
    await t.pg.click("#wkNext"); await t.wait()
    v = await t.pg.inner_text("#view")
    check("Sljedeća" in v and "preneseno iz nedjelje" in v, "prenesena stavka nije označena u novoj nedjelji")
    # v155: carried items are on top of the panel under their own heading, even ahead of more overdue ones
    await t.ev("(()=>{S.items.push({ID:7,Tip:'Akcija',Zadatak:'Jako kasni',Odgovoran:'Ivan',Rok:today().slice(0,8)+'01',Status:'Otvoreno',Oblast:'Poslovno'});S.items.find(z=>z.ID===7).Rok=new Date(Date.now()-30*864e5).toISOString().slice(0,10);save();vNedjelja();return true})()")
    first = await t.ev("(()=>{const p=document.querySelector('.wkPanel');const r=p.querySelector('.wkRow');return [p.querySelector('.wkSubCarry')?.textContent||'',r?.textContent||'',r?.classList.contains('wkCarried')]})()")
    check(first[0].lower().startswith("preneseno") and "Sljedeća" in first[1] and first[2], f"prenesene stavke nijesu na vrhu panela: {first}")

@test
async def move_my_obligation_to_meeting(t: Ctx):
    """v119: my obligation put on a meeting leaves Moja nedjelja and lives on as a topic; a delegated one stays open as follow-up."""
    meet = dict(MEET, Datum=d(2), Status="Aktivan")
    await t.load(state([A(1, "Moja tema", "Ivan", d(1)), A(2, "Markova", "Marko", d(1))], [meet]))
    await t.pg.hover('[data-wk-item="1"]'); await t.pg.click('[data-wk-actmeet="1"]'); await t.wait()
    await t.pg.click('[data-at-meeting="1"]'); await t.wait(300)
    x = await t.ev("S.items.find(x=>x.ID===1)")
    topic = await t.ev("S.items.find(x=>x.AgendaStavka&&x.IzvornaAkcijaID===1)")
    check(topic and topic["KolegijumID"] == 1 and x["PrebacenoNaTemuID"] == topic["ID"], "obaveza nije premještena u temu")
    check(x["Status"] == "Završeno" and not x.get("Otkazano") and x.get("Ishod") == "Prebačeno u temu", f"ishod premještanja: {x}")
    view = await t.pg.inner_text("#view")
    check("prebačeno u temu" in view and "otkazano" not in view.lower(), "Moja nedjelja ne pokazuje ishod 'prebačeno u temu'")
    check(await t.ev("wkKpiData(wkMonday(today()),wkData(wkMonday(today()))).plan") == 0, "premještena obaveza ulazi u realizaciju")
    check(await t.pg.locator('[data-wk-done="1"]').count() == 0, "premještena obaveza se i dalje može čekirati")
    await t.ev(f"noteDialog({topic['ID']})"); await t.wait()
    if await t.pg.locator("#topicDelete").count(): await t.pg.click("#topicDelete")
    else: await t.pg.click("#noteDelete")
    await t.wait(300)
    check(await t.ev("S.items.find(x=>x.ID===1).Status") == "Otvoreno", "obaveza nije vraćena kad je tema obrisana")
    check(await t.ev("!S.items.find(x=>x.ID===1).PrebacenoNaTemuID"), "vraćena obaveza još nosi vezu ka obrisanoj temi")
    await t.pg.hover('[data-wk-item="2"]'); await t.pg.click('[data-wk-actmeet="2"]'); await t.wait()
    await t.pg.click("#atNew"); await t.wait()
    await t.pg.fill("#kmParticipants", "Marko"); await t.pg.click("#kmSave"); await t.wait(400)
    y = await t.ev("S.items.find(x=>x.ID===2)")
    check(y["Status"] == "Otvoreno" and await t.ev("S.items.some(x=>x.AgendaStavka&&x.PovezanaAkcijaID===2)"), "delegirana obaveza nije ostala otvorena kao follow-up")

@test
async def delete_meeting_or_series_with_moved_topic(t: Ctx):
    """v125: deleting a meeting (only unprocessed topics) or a series with queued topics offers to bring moved obligations back."""
    ser = [{"ID": 3, "Naziv": "Projekt X", "Status": "Aktivan", "Ucesnici": []}]
    meets = [dict(MEET, ID=1, Naslov="Otkazani ad hoc", Datum=d(2)), dict(MEET, ID=2, Naslov="Održan", Datum=d(-1))]
    items = [A(1, "Za ad hoc", "Ivan", d(1)), A(2, "Za seriju", "Ivan", d(4)), dict(TOPIC, ID=30, KolegijumID=2, Zakljucci=[{"ID": 1, "Tekst": "Odluka"}])]
    await t.load(state(items, meets, ser))
    await t.ev("actionToMeeting(1)"); await t.wait(); await t.pg.click('[data-at-meeting="1"]'); await t.wait()
    await t.ev("actionToMeeting(2)"); await t.wait(); await t.pg.click('[data-at-series="3"]'); await t.wait()
    check(await t.ev("S.items.filter(x=>x.PrebacenoNaTemuID).length") == 2, "obaveze nisu premještene")
    await t.ev("meetingDialog(1)"); await t.wait(); await t.pg.click("#kmDelete"); await t.wait()
    check(await t.pg.is_checked("#rtRestore"), "brisanje sastanka ne nudi vraćanje obaveze")
    await t.pg.click("#rtYes"); await t.wait(300)
    check(await t.ev("!meetingById(1)") and await t.ev("S.items.find(x=>x.ID===1).Status") == "Otvoreno", "sastanak nije obrisan ili obaveza nije vraćena")
    check(await t.ev("!S.items.some(x=>x.AgendaStavka&&x.KolegijumID===1)"), "teme obrisanog sastanka su ostale")
    await t.ev("closeDlg();seriesDialog(3)"); await t.wait(); await t.pg.click("#seriesDelete"); await t.wait()
    await t.pg.uncheck("#rtRestore"); await t.pg.click("#rtYes"); await t.wait(300)
    x2 = await t.ev("S.items.find(x=>x.ID===2)")
    check(await t.ev("!seriesById(3)") and x2["Status"] == "Završeno" and "tema obrisana" in x2["ZavrsniKomentar"], f"serija/obaveza posle brisanja: {x2}")
    check(await t.ev("!S.items.some(x=>x.SerijaID===3&&x.AgendaStavka)"), "teme obrisane serije su ostale")
    await t.ev("closeDlg();meetingDialog(2)"); await t.wait()
    if await t.pg.locator("#kmDelete").count(): await t.pg.click("#kmDelete"); await t.wait()
    check(await t.ev("!!meetingById(2)"), "sastanak sa zapisom je obrisan")

@test
async def kpi_and_detail_open(t: Ctx):
    await t.load(state([A(1, "Kasni", "Ivan", d(-2), PrenosBroj=2)]))
    strip = await t.pg.inner_text(".wkKpis")
    for lbl in ["Realizacija", "Kasni", "Zaglavljeno", "Delegirano do roka"]: check(lbl in strip, f"nema pokazatelja {lbl}")
    check("Zadaci sa sastanaka" not in strip, "ukinuti pokazatelj je i dalje prikazan")
    await t.pg.click('[data-kpi="stuck"]'); await t.wait()
    check("Kasni" in await t.pg.inner_text("#dlgBody"), "detalj pokazatelja ne prikazuje stavke")

@test
async def week_layout_calm(t: Ctx):
    """v112: owner and channel in the delegated row, closed-meetings count, quiet close button on weekdays."""
    meets = [{"ID": 1, "SerijaID": None, "Naslov": "Gotov", "Datum": T.isoformat(), "Ucesnici": [], "Status": "Završen"},
             {"ID": 2, "SerijaID": None, "Naslov": "Sljedeći", "Datum": d(1) if T.weekday() < 6 else T.isoformat(), "Ucesnici": [], "Status": "Aktivan"}]
    await t.load(state([A(1, "Analiza", "Marko Petrović", d(1), DelegNacin="Mail", DelegDatum=d(-1))], meets))
    row = await t.pg.inner_text('[data-wk-item="1"]')
    check("Marko Petrović" in row and "mailom" in row, f"red delegiranja ne pokazuje ko i kako: {row}")
    check("1 od 2 zatvoreno" in await t.pg.inner_text("#view"), "broj zatvorenih sastanaka nije prikazan")
    due = "due" in await t.ev("document.getElementById('wkClose').className")
    check(due == (T.weekday() >= 4), "'Zatvori nedjelju' nije istaknuto samo od petka")
    check(await t.pg.locator(".kpiTile, .actBar").count() == 0, "stari pokazatelji su i dalje na ekranu")

# ---------------------------------------------------------------- sastanci

MEET = {"ID": 1, "SerijaID": None, "Naslov": "Plan 2027", "Datum": d(0), "Ucesnici": ["Sanja Lončar", "Ivan Lero"], "Status": "Aktivan"}
TOPIC = {"ID": 10, "Tip": "Beleška", "Zadatak": "Plan poslovanja", "AgendaStavka": True, "KolegijumID": 1, "Status": "Aktivna", "Oblast": "Poslovno", "Zakljucci": []}

@test
async def live_meeting_flow(t: Ctx):
    await t.load(state([dict(TOPIC)], [dict(MEET)]))
    await t.ev("startLive(1)"); await t.wait(300); await t.ev("liveSelectTopic(10,true)"); await t.wait()
    check(await t.ev("document.activeElement.id") == "liveDisc", "pri otvaranju teme fokus nije na diskusiji")
    await t.pg.fill("#liveDisc", "Prva teza\nDruga teza"); await t.wait(700)
    await t.pg.fill("#liveNewConcl", "Plan se radi po novoj formi"); await t.pg.press("#liveNewConcl", "Enter"); await t.wait()
    await t.pg.fill("#liveNewConcl", "Dostaviti premiju po kanalu"); await t.pg.fill("#laWho", "Sanja Lončar")
    await t.pg.fill("#laDate", d(1)); await t.pg.press("#laWho", "Enter"); await t.wait()
    pts = await t.ev("topicPoints(S.items.find(x=>x.ID===10),1).map(p=>[p.no,p.owner])")
    check(pts == [["1.1", ""], ["1.2", "Sanja Lončar"]], f"zaključci/zadaci nisu jedna lista: {pts}")
    check(await t.ev("S.items.filter(x=>x.Tip==='Akcija'&&x.ZakljucakID).length") == 1, "zadatak nije vezan za zaključak")
    check(await t.ev("S.items.find(x=>x.ID===10).Zakljucci.map(c=>c.Vrsta)") == ["Odluka", "Zadatak"], "vrsta ishoda nije upisana")
    await t.pg.click('[data-lc-totask]'); await t.wait(); await t.pg.fill("#laaWho", "Sanja Lončar"); await t.pg.fill("#laaDue", d(3)); await t.pg.click("#laaSave"); await t.wait()
    check(await t.ev("S.items.filter(x=>x.Tip==='Akcija').length") == 2, "'→ Zadatak' na odluci ne pravi zadatak")
    check(await t.ev("S.items.find(x=>x.ID===10).Zakljucci[0].Vrsta") == "Zadatak", "odluka pretvorena u zadatak nema vrstu Zadatak")
    await t.pg.click('[data-lc-del]'); await t.wait()                     # confirm() is auto-accepted
    check(await t.ev("S.items.filter(x=>x.Tip==='Akcija').length") == 1, "uklanjanje zaključka nije obrisalo njegov zadatak")
    check(await t.ev("document.getElementById('liveMinutesPane')") is None, "desni sažetak se i dalje prikazuje")

@test
async def live_reorder_conclusions(t: Ctx):
    """v114/v141: outcomes can be reordered in live mode within their group (decisions, tasks); numbering, linked task and minutes follow."""
    topic = dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Prvi"}, {"ID": 2, "Tekst": "Drugi"}, {"ID": 3, "Tekst": "Treći"}, {"ID": 4, "Tekst": "Zadatak X"}])
    await t.load(state([topic, A(20, "Zadatak X", "Sanja Lončar", d(1), KolegijumID=1, AgendaIzvorID=10, ZakljucakID=4)], [dict(MEET)]))
    await t.ev("startLive(1)"); await t.wait(300); await t.ev("liveSelectTopic(10,true)"); await t.wait()
    await t.pg.hover('.lcRow:has([data-lc-text="3"]) .lcNoCell')
    await t.pg.click('[data-lc-move="3:-1"]'); await t.wait()
    order = await t.ev("S.items.find(x=>x.ID===10).Zakljucci.map(z=>z.Tekst)")
    check(order == ["Prvi", "Treći", "Drugi", "Zadatak X"], f"pomjeranje gore ne radi: {order}")
    await t.pg.focus('[data-lc-text="1"]'); await t.pg.keyboard.press("Alt+Shift+ArrowDown"); await t.wait()
    order = await t.ev("S.items.find(x=>x.ID===10).Zakljucci.map(z=>z.Tekst)")
    check(order == ["Treći", "Prvi", "Drugi", "Zadatak X"], f"Alt+Shift+↓ ne radi: {order}")
    check(await t.ev("document.querySelector('[data-lc-move=\"4:-1\"]')?.disabled") and await t.ev("document.querySelector('[data-lc-move=\"2:1\"]')?.disabled"), "pomjeranje preko granice odluke/zadaci nije onemogućeno")
    check(await t.ev("liveView.topicId") == 10, "prečica je promijenila temu umjesto zaključka")
    pts = await t.ev("topicPoints(S.items.find(x=>x.ID===10),1).map(p=>[p.no,p.text,p.owner])")
    check(pts[0] == ["1.1", "Treći", ""] and pts[3] == ["1.4", "Zadatak X", "Sanja Lončar"], f"redoslijed/zadatak: {pts}")
    check("1.1 Treći" in await t.ev("meetingConclusionsText(meetingById(1))"), "zapisnik ne prati novi redoslijed")

@test
async def live_followup_attendance_finish(t: Ctx):
    """v118: upcoming vs skipped topics, follow-up done from live, attendance into the minutes, minutes offered after finishing."""
    t2 = dict(TOPIC, ID=11, Zadatak="Follow-up tema", PovezanaAkcijaID=20)
    t3 = dict(TOPIC, ID=12, Zadatak="Kasnija tema")
    await t.load(state([dict(TOPIC), t2, t3, A(20, "Analiza", "Marko Petrović", d(-2), KolegijumID=99)], [dict(MEET, Ucesnici=["Sanja Lončar", "Marko Petrović"])]))
    await t.ev("startLive(1)"); await t.wait(300); await t.ev("liveSelectTopic(11,true)"); await t.wait()
    side = await t.pg.inner_text("#liveAgenda")
    check("Preskočeno" in side and "Na redu" in side and "Bez ishoda" not in side, f"statusi tema u toku sastanka: {side}")
    check("kasni 2 d" in await t.pg.inner_text(".lfu"), "follow-up ne pokazuje da obaveza kasni")
    await t.pg.click("[data-lfu-done]"); await t.wait(); await t.pg.click("#cadSave"); await t.wait(300)
    check(await t.ev("S.items.find(x=>x.ID===20).Status") == "Završeno", "obaveza nije završena iz vođenja uživo")
    check(await t.ev("route") == "uzivo" and "završeno" in await t.pg.inner_text(".lfu"), "posle završavanja nije ostalo u vođenju uživo")
    await t.pg.click('[data-live-absent="Sanja Lončar"]'); await t.wait()
    dr = await t.ev("meetingById(1).ZapisnikDraft")
    check(dr["absent"] == "Sanja Lončar" and "Sanja" not in dr["present"] and "Marko Petrović" in dr["present"], f"prisustvo nije upisano: {dr}")
    await t.pg.click("#liveFinish"); await t.wait(); await t.pg.click("#finishMeetingYes"); await t.wait(400)
    check(await t.pg.is_visible("#afSend") and await t.pg.is_visible("#afView"), "posle završavanja nije ponuđen zapisnik")

@test
async def live_draft_due_is_a_fixed_date(t: Ctx):
    """v124/v141: the deadline of a draft task is a date picked in the calendar; it is stored as is and does not move the next day."""
    await t.load(state([dict(TOPIC)], [dict(MEET)]))
    await t.ev("startLive(1)"); await t.wait(300); await t.ev("liveSelectTopic(10,true)"); await t.wait()
    await t.pg.fill("#liveNewConcl", "Nacrt zaključka"); await t.pg.fill("#laWho", "Sanja Lončar"); await t.wait()
    check(await t.pg.input_value("#laDate") == "" and await t.pg.locator("[data-live-due]").count() == 0, "rok ima ponuđene opcije ili unaprijed upisan datum")
    await t.pg.fill("#laDate", d(1)); await t.pg.dispatch_event("#laDate", "change"); await t.wait(700)
    check(await t.ev("liveDrafts()[10].dueDate") == d(1), "izabrani datum nije sačuvan")
    await t.ev(f"window.today=()=>'{d(3)}';renderLiveMain()"); await t.wait()
    check(await t.pg.input_value("#laDate") == d(1), "rok nacrta se pomjerio kad se promijenio dan")

@test
async def forward_conclusion_to_other_meeting(t: Ctx):
    """v129: a conclusion goes on as a topic of another meeting (existing or new ad hoc); the source minutes show where it went."""
    topic = dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Odluka"}, {"ID": 2, "Tekst": "Organizovati lokalni sastanak o reosiguranju"}])
    other = dict(MEET, ID=2, Naslov="Kolegijum prodaje", Datum=d(3))
    await t.load(state([topic], [dict(MEET, Naslov="Predsjednik odbora"), other]))
    await t.ev("startLive(1)"); await t.wait(300); await t.ev("liveSelectTopic(10,true)"); await t.wait()
    await t.pg.click('[data-lc-fwd="2"]'); await t.wait(); await t.pg.click('[data-at-meeting="2"]'); await t.wait(300)
    nt = await t.ev("S.items.find(x=>x.AgendaStavka&&x.KolegijumID===2)")
    check(nt and nt["Zadatak"] == "Organizovati lokalni sastanak o reosiguranju" and nt["IzvornaTemaID"] == 10 and nt["IzvorniZakljucakID"] == 2, f"nova tema: {nt}")
    check("Iz zaključka 1.2" in (nt.get("Napomena") or ""), f"tema ne kaže odakle je: {nt.get('Napomena')}")
    check(await t.ev("route") == "uzivo" and "na agendi:" in await t.pg.inner_text(".lmBody, #liveMain, main"), "vođenje uživo ne pokazuje gdje je zaključak proslijeđen")
    await t.ev("closeDlg();meetingById(1).Status='Završen';save();meetingDialog(1)"); await t.wait()
    await t.pg.hover('.mdPt:has([data-pt-fwd="10:1"])'); await t.pg.click('[data-pt-fwd="10:1"]'); await t.wait()
    await t.pg.click("#atNew"); await t.wait(); await t.pg.fill("#kmParticipants", "Marko"); await t.pg.click("#kmSave"); await t.wait(400)
    check(await t.ev("S.meetings.length") == 3 and await t.ev("S.items.some(x=>x.AgendaStavka&&x.IzvorniZakljucakID===1&&meetingById(x.KolegijumID)?.SerijaID===null)"), "zaključak zatvorenog sastanka nije otišao na novi ad hoc")
    txt = await t.ev("meetingConclusionsText(meetingById(1))")
    check(txt.count("Proslijeđeno na agendu") == 2, f"zapisnik ne pokazuje proslijeđene zaključke: {txt}")
    await t.ev("closeDlg()")
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    check("Proslijeđeno na agendu: Kolegijum prodaje" in await t.pg.inner_text("#dlgBody"), "pregled zapisnika nema oznaku proslijeđivanja")

@test
async def minutes_pdf_and_mail_text(t: Ctx):
    topic = dict(TOPIC, IzDiskusije="Teza A\nTeza B", Zakljucci=[{"ID": 1, "Tekst": "Odluka"}, {"ID": 2, "Tekst": "Zadatak X"}])
    act = A(20, "Zadatak X", "Sanja Lončar", d(1), KolegijumID=1, AgendaIzvorID=10, ZakljucakID=2)
    await t.load(state([topic, act], [dict(MEET, ZapisnikDraft={"present": "Ivan, Sanja Lončar, Ivan Lero"})]))
    txt = await t.ev("meetingConclusionsText(meetingById(1))")
    check("1.1 Odluka" in txt and "1.2 Zadatak X" in txt and txt.count("Zadatak X") == 1, f"tekst zapisnika nije po tačkama: {txt}")
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    check(await t.pg.input_value("#minPresent") == "Sanja Lončar, Ivan Lero", "dupli 'Ivan' u prisutnima")
    pdf = await t.pdf_bytes("#minPdf")
    check(pdf[:5] == b"%PDF-" and len(pdf) > 30000, "PDF zapisnika nije ispravan")

@test
async def minutes_compact_and_complete(t: Ctx):
    """v117: optional fields on demand and saved automatically, empty topic says so, next meeting, you are not a default recipient."""
    ser = [{"ID": 1, "Naziv": "Uži kolegijum", "Status": "Aktivan", "Ucesnici": []}]
    m1 = dict(MEET, SerijaID=1); m2 = dict(MEET, ID=2, SerijaID=1, Datum=d(7))
    empty = dict(TOPIC, ID=11, Zadatak="Preskočena tema")
    await t.load(state([dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Odluka"}]), empty], [m1, m2], ser))
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    check(not await t.pg.is_visible("#minIntro") and not await t.pg.is_visible("#minAbsent"), "prazna opciona polja su prikazana")
    await t.pg.click('[data-min-show="absent"]'); await t.pg.fill("#minAbsent", "Marko"); await t.wait(700)
    check(await t.ev("meetingById(1).ZapisnikDraft.absent") == "Marko", "ručno polje se nije samo sačuvalo")
    body = await t.pg.inner_text("#dlgBody")
    check("Nije razmatrano." in body, "prazna tema nema ishod")
    check("Sljedeći sastanak:" in body, "nema datuma sljedećeg sastanka")
    check(await t.pg.locator("#minSave, #minBack").count() == 0, "stara dugmad su i dalje tu")
    pdf = await t.pdf_bytes("#minPdf")
    check(pdf[:5] == b"%PDF-", "PDF nije ispravan")
    check(await t.ev("document.fonts.check('700 20px \"Source Sans 3\"')&&document.fonts.check('italic 400 20px \"Source Sans 3\"')"), "GRAWE font (Source Sans 3) nije učitan za PDF")
    await t.ev("closeDlg();sendMinutesDialog(1)"); await t.wait()
    names = await t.ev("[...document.querySelectorAll('[data-sm-on]')].map(c=>[c.closest('label').innerText.trim(),c.checked])")
    check(["Ivan Lero", False] in names and ["Sanja Lončar", True] in names, f"primaoci: {names}")

@test
async def minutes_open_obligations_from_earlier_terms(t: Ctx):
    """v128: minutes list obligations from earlier terms that were open on the meeting day — overdue and not yet due — with an on/off switch."""
    ser = [{"ID": 1, "Naziv": "JG Georg", "Status": "Aktivan", "Ucesnici": []}]
    meets = [{"ID": 5, "SerijaID": 1, "Datum": d(-20), "Ucesnici": [], "Status": "Završen"}, {"ID": 6, "SerijaID": 1, "Datum": d(-10), "Ucesnici": [], "Status": "Završen"},
             {"ID": 7, "SerijaID": 1, "Datum": d(-2), "Ucesnici": ["Georg"], "Status": "Aktivan"}]
    items = [A(1, "Dospjela stara", "Georg", d(-5), KolegijumID=5), A(2, "Nedospjela", "Marko", d(5), KolegijumID=6),
             A(3, "Završena prije", "Georg", d(-6), KolegijumID=6, Status="Završeno", ZavrsenDatum=d(-4)),
             A(4, "Završena poslije sastanka", "Georg", d(-6), KolegijumID=6, Status="Završeno", ZavrsenDatum=d(-1)),
             A(5, "Premještena", "Ivan", d(-6), KolegijumID=6, Status="Završeno", PrebacenoNaTemuID=99, ZavrsenDatum=d(-9)),
             A(6, "Sa ovog sastanka", "Georg", d(1), KolegijumID=7), dict(TOPIC, ID=10, KolegijumID=7, SerijaID=1, Zakljucci=[{"ID": 1, "Tekst": "Odluka"}])]
    await t.load(state(items, meets, ser))
    od = await t.ev("meetingMinutesData(meetingById(7)).openEarlier")
    check([r["title"] for r in od["overdue"]] == ["Završena poslije sastanka", "Dospjela stara"], f"dospjele: {od['overdue']}")
    check([r["title"] for r in od["upcoming"]] == ["Nedospjela"], f"nedospjele: {od['upcoming']}")
    check(od["overdue"][1]["late"] == "3 d", f"kašnjenje na dan sastanka: {od['overdue'][1]}")
    await t.ev("meetingMinutesDialog(7)"); await t.wait()
    body = await t.pg.inner_text("#dlgBody")
    check("Dospjelo, a nije izvršeno (2)" in body and "Otvoreno, nije dospjelo (1)" in body, "zapisnik nema pregled otvorenih obaveza")
    pdf_on = await t.pdf_bytes("#minPdf")
    await t.pg.uncheck("#minShowOpen"); await t.wait(300)
    check(await t.ev("meetingById(7).ZapisnikDraft.showOpen") is False, "isključivanje pregleda nije zapamćeno")
    pdf_off = await t.pdf_bytes("#minPdf")
    check(pdf_on[:5] == b"%PDF-" and pdf_off[:5] == b"%PDF-" and len(pdf_on) > len(pdf_off), "PDF ne prati uključivanje pregleda")

@test
async def send_minutes_prepares_mail(t: Ctx):
    await t.load(state([dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Odluka"}])], [dict(MEET)]))
    await t.ev("meetingDialog(1)"); await t.wait(); await t.pg.click("#sendMinutes"); await t.wait()
    await t.pg.fill('[data-sm-mail="0"]', "sanja@example.com")
    async with t.pg.expect_download(): await t.pg.click("#smGo")
    await t.wait(700)
    url = await t.ev("window.__lastMailto||''")
    check(url.startswith("mailto:sanja%40example.com") and "Zapisnik" in url, f"mail nije pripremljen: {url[:80]}")
    check(await t.ev("S.contacts['Sanja Lončar']") == "sanja@example.com", "e-mail adresa nije zapamćena")

@test
async def carried_topic_keeps_links(t: Ctx):
    m1 = dict(MEET, Status="Završen", Datum=d(-7))
    topic = dict(TOPIC, PovezanaAkcijaID=20, PrenesiDalje=True)
    await t.load(state([topic, A(20, "Veza", "Sanja Lončar", d(2))], [m1]))
    await t.ev("editMeeting(null,true,{carryFromMeetingId:1})"); await t.wait()
    await t.pg.fill("#kmTitle", "Nastavak"); await t.pg.fill("#kmParticipants", "Sanja Lončar"); await t.pg.click("#kmSave"); await t.wait(300)
    n = await t.ev("S.items.filter(x=>x.AgendaStavka&&x.ID!==10).map(x=>x.PovezanaAkcijaID)")
    check(n == [20], f"prenesena tema je izgubila vezu sa obavezom: {n}")

@test
async def preparation_shows_open_items_per_person(t: Ctx):
    items = [A(1, "Premija po kanalu", "Sanja Lončar", d(-2), KolegijumID=5), A(2, "Analiza AO", "Sanja Lončar", d(3), DelegNacin="Mail", DelegDatum=d(-4)),
             A(3, "Odgovoriti Sanji", "Ivan", d(1), Izvor="1-1", **{"Detalj izvora": "Sanja Lončar"})]
    meets = [{"ID": 5, "SerijaID": None, "Naslov": "Ranije", "Datum": d(-3), "Ucesnici": [], "Status": "Završen"}, dict(MEET, ID=7, Datum=d(2))]
    await t.load(state(items, meets))
    await t.ev("meetingDialog(7)"); await t.wait()
    body = await t.pg.inner_text("#dlgBody")
    for s in ["Za follow-up", "Premija po kanalu", "Analiza AO", "Odgovoriti Sanji"]: check(s in body, f"u pripremi nedostaje: {s}")
    await t.pg.click('[data-prep-agenda="2"]'); await t.wait()
    check(await t.ev("S.items.filter(x=>x.AgendaStavka&&x.KolegijumID===7&&x.PovezanaAkcijaID===2).length") == 1, "'→ na agendu' ne pravi povezanu temu")

@test
async def meeting_screen_by_phase(t: Ctx):
    """v115: one main action per phase, agenda first with inline add, previous-meeting actions shown once."""
    ser = [{"ID": 1, "Naziv": "Uži kolegijum", "Status": "Aktivan", "Ucesnici": ["Marko Petrović"]}]
    meets = [{"ID": 5, "SerijaID": 1, "Datum": d(-7), "Ucesnici": ["Marko Petrović"], "Status": "Završen"},
             {"ID": 6, "SerijaID": 1, "Datum": d(-1), "Ucesnici": ["Marko Petrović"], "Status": "Aktivan"},
             {"ID": 7, "SerijaID": 1, "Datum": d(3), "Ucesnici": ["Marko Petrović"], "Status": "Aktivan"}]
    await t.load(state([A(1, "Analiza racija", "Marko Petrović", d(-2), KolegijumID=5, SerijaID=1)], meets, ser))
    await t.ev("meetingDialog(7)"); await t.wait()
    body = await t.pg.inner_text("#dlgBody")
    check(await t.pg.locator("#meetingLive.pri").count() == 1 and "Pošalji agendu" in body, "priprema nema 'Vodi uživo' kao glavno dugme")
    check("Podijeli zaključke" not in body and "Akcije sa prethodnog sastanka" not in body, "stari elementi su i dalje na ekranu")
    check(body.count("Analiza racija") == 1 and "sa prošlog sastanka" in body, "akcija sa prošlog sastanka nije prikazana tačno jednom")
    await t.pg.fill("#mdNewTopic", "Budžet 2027"); await t.pg.press("#mdNewTopic", "Enter"); await t.wait()
    check(await t.ev("S.items.filter(x=>x.AgendaStavka&&x.KolegijumID===7).map(x=>x.Zadatak)") == ["Budžet 2027"], "nova tema nije dodata na agendu")
    await t.ev("closeDlg();meetingDialog(6)"); await t.wait()
    check(await t.pg.locator("#kmFinish.pri").count() == 1, "održan sastanak nema 'Završi sastanak' kao glavno dugme")
    await t.ev("closeDlg();meetingDialog(5)"); await t.wait()
    check(await t.pg.locator("#sendMinutes.pri").count() == 1, "zatvoren sastanak nema 'Pošalji zapisnik' kao glavno dugme")

@test
async def meetings_list_shows_state(t: Ctx):
    """v116: each meeting row says where it stands; in a series the date is the title."""
    ser = [{"ID": 1, "Naziv": "Uži kolegijum", "Status": "Aktivan", "Ucesnici": []}]
    meets = [{"ID": 6, "SerijaID": 1, "Datum": d(-1), "Ucesnici": [], "Status": "Aktivan"}, {"ID": 7, "SerijaID": 1, "Datum": d(3), "Ucesnici": [], "Status": "Aktivan"}]
    await t.load(state([dict(TOPIC, KolegijumID=7)], meets, ser))
    await t.ev("route='sastanci';meetingsView.series='1';render()"); await t.wait()
    up = await t.pg.inner_text('[data-meeting="7"]')
    check("1 tema na agendi" in up and "Uži kolegijum" not in up, f"red predstojećeg sastanka: {up}")
    check("čeka zatvaranje" in await t.pg.inner_text("#view"), "zaglavlje ne kaže da sastanak čeka zatvaranje")
    order = await t.ev("[...document.querySelectorAll('#navSubSastanci [data-mtg-series]')].map(b=>b.dataset.mtgSeries)")
    check(order[:2] == ["all", "adhoc"], f"Ad hoc nije odmah ispod 'Svi sastanci': {order}")

OUTLOOK_ICS = """BEGIN:VCALENDAR\r\nPRODID:-//Microsoft Corporation//Outlook 16.0 MIMEDIR//EN\r\nVERSION:2.0\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\nATTENDEE;CN="Sanja Lončar";RSVP=TRUE:mailto:sanja@example.com\r\nATTENDEE;CN=Marko Petrović;RSVP=TRUE:mailto:marko@example.com\r\nATTENDEE;CUTYPE=RESOURCE;CN="Sala 1":mailto:sala1@example.com\r\nORGANIZER;CN="Ivan Lero":mailto:ivan@example.com\r\nDTSTART;TZID="Central Europe Standard Time":{d}T100000\r\nDTEND;TZID="Central Europe Standard Time":{d}T113000\r\nLOCATION:Sala 1\r\nSUMMARY:Uži kolegijum\r\nUID:outlook-uid-1\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"""

@test
async def calendar_ics_import_export(t: Ctx):
    """v120: Outlook invitation (.ics) becomes a meeting of the right series; re-import updates it; meeting exports as .ics."""
    ser = [{"ID": 1, "Naziv": "Uži kolegijum", "Status": "Aktivan", "Ucesnici": []}]
    await t.load(state([], [], ser))
    f = pathlib.Path(tempfile.mkdtemp()) / "poziv.ics"; f.write_text(OUTLOOK_ICS.replace("{d}", d(7).replace("-", "")), encoding="utf-8")
    await t.ev("route='sastanci';render()"); await t.wait()
    for _ in range(2):
        async with t.pg.expect_file_chooser() as fc: await t.pg.click("#importIcsMain")
        await (await fc.value).set_files(str(f)); await t.wait(400); await t.ev("closeDlg()")
    ms = await t.ev("S.meetings")
    check(len(ms) == 1, f"ponovni uvoz je napravio duplikat: {len(ms)}")
    m = ms[0]
    check(m["SerijaID"] == 1 and m["Datum"] == d(7) and m["Vrijeme"] == "10:00" and m["Trajanje"] == 90, f"termin nije dobro uvezen: {m}")
    check("Sanja Lončar" in m["Ucesnici"] and not any("Sala" in p for p in m["Ucesnici"]), f"učesnici: {m['Ucesnici']}")
    check(await t.ev("S.contacts['Sanja Lončar']") == "sanja@example.com", "e-mail adresa učesnika nije zapamćena")
    await t.ev(f"meetingDialog({m['ID']})"); await t.wait()
    await t.ev("window.__clip='';Object.defineProperty(navigator,'clipboard',{value:{writeText:async v=>{window.__clip=v}},configurable:true});window.__opened=[];window.open=u=>{window.__opened.push(u);return null};true")
    await t.pg.click("#mdIcs"); await t.wait()
    async with t.pg.expect_download() as dl: await t.pg.click("#ivIcs")
    txt = pathlib.Path(await (await dl.value).path()).read_text(encoding="utf-8")
    check("BEGIN:VEVENT" in txt and "SUMMARY:Uži kolegijum" in txt and "DTSTART:" in txt and "sanja@example.com" in txt, "izvoz .ics nije ispravan")
    await t.wait(200)
    clip = await t.ev("window.__clip")
    check("sanja@example.com" in clip and "marko@example.com" in clip and "ivan@" not in clip, f"adrese nisu kopirane: {clip}")
    await t.pg.click("#ivWeb"); await t.wait(200)
    url = (await t.ev("window.__opened"))[0]
    check(url.startswith("https://outlook.office.com/calendar/deeplink/compose?") and "rru=addevent" in url and "startdt=" in url and "T09%3A00%3A00Z" in url, f"link za Outlook na webu: {url[:160]}")

FAKE_PICKER = """(()=>{window.__opened=[];window.open=u=>{window.__opened.push(u);return null};
 window.showOpenFilePicker=async()=>[{name:'Plan_2027.pdf',kind:'file',queryPermission:async()=>'granted',getFile:async()=>new File(['%PDF-1.4 test'],'Plan_2027.pdf',{type:'application/pdf'})},
  {name:'Premija.xlsx',kind:'file',queryPermission:async()=>'granted',getFile:async()=>new File(['x'],'Premija.xlsx',{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})}]})()"""

@test
async def meeting_materials_from_computer(t: Ctx):
    """v121: files from the computer attached to a topic and to the meeting; open from meeting and live; listed in the minutes."""
    await t.load(state([dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Odluka"}])], [dict(MEET)]))
    await t.ev(FAKE_PICKER)
    await t.ev("meetingDialog(1)"); await t.wait()
    await t.pg.click('[data-mat-add="t:10"]'); await t.wait(400)
    names = await t.ev("S.items.find(x=>x.ID===10).Materijali.map(x=>x.Naziv)")
    check(names == ["Plan_2027.pdf", "Premija.xlsx"], f"fajlovi nisu dodati temi: {names}")
    await t.pg.click('[data-mat-add="m:1"]'); await t.wait(400)
    check(len(await t.ev("meetingById(1).Materijali")) == 2, "fajlovi nisu dodati sastanku")
    await t.pg.click('.mdTopic [data-mat-open]'); await t.wait(300)
    check(len(await t.ev("window.__opened")) == 1, "PDF se nije otvorio")
    async with t.pg.expect_download() as dl: await t.pg.click('.mdTopic .matChip:nth-child(2) [data-mat-open]')
    check((await dl.value).suggested_filename == "Premija.xlsx", "Excel fajl se nije otvorio kao kopija")
    await t.ev("closeDlg();startLive(1)"); await t.wait(300); await t.ev("liveSelectTopic(10,false)"); await t.wait()
    check(await t.pg.locator(".lmTop [data-mat-open]").count() == 2, "materijali teme se ne vide u vođenju uživo")
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    body = await t.pg.inner_text("#dlgBody")
    check("lista materijala" in body.lower() and "nijesu uključeni" in body and "1. Plan_2027.pdf" in body, "zapisnik nema jasnu listu materijala")
    await t.ev("closeDlg();sendMinutesDialog(1)"); await t.wait()
    check("Materijali se ne šalju automatski" in await t.pg.inner_text("#dlgBody"), "slanje ne upozorava da fajlovi nijesu priloženi")
    await t.ev("closeDlg();backupDialog()"); await t.wait()
    check("ne i pristup fajlovima" in await t.pg.inner_text("#dlgBody"), "Backup ne kaže da veze ka fajlovima ne prelaze")
    await t.ev("closeDlg();S.items.find(x=>x.ID===10).Materijali.push({ID:'izgubljen',Naziv:'Stari.docx'});meetingDialog(1)"); await t.wait()
    await t.pg.click('[data-mat-open="izgubljen"]'); await t.wait(300)
    check(await t.pg.is_visible("#mrGo"), "nepovezan fajl ne nudi 'Ponovo poveži'")
    await t.pg.click("#mrGo"); await t.wait(400)
    rec = await t.ev("S.items.find(x=>x.ID===10).Materijali.find(x=>x.ID==='izgubljen')")
    check(rec and rec["Naziv"] == "Plan_2027.pdf" and rec.get("PrethodniNaziv") == "Stari.docx", f"ponovno povezivanje nije zadržalo zapis: {rec}")

VTZ_GMT = "BEGIN:VTIMEZONE\r\nTZID:GMT Standard Time\r\nBEGIN:STANDARD\r\nDTSTART:16010101T020000\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:+0000\r\nRRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10\r\nEND:STANDARD\r\nBEGIN:DAYLIGHT\r\nDTSTART:16010101T010000\r\nTZOFFSETFROM:+0000\r\nTZOFFSETTO:+0100\r\nRRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3\r\nEND:DAYLIGHT\r\nEND:VTIMEZONE\r\n"
VTZ_CE = "BEGIN:VTIMEZONE\r\nTZID:Central Europe Standard Time\r\nBEGIN:STANDARD\r\nDTSTART:16010101T030000\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\nRRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10\r\nEND:STANDARD\r\nBEGIN:DAYLIGHT\r\nDTSTART:16010101T020000\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:+0200\r\nRRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3\r\nEND:DAYLIGHT\r\nEND:VTIMEZONE\r\n"
def ics(*events, tz=""):
    return "BEGIN:VCALENDAR\r\nPRODID:-//Microsoft Corporation//Outlook 16.0 MIMEDIR//EN\r\nVERSION:2.0\r\n" + tz + "".join(
        "BEGIN:VEVENT\r\n" + "".join(l + "\r\n" for l in ev) + "END:VEVENT\r\n" for ev in events) + "END:VCALENDAR\r\n"

async def import_ics(t, text, name="poziv.ics"):
    f = pathlib.Path(tempfile.mkdtemp()) / name; f.write_text(text, encoding="utf-8")
    await t.ev("route='sastanci';render()"); await t.wait()
    async with t.pg.expect_file_chooser() as fc: await t.pg.click("#importIcsMain")
    await (await fc.value).set_files(str(f)); await t.wait(400)
    out = await t.pg.inner_text("#dlgBody"); await t.ev("closeDlg()"); return out

@test
async def calendar_ics_time_zones(t: Ctx):
    """v122: UTC, Outlook VTIMEZONE (winter and summer), IANA zone and an unknown zone are converted to local time correctly."""
    await t.load(state())
    await import_ics(t, ics(["UID:u1", "SUMMARY:UTC", "DTSTART:20270112T090000Z", "DTEND:20270112T100000Z"],
                            ["UID:u2", "SUMMARY:London zima", "DTSTART;TZID=GMT Standard Time:20270112T100000", "DTEND;TZID=GMT Standard Time:20270112T110000"],
                            ["UID:u3", "SUMMARY:London ljeto", "DTSTART;TZID=GMT Standard Time:20270713T100000", "DTEND;TZID=GMT Standard Time:20270713T103000"],
                            ["UID:u4", "SUMMARY:New York", "DTSTART;TZID=America/New_York:20270112T100000", "DTEND;TZID=America/New_York:20270112T110000"], tz=VTZ_GMT))
    got = {m["Naslov"]: (m["Datum"], m["Vrijeme"], m["Trajanje"]) for m in await t.ev("S.meetings")}
    check(got["UTC"] == ("2027-01-12", "10:00", 60), f"UTC: {got['UTC']}")
    check(got["London zima"] == ("2027-01-12", "11:00", 60), f"London zima: {got['London zima']}")
    check(got["London ljeto"] == ("2027-07-13", "11:00", 30), f"London ljeto: {got['London ljeto']}")
    check(got["New York"] == ("2027-01-12", "16:00", 60), f"New York: {got['New York']}")
    out = await import_ics(t, ics(["UID:u5", "SUMMARY:Nepoznata zona", "DTSTART;TZID=Mars Standard Time:20270112T100000", "DTEND;TZID=Mars Standard Time:20270112T110000"]))
    check("nije prepoznata" in out, "nepoznata vremenska zona nije prijavljena")

@test
async def calendar_ics_recurring_and_moved(t: Ctx):
    """v122: recurring series imports its next occurrence; a moved occurrence updates that meeting; a cancelled one is reported, not imported."""
    await t.load(state())
    nxt = T + datetime.timedelta(days=(1 - T.weekday()) % 7)          # next Tuesday (or today)
    moved_to = nxt + datetime.timedelta(days=1)
    ymd = lambda x: x.isoformat().replace("-", "")
    master = ["UID:serija-1", "SUMMARY:Kolegijum prodaje", "DTSTART;TZID=Central Europe Standard Time:20260106T100000",
              "DTEND;TZID=Central Europe Standard Time:20260106T110000", "RRULE:FREQ=WEEKLY;BYDAY=TU"]
    await import_ics(t, ics(master, tz=VTZ_CE))
    ms = await t.ev("S.meetings")
    check(len(ms) == 1 and ms[0]["Datum"] == nxt.isoformat() and ms[0]["Vrijeme"] == "10:00", f"sljedeći termin serije: {ms}")
    exc = ["UID:serija-1", "SUMMARY:Kolegijum prodaje", f"RECURRENCE-ID;TZID=Central Europe Standard Time:{ymd(nxt)}T100000",
           f"DTSTART;TZID=Central Europe Standard Time:{ymd(moved_to)}T120000", f"DTEND;TZID=Central Europe Standard Time:{ymd(moved_to)}T130000"]
    out = await import_ics(t, ics(exc, tz=VTZ_CE))
    ms = await t.ev("S.meetings")
    check(len(ms) == 1 and ms[0]["Datum"] == moved_to.isoformat() and ms[0]["Vrijeme"] == "12:00", f"pomjereni termin nije ažurirao sastanak: {ms}")
    check("pomjeren" in out, "uvoz ne kaže da je termin pomjeren")
    later = nxt + datetime.timedelta(days=7)
    out = await import_ics(t, ics(["UID:serija-1", "SUMMARY:Kolegijum prodaje", "STATUS:CANCELLED", f"RECURRENCE-ID;TZID=Central Europe Standard Time:{ymd(later)}T100000",
                                   f"DTSTART;TZID=Central Europe Standard Time:{ymd(later)}T100000", f"DTEND;TZID=Central Europe Standard Time:{ymd(later)}T110000"], tz=VTZ_CE))
    check(len(await t.ev("S.meetings")) == 1 and "otkazan" in out, "otkazani termin je uvezen ili nije prijavljen")
    out = await import_ics(t, ics(["UID:x", "SUMMARY:Mjesečni", "DTSTART:20260105T090000Z", "DTEND:20260105T100000Z", "RRULE:FREQ=MONTHLY;BYDAY=1MO"]))
    check(len(await t.ev("S.meetings")) == 1 and "nije podržano" in out, "nepodržano ponavljanje nije jasno prijavljeno")

@test
async def series_carries_topics_to_next_term(t: Ctx):
    """v127: topics marked 'prenosi se' reach the next term however it is created; an existing term can pull them; closing feeds an existing next term."""
    ser = [{"ID": 1, "Naziv": "JG Georg", "Status": "Aktivan", "Ucesnici": ["Georg"]}]
    meets = [{"ID": 5, "SerijaID": 1, "Datum": d(-14), "Ucesnici": ["Georg"], "Status": "Završen"},
             {"ID": 6, "SerijaID": 1, "Datum": d(-7), "Ucesnici": ["Georg"], "Status": "Završen"}]
    tp = lambda i, mid, name, **k: dict(TOPIC, ID=i, KolegijumID=mid, SerijaID=1, Zadatak=name, **k)
    items = [tp(10, 5, "Budžet IT", PrenesiDalje=True), tp(11, 5, "Riješeno", PrenesiDalje=False, Zakljucci=[{"ID": 1, "Tekst": "Ok"}]),
             tp(12, 6, "Reosiguranje 2027", PrenesiDalje=True), tp(13, 5, "Već preneseno", PrenesiDalje=True, PrenesenoNaSastanakID=6)]
    await t.load(state(items, meets, ser))
    # 1) new term through "+ Novi sastanak", series chosen in the form
    await t.ev("editMeeting(null,true)"); await t.wait()
    await t.pg.select_option("#kmSeries", "1"); await t.wait()
    box = await t.pg.inner_text("#kmCarryBox")
    check("Budžet IT" in box and "Reosiguranje 2027" in box and "Već preneseno" not in box and "Riješeno" not in box, f"forma ne prikazuje teme za prenos: {box}")
    await t.pg.fill("#kmParticipants", "Georg"); await t.pg.click("#kmSave"); await t.wait(400)
    new = await t.ev("Math.max(...S.meetings.map(m=>m.ID))")
    got = await t.ev(f"S.items.filter(x=>x.AgendaStavka&&x.KolegijumID==={new}).map(x=>x.Zadatak).sort()")
    check(got == ["Budžet IT", "Reosiguranje 2027"], f"novi termin nije dobio prenesene teme: {got}")
    check(await t.ev(f"S.items.find(x=>x.ID===10).PrenesenoNaSastanakID") == new, "izvorna tema nije označena kao prenesena")
    # 2) a term created earlier without them can pull them in one click
    await t.ev(f"closeDlg();S.items.push({{...S.items.find(x=>x.ID===12),ID:50,KolegijumID:6,Zadatak:'Kasni prenos',PrenesenoNaSastanakID:null}});S.meetings.push({{ID:30,SerijaID:1,Datum:'{d(14)}',Ucesnici:['Georg'],Status:'Aktivan'}});save();meetingDialog(30)"); await t.wait()
    check("Kasni prenos" in await t.pg.inner_text("#dlgBody"), "sastanak ne pokazuje teme koje čekaju prenos")
    await t.pg.click("#mdCarryNow"); await t.wait()
    check(await t.ev("S.items.some(x=>x.AgendaStavka&&x.KolegijumID===30&&x.Zadatak==='Kasni prenos')"), "'Prenesi na ovaj sastanak' ne radi")
    # 3) closing a term sends unfinished topics straight to the next existing term
    await t.ev(f"closeDlg();S.items.push({{...S.items.find(x=>x.ID===10),ID:60,KolegijumID:{new},Zadatak:'Nije stiglo',PrenesiDalje:false,PrenesenoNaSastanakID:null}});save()")
    await t.ev(f"finishMeetingDialog({new})"); await t.wait(); await t.pg.click("#finishMeetingYes"); await t.wait(300)
    check(await t.ev("S.items.some(x=>x.AgendaStavka&&x.KolegijumID===30&&x.Zadatak==='Nije stiglo')"), "zatvaranje nije prenijelo temu na sljedeći postojeći termin")

@test
async def conclusions_without_deadline_list(t: Ctx):
    """v130: 'Zaključci bez roka' lists conclusions that still hang; assigning, forwarding or marking 'odluka, ne prati se' removes them; marked ones can be restored."""
    topic = dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Visi bez roka"}, {"ID": 2, "Tekst": "Ima zadatak"}, {"ID": 3, "Tekst": "Proslijeđen"}, {"ID": 4, "Tekst": "Odluka bez praćenja", "NePrati": True}, {"ID": 5, "Tekst": "Druga odluka"}])
    items = [topic, A(20, "Ima zadatak", "Marko", d(3), KolegijumID=1, AgendaIzvorID=10, ZakljucakID=2),
             dict(TOPIC, ID=11, KolegijumID=2, Zadatak="Proslijeđen", IzvornaTemaID=10, IzvorniZakljucakID=3)]
    await t.load(state(items, [dict(MEET, Status="Završen", Datum=d(-3)), dict(MEET, ID=2, Naslov="Drugi", Datum=d(4))]))
    await t.ev("route='sastanci';meetingsView.tab='conclusions';render()"); await t.wait()
    view = await t.pg.inner_text("#meetingResults")
    check("Visi bez roka" in view and "Druga odluka" in view and "Ima zadatak" not in view and "Proslijeđen" not in view and "Odluka bez praćenja" not in view, f"lista: {view}")
    tabs = " ".join((await t.pg.inner_text("#meetingTabs")).split())
    check("bez roka 2" in tabs.lower(), f"broj u kartici nije tačan: {tabs}")
    await t.pg.click('[data-oc-assign="1:10:1"]'); await t.wait(); await t.pg.fill("#laaWho", "Sanja Lončar"); await t.pg.fill("#laaDue", d(5)); await t.pg.click("#laaSave"); await t.wait(300)
    check("Visi bez roka" not in await t.pg.inner_text("#meetingResults"), "zaključak sa odgovornim je ostao na listi")
    await t.pg.click('[data-oc-mark="10:5"]'); await t.wait()
    check("Nema zadataka bez odgovornog" in await t.pg.inner_text("#meetingResults"), "označena odluka je ostala na listi")
    check(await t.ev("S.items.find(x=>x.ID===10).Zakljucci.find(c=>c.ID===5).Vrsta") == "Odluka", "'To je odluka' nije upisalo vrstu")
    await t.pg.click("#ocToggle"); await t.wait(); await t.pg.click('[data-oc-unmark="10:4"]'); await t.wait()
    await t.pg.click("#ocToggle"); await t.wait()
    check("Odluka bez praćenja" in await t.pg.inner_text("#meetingResults"), "vraćena odluka nije na listi")
    check(await t.ev("S.items.find(x=>x.ID===10).Zakljucci.find(c=>c.ID===4).Vrsta") == "Zadatak", "'To je zadatak' nije upisalo vrstu")

@test
async def search_rule_and_held_by_month(t: Ctx):
    """v131: search ignores č/ć/š/ž/đ and word order; meetings are found by topics and conclusions; finished actions on request; held meetings by month."""
    old = (T.replace(day=1) - datetime.timedelta(days=75)).isoformat()
    meets = [dict(MEET, ID=1, Naslov="Odbor", Datum=d(-2), Status="Završen"), dict(MEET, ID=2, Naslov="Stari", Datum=old, Status="Završen")]
    items = [A(1, "Analiza provizija", "Sanja Lončar", d(3)), A(2, "Đurđevdanski izvještaj", "Ivan", d(-1), Status="Završeno", ZavrsenDatum=d(-1)),
             dict(TOPIC, KolegijumID=1, Zadatak="Strategija", Zakljucci=[{"ID": 1, "Tekst": "Reosiguranje ide na tender"}])]
    await t.load(state(items, meets))
    await t.nav("akcije"); await t.pg.click('[data-act-scope="followup"]'); await t.wait()
    await t.pg.fill("#actionSearch", "loncar ANALIZA"); await t.wait()
    check("Analiza provizija" in await t.pg.inner_text("#tasks"), "pretraga bez kvačica i obrnutim redom ne nalazi akciju")
    await t.pg.click('[data-act-scope="mine"]'); await t.wait()
    await t.pg.fill("#actionSearch", "djurdjevdanski"); await t.wait()
    check("Đurđevdanski" not in await t.pg.inner_text("#tasks"), "završena akcija se prikazuje bez 'i završene'")
    await t.pg.check("#actionWithDone"); await t.wait()
    check("Đurđevdanski izvještaj" in await t.pg.inner_text("#tasks"), "'i završene' ne nalazi završenu akciju (dj/đ)")
    await t.ev("route='sastanci';meetingsView.tab='held';meetingsView.search='';render()"); await t.wait()
    months = await t.ev("[...document.querySelectorAll('.mtgMonth')].map(x=>[x.querySelector('summary').innerText.split(' ')[0],x.open])")
    check(len(months) == 2 and months[0][1] is True and months[1][1] is False, f"održani po mjesecima: {months}")
    await t.pg.fill("#meetingSearchMain", "tender reosiguranje"); await t.wait(400)
    res = await t.pg.inner_text("#meetingResults")
    check("Odbor" in res and "Stari" not in res, f"sastanak nije nađen po zaključku: {res}")

@test
async def one_on_one_series(t: Ctx):
    """v145: a series can be 'jedan na jedan' with a person: it shows all their open obligations from anywhere, tasks from our talks without an owner, what I owe from those talks, and the chronology of our talks."""
    ser = [{"ID": 3, "Naziv": "Sanja", "Grupa": "1:1", "JedanNaJedan": True, "Osoba": "Sanja Lončar", "Status": "Aktivan", "Ucesnici": ["Sanja Lončar"]}]
    meets = [dict(MEET, ID=1, SerijaID=3, Naslov="", Datum=d(-14), Status="Završen"), dict(MEET, ID=2, SerijaID=3, Naslov="", Datum=d(-7), Status="Završen"),
             dict(MEET, ID=9, Naslov="Odbor", Datum=d(-3), Status="Završen")]
    items = [dict(TOPIC, ID=30, KolegijumID=1, Zadatak="Razvoj karijere", IzDiskusije="Želi više odgovornosti", MojeBiljeske="ponuditi kurs"),
             dict(TOPIC, ID=31, KolegijumID=2, Zadatak="Kanal moto", IzDiskusije="Prodaja pala", Zakljucci=[{"ID": 1, "Tekst": "Analiza pada prodaje", "Vrsta": "Zadatak"}]),
             A(40, "Izvještaj za Odbor", "Sanja Lončar", d(-1), KolegijumID=9), A(41, "Delegirana ponuda", "Sanja Lončar", d(4), DelegNacin="Mail"),
             A(42, "Odobriti budžet obuke", "Ivan", d(2), KolegijumID=2), A(43, "Markov posao", "Marko", d(2))]
    await t.load(state(items, meets, ser))
    await t.ev("route='sastanci';meetingsView.series=3;meetingsView.tab='upcoming';render()"); await t.wait()
    v = await t.pg.inner_text("#view")
    for txt in ["Otvoreno sa Sanja Lončar", "Izvještaj za Odbor", "Delegirana ponuda", "1 kasni", "Analiza pada prodaje", "Odobriti budžet obuke", "Hronologija razgovora · 2", "Prodaja pala"]:
        check(txt.lower() in v.lower(), f"1:1 prikaz nema: {txt}")
    check("Markov posao" not in v, "1:1 prikazuje tuđe obaveze")
    check(v.index("Prodaja pala") < v.index(await t.ev(f"fmtDate('{d(-14)}')")), "hronologija nije od najnovijeg")
    check(await t.pg.is_visible("text=Prodaja pala") and not await t.pg.is_visible("text=Želi više odgovornosti"), "stariji razgovori nisu sklopljeni (v147)")
    check("Tvoje obaveze iz ovih razgovora".lower() in v.lower(), "naslov za moje obaveze nije preciziran")
    await t.ev("editSeries(null)"); await t.wait()
    await t.pg.check("#series11"); await t.pg.fill("#series11Person", "sanja  lončar"); await t.wait()
    await t.pg.click("#seriesSave"); await t.wait()
    check(await t.ev("S.meetingSeries.filter(x=>x.Osoba==='Sanja Lončar').length") == 2, "ime iz liste nije ujednačeno (v147)")
    await t.ev("editSeries(null)"); await t.wait()
    await t.pg.check("#series11"); await t.pg.fill("#series11Person", "Marko Popović"); await t.wait()
    check(await t.pg.input_value("#seriesName") == "Marko Popović", "naziv serije se ne popuni imenom")
    await t.pg.click("#seriesSave"); await t.wait()
    sr = await t.ev("S.meetingSeries.find(x=>x.Osoba==='Marko Popović')")
    check(sr and sr["JedanNaJedan"] and sr["Grupa"] == "1:1" and "Marko Popović" in sr["Ucesnici"], f"nova 1:1 serija: {sr}")
    check(not t.errors, f"JS greške: {t.errors}")

@test
async def reminders_leave_no_trace(t: Ctx):
    """v144: a reminder ('pozovi Aleksandru') is mine with a day; when done it is deleted (with a short undo), it never counts as an obligation; it can be turned into an obligation."""
    await t.load(state())
    await t.pg.click('[data-wk-kind="remind"]'); await t.wait()
    check(await t.pg.input_value("#wkDue") == d(0), "podsjetnik nema današnji dan unaprijed")
    await t.pg.fill("#wkInput", "Pozovi Aleksandru"); await t.pg.press("#wkInput", "Enter"); await t.wait()
    r = await t.ev("S.items.filter(x=>x.Tip==='Podsjetnik').map(x=>[x.Zadatak,x.Rok])")
    check(r == [["Pozovi Aleksandru", d(0)]], f"podsjetnik: {r}")
    check("Pozovi Aleksandru" in await t.pg.inner_text(".wkRemind"), "nema bloka Podsjetnici na Mojoj nedjelji")
    check(await t.ev("activeActions().length") == 0 and "Pozovi" not in await t.pg.inner_text(".wkGrid"), "podsjetnik se računa kao obaveza")
    await t.ev(f"S.items.push({{ID:900,Tip:'Podsjetnik',Zadatak:'Čestitka Marku',Rok:'{d(3)}',Status:'Otvoreno'}});save();render();true"); await t.wait()
    check("Kasnije · 1" in await t.pg.inner_text(".wkRemind"), "kasniji podsjetnik nije sklopljen")
    await t.pg.click(".wkRemind [data-rem-done]"); await t.wait()
    check(await t.ev("S.items.filter(x=>x.Tip==='Podsjetnik').length") == 1, "odrađen podsjetnik nije obrisan")
    await t.pg.click("#undoBtn"); await t.wait()
    check(await t.ev("S.items.filter(x=>x.Tip==='Podsjetnik').length") == 2, "Poništi ne vraća podsjetnik")
    await t.pg.click(".wkRemind [data-rem-done]"); await t.wait()
    check(await t.ev("JSON.stringify(S).includes('Aleksandru')") is False, "o odrađenom podsjetniku je ostao trag")
    await t.nav("akcije")
    check("Čestitka Marku" in await t.pg.inner_text("#tasks"), "Obaveze > Moje ne prikazuje podsjetnike")
    await t.pg.click('[data-rem-act="900"]'); await t.wait()
    x = await t.ev("S.items.find(x=>x.ID===900)")
    check(x["Tip"] == "Akcija" and x["Odgovoran"] == "Ivan" and x["Rok"] == d(3), f"pretvaranje u obavezu: {x}")
    # v146: converting from the reminder window keeps what was just typed
    await t.ev(f"closeDlg();S.items.push({{ID:901,Tip:'Podsjetnik',Zadatak:'Staro',Rok:'{d(1)}',Status:'Otvoreno'}});save();reminderDialog(901);true"); await t.wait()
    await t.pg.fill("#remText", "Novi tekst"); await t.pg.fill("#remDate", d(5)); await t.pg.click("#remAct"); await t.wait()
    x = await t.ev("S.items.find(x=>x.ID===901)")
    check(x["Tip"] == "Akcija" and x["Zadatak"] == "Novi tekst" and x["Rok"] == d(5), f"pretvaranje ne preuzima upravo unesene izmjene: {x}")
    check(not t.errors, f"JS greške: {t.errors}")

@test
async def obligations_menu_mine_and_followup(t: Ctx):
    """v143: 'Akcije' is now 'Obaveze' with a submenu Moje / Follow-up (no 'Sve'); the screens say 'obaveza'."""
    await t.load(state([A(1, "Moja stvar", "Ivan", d(2)), A(2, "Sanjina stvar", "Sanja Lončar", d(-1))]))
    nav = await t.pg.inner_text("nav")
    check("Obaveze" in nav and "Akcije" not in nav, f"meni: {nav[:200]}")
    await t.nav("akcije")
    check(await t.pg.is_visible("#navSubObaveze"), "nema podmenija Obaveze")
    sub = await t.pg.inner_text("#navSubObaveze")
    check("Moje" in sub and "Follow-up" in sub and "Sve" not in sub and "1 kasni" in sub, f"podmeni: {sub}")
    view = await t.pg.inner_text("#view")
    check("Moje obaveze" in view and "Moja stvar" in view and "Sanjina stvar" not in view, "Moje prikazuje i tuđe obaveze")
    await t.pg.click('[data-act-scope="followup"]'); await t.wait()
    view = await t.pg.inner_text("#view")
    check("Follow-up" in view and "Sanjina stvar" in view and "Moja stvar" not in view, "Follow-up ne prikazuje samo tuđe obaveze")
    await t.pg.click('[data-nav="akcije"]'); await t.wait()
    check(not await t.pg.is_visible("#navSubObaveze"), "podmeni Obaveze se ne skuplja drugim klikom (v149)")
    await t.pg.click('[data-nav="akcije"]'); await t.wait()
    check(await t.pg.is_visible("#navSubObaveze"), "podmeni Obaveze se ne otvara ponovo")
    check(await t.pg.locator("[data-scope-filter]").count() == 0, "stari izbor Moje/Follow-up/Sve je i dalje na ekranu")
    await t.nav("nedjelja")
    check(not await t.pg.is_visible("#navSubObaveze"), "podmeni ostaje otvoren van Obaveza")

@test
async def carried_topic_shows_earlier_terms(t: Ctx):
    """v142: a carried topic shows its earlier terms (discussion, outcomes, my notes) in a folded 'Ranije' block — not in the minutes; closed minutes are searchable as 'Zapisnici' and open at the topic."""
    m1 = dict(MEET, ID=1, Naslov="Odbor", Datum=d(-14), Status="Završen")
    m2 = dict(MEET, ID=2, Naslov="Odbor", Datum=d(-7), Status="Završen")
    m3 = dict(MEET, ID=3, Naslov="Odbor", Datum=d(0), Status="Aktivan")
    a1 = dict(TOPIC, ID=30, KolegijumID=1, Zadatak="Reosiguranje flote", IzDiskusije="Prva rasprava o floti", MojeBiljeske="privatno ranije",
              Zakljucci=[{"ID": 1, "Tekst": "Odluka jedan", "Vrsta": "Odluka"}], PrenesenoNaSastanakID=2)
    a2 = dict(TOPIC, ID=31, KolegijumID=2, Zadatak="Reosiguranje flote", IzDiskusije="Druga rasprava", PrenesenoIzSastankaID=1,
              Zakljucci=[{"ID": 2, "Tekst": "Pribaviti ponude", "Vrsta": "Zadatak"}])
    await t.load(state([a1, a2], [m1, m2, m3]))
    await t.ev("carryTopicsInto(meetingById(3),[S.items.find(x=>x.ID===31)]);save();true")
    new_id = await t.ev("S.items.find(x=>x.KolegijumID===3).ID")
    check(await t.ev(f"S.items.find(x=>x.ID==={new_id}).PrenesenoIzTemeID") == 31, "prenos ne pamti temu iz koje je prenesena")
    await t.ev("meetingDialog(3)"); await t.wait()
    summ = await t.pg.inner_text(".histBox summary")
    check("2 ranija termina" in summ, f"blok Ranije: {summ}")
    await t.pg.click(".histBox summary"); await t.wait()
    hist = await t.pg.inner_text(".histBox")
    for txt in ["Druga rasprava", "Pribaviti ponude", "Prva rasprava o floti", "Odluka jedan", "privatno ranije"]:
        check(txt in hist, f"u bloku Ranije nema: {txt}")
    check(hist.index("Druga rasprava") < hist.index("Prva rasprava"), "raniji termini nisu od najnovijeg")
    await t.ev("closeDlg();meetingMinutesDialog(3)"); await t.wait()
    mins = await t.pg.inner_text("#dlgBody")
    check("Prva rasprava" not in mins and "Druga rasprava" not in mins and "privatno" not in mins, "raniji termini su ušli u zapisnik")
    await t.ev("closeDlg();startLive(3)"); await t.wait(300)
    check(await t.pg.locator(".lmTop .histBox").count() == 1, "u vođenju uživo nema bloka Ranije")
    await t.ev("exitLive()"); await t.wait()
    await t.pg.keyboard.press("Control+k"); await t.wait(); await t.pg.fill("#gsInput", "prva rasprava"); await t.pg.click('[data-gs-k="zapisnici"]'); await t.wait(300)
    res = await t.pg.inner_text("#gsResults")
    check("Zapisnik" in res, f"zapisnik nije nađen: {res}")
    await t.pg.click("#gsResults [data-gs]"); await t.wait(150)
    check(await t.ev("document.querySelector('[data-min-topic=\"30\"]')?.classList.contains('gsFlash')"), "zapisnik se ne otvara na pronađenoj temi")
    await t.pg.click(".gsBack"); await t.wait(); await t.pg.fill("#gsInput", "privatno ranije"); await t.wait(300)
    check(await t.pg.locator("#gsResults [data-gs]").count() == 0, "privatna bilješka se nalazi kao dio zapisnika")
    check(not t.errors, f"JS greške: {t.errors}")

@test
async def outcome_decision_or_task(t: Ctx):
    """v141: each outcome is a Decision (a record) or a Task (who and by when); a task may wait for its owner; old untyped conclusions are shown as decisions and stay on the follow-up list until sorted; minutes group them."""
    topic = dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Stari zaključak bez vrste"}])
    await t.load(state([topic], [dict(MEET)]))
    await t.ev("startLive(1)"); await t.wait(300); await t.ev("liveSelectTopic(10,true)"); await t.wait()
    await t.pg.fill("#liveNewConcl", "Kampanja ide u januaru"); await t.pg.press("#liveNewConcl", "Enter"); await t.wait()
    await t.pg.click('[data-new-kind="Zadatak"]'); await t.pg.fill("#liveNewConcl", "Pripremiti uporednu analizu"); await t.pg.press("#liveNewConcl", "Enter"); await t.wait()
    c = await t.ev("S.items.find(x=>x.ID===10).Zakljucci.map(z=>[z.Tekst,z.Vrsta||''])")
    check(c == [["Stari zaključak bez vrste", ""], ["Kampanja ide u januaru", "Odluka"], ["Pripremiti uporednu analizu", "Zadatak"]], f"vrste: {c}")
    check(await t.ev("S.items.filter(x=>x.Tip==='Akcija').length") == 0, "zadatak bez odgovornog je napravio akciju")
    groups = await t.ev("[...document.querySelectorAll('.lcGroup')].map(g=>g.innerText)")
    check([g.upper() for g in groups] == ["ODLUKE", "ZADACI"], f"grupe uživo: {groups}")
    await t.ev("exitLive()"); await t.wait()
    await t.ev("closeDlg();route='sastanci';meetingsView.tab='conclusions';render()"); await t.wait()
    view = await t.pg.inner_text("#meetingResults")
    check("Pripremiti uporednu analizu" in view and "Stari zaključak bez vrste" in view and "Kampanja ide u januaru" not in view, f"lista zadataka bez roka: {view}")
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    body = await t.pg.inner_text("#dlgBody")
    check("ODLUKE" in body.upper() and "ZADACI" in body.upper(), "zapisnik nema blokove Odluke i Zadaci")
    check("Odgovorni i rok još nijesu određeni" in body and "Nije dodijeljeno" in body, "zadatak bez odgovornog nije jasno označen u zapisniku")
    pts = await t.ev("topicPoints(S.items.find(x=>x.ID===10),1).map(p=>[p.no,p.kind,p.text])")
    check(pts[-1] == ["1.3", "Zadatak", "Pripremiti uporednu analizu"] and pts[0][1] == "Odluka", f"redoslijed: {pts}")
    check(not t.errors, f"JS greške: {t.errors}")

@test
async def private_notes_stay_private(t: Ctx):
    """v140: 'Moje bilješke' on a topic are shown to me (meeting screen, live, search) and never reach the minutes, PDF data, text, invitation or share text."""
    tp = dict(TOPIC, IzDiskusije="Javna teza", MojeBiljeske="TAJNO-zapazanje-1")
    await t.load(state([tp], [dict(MEET, Ucesnici=["Sanja Lončar"])]))
    await t.ev("meetingDialog(1)"); await t.wait()
    check("TAJNO-zapazanje-1" in await t.pg.inner_text(".mdPriv"), "privatna bilješka se ne vidi na ekranu sastanka")
    await t.ev("closeDlg();startLive(1)"); await t.wait(300)
    check(await t.pg.is_visible("#livePriv"), "nema polja za privatnu bilješku u vođenju uživo")
    await t.pg.fill("#livePriv", "TAJNO-zapazanje-2 uživo"); await t.wait(900)
    check(await t.ev(f"S.items.find(x=>x.ID==={TOPIC['ID']}).MojeBiljeske") == "TAJNO-zapazanje-2 uživo", "privatna bilješka se ne čuva")
    leaks = await t.ev(f"""(()=>{{const m=meetingById(1),d=meetingMinutesData(m),tp=S.items.find(x=>x.ID==={TOPIC['ID']});
      return {{data:JSON.stringify(d),text:minutesPlainText(d,m.ZapisnikDraft||{{}}),invite:meetingInviteText(m),share:itemShareText(tp)}}}})()""")
    for k, v in leaks.items():
        check("TAJNO" not in v, f"privatna bilješka je procurila u: {k}")
    check("Javna teza" in leaks["text"], "javna diskusija nestala iz zapisnika")
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    check("TAJNO" not in await t.pg.inner_text("#dlgBody"), "privatna bilješka je u prikazu zapisnika")
    await t.ev("closeDlg()"); await t.wait()
    await t.pg.keyboard.press("Control+k"); await t.wait(); await t.pg.fill("#gsInput", "tajno zapazanje"); await t.wait(300)
    check(await t.pg.locator("#gsResults [data-gs]").count() >= 1, "pretraga ne nalazi privatnu bilješku")
    check(not t.errors, f"JS greške: {t.errors}")

@test
async def finished_items_folded(t: Ctx):
    """v140: finished items are not listed crossed out; one '✓ N završeno' line opens them."""
    items = [A(1, "Otvorena stvar", "Ivan", d(0)), A(2, "Gotova stvar", "Ivan", d(0), Status="Završeno", ZavrsenDatum=d(0))]
    await t.load(state(items))
    check(not await t.pg.is_visible("text=Gotova stvar"), "završena stavka se i dalje vidi precrtana")
    fold = t.pg.locator(".wkDoneFold summary").first
    check("1 završeno" in await fold.inner_text(), "nema reda '✓ 1 završeno'")
    await fold.click(); await t.wait()
    check(await t.pg.is_visible("text=Gotova stvar"), "klik na '✓ 1 završeno' ne otvara završene")

@test
async def close_with_next_step(t: Ctx):
    """v137: closing asks 'Šta dalje': rework keeps it open with new deadline and history; next step closes and opens a linked obligation; meeting closes and puts the outcome on an agenda."""
    items = [A(1, "Analiza troškova", "Sanja Lončar", d(2)), A(2, "Prikupiti ponude", "Ivan", d(1))]
    await t.load(state(items, [dict(MEET, ID=1, Datum=d(2), Status="Aktivan")]))
    # rework
    await t.ev("itemDialog(1)"); await t.wait(); await t.pg.click("#done"); await t.wait()
    await t.pg.click('.cadModes label:has-text("Vraćam na doradu")')
    check(await t.pg.inner_text("#cadSave") == "Vrati na doradu", "dugme ne prati izbor")
    await t.pg.fill("#cadRework", "Fali poređenje sa planom"); await t.pg.click('[data-due-for="cadReworkDue"][data-due-add="3"]')
    await t.pg.click("#cadSave"); await t.wait()
    x = await t.ev("S.items.find(z=>z.ID===1)")
    check(x["Status"] == "Otvoreno" and x["Rok"] == d(3) and len(x.get("Dorade", [])) == 1 and x["Dorade"][0]["StariRok"] == d(2), f"dorada nije upisana: {x}")
    await t.ev("closeDlg()"); await t.nav("akcije"); await t.pg.click('[data-act-scope="followup"]'); await t.wait()
    check("dorada 1" in await t.pg.inner_text("#tasks"), "lista ne pokazuje 'dorada 1'")
    # next step
    await t.ev("completeActionDialog(1)"); await t.wait()
    await t.pg.click('.cadModes label:has-text("Sljedeći korak")')
    check(await t.pg.input_value("#cadNextWho") == "Sanja Lončar", "odgovorni nije prenesen")
    await t.pg.fill("#cadNextWho", "Marko"); await t.pg.click("#cadSave"); await t.wait()
    x = await t.ev("S.items.find(z=>z.ID===1)")
    nx = await t.ev("S.items.find(z=>z.PrethodnaAkcijaID===1)")
    check(x["Status"] == "Završeno" and nx and nx["Odgovoran"] == "Marko" and nx["Rok"] == d(7) and nx["Status"] == "Otvoreno" and nx["Zadatak"] == "Nastavak: Analiza troškova", f"sljedeći korak nije napravljen: {nx}")
    await t.ev(f"closeDlg();itemDialog({nx['ID']})"); await t.wait()
    check("Prethodni korak" in await t.pg.inner_text("#dlgBody"), "nema veze na prethodni korak")
    await t.pg.click("[data-chain-item]"); await t.wait()
    body = await t.pg.inner_text("#dlgBody")
    check("Dorada 1" in body and "Sljedeći korak" in body and "Fali poređenje" in body, "lanac/istorija dorada se ne vidi na prethodnoj obavezi")
    # to a meeting
    await t.ev("closeDlg();completeActionDialog(2)"); await t.wait()
    await t.pg.click('.cadModes label:has-text("Na sastanak")'); await t.pg.fill("#cadComment", "Stigle tri ponude")
    await t.pg.click("#cadSave"); await t.wait()
    await t.pg.click('[data-at-meeting="1"]'); await t.wait()
    x = await t.ev("S.items.find(z=>z.ID===2)")
    topic = await t.ev("S.items.find(z=>z.PovezanaAkcijaID===2&&z.KolegijumID===1)")
    check(x["Status"] == "Završeno" and topic and "Stigle tri ponude" in (topic.get("Napomena") or ""), f"ishod nije otišao na sastanak: {x} {topic}")
    check(not await t.pg.is_visible("#cadSave"), "prozor 'Završi akciju' ostaje otvoren nakon izbora sastanka")
    check(not t.errors, f"JS greške: {t.errors}")

@test
async def search_jumps_to_place_and_back(t: Ctx):
    """v135: result opens the exact topic/conclusion (scrolled, highlighted); '← Nazad na rezultate' and Esc keep query, filters, selection; projects open; recently opened."""
    ser = [{"ID": 1, "Naziv": "Uprava", "Status": "Aktivan", "Ucesnici": []},
           {"ID": 2, "Naziv": "Projekat Lovćen", "Tip": "Projektna", "Status": "Aktivan", "Ucesnici": []}]
    long = "Duga diskusija. " * 60
    topics = [dict(TOPIC, ID=10 + k, KolegijumID=1, Zadatak=f"Tema {k}", IzDiskusije=long,
                   Zakljucci=[{"ID": 100 + k * 10 + j, "Tekst": f"Zaključak {k}.{j}"} for j in range(3)]) for k in range(1, 5)]
    topics[3]["Zakljucci"][2]["Tekst"] = "Raspisati tender za reosiguranje flote"
    await t.load(state(topics, [dict(MEET, ID=1, SerijaID=1, Datum=d(-2))], ser))
    await t.pg.click("#navSearch"); await t.wait()
    await t.pg.fill("#gsInput", "flote"); await t.wait(300)
    await t.pg.click('[data-gs-k="zakljucci"]'); await t.wait()
    await t.pg.click("#gsResults [data-gs]"); await t.wait(150)
    check(await t.ev("!!document.querySelector('#dlgBody .mdHead')"), "zaključak ne otvara sastanak")
    check(await t.ev("document.querySelector('[data-pt=\"14:142\"]')?.classList.contains('gsFlash')"), "pronađeni zaključak nije istaknut")
    await t.wait(400)
    check(await t.ev("(()=>{const r=document.querySelector('[data-pt=\"14:142\"]').getBoundingClientRect();return r.top>0&&r.bottom<innerHeight})()"), "prikaz nije pomjeren na pronađeni zaključak")
    check(await t.pg.is_visible(".gsBack"), "nema '← Nazad na rezultate'")
    await t.pg.click(".gsBack"); await t.wait()
    check(await t.pg.input_value("#gsInput") == "flote", "povratak ne čuva pojam")
    check(await t.ev("document.querySelector('[data-gs-k=\"zakljucci\"]').classList.contains('on')"), "povratak ne čuva filter")
    check(await t.ev("!!document.querySelector('#gsResults .gsRes.active')"), "povratak ne čuva izabrani rezultat")
    # topic result jumps to the topic; Esc also returns to results
    await t.pg.click('[data-gs-k="all"]'); await t.pg.fill("#gsInput", "tema 3"); await t.wait(300)
    await t.pg.locator("#gsResults [data-gs]", has_text="Tema 3").first.click(); await t.wait(150)
    check(await t.ev("document.querySelector('[data-meeting-note=\"13\"]')?.classList.contains('gsFlash')"), "tema nije istaknuta")
    await t.pg.keyboard.press("Escape"); await t.wait()
    check(await t.pg.is_visible("#gsInput") and await t.pg.input_value("#gsInput") == "tema 3", "Esc ne vraća na rezultate")
    # project result opens the project
    await t.pg.fill("#gsInput", "lovcen"); await t.wait(300)
    await t.pg.click("#gsResults [data-gs]"); await t.wait()
    check(await t.ev("document.getElementById('dlgBody').innerText.includes('Projekat Lovćen')") and await t.pg.is_visible(".gsBack"), "projekat se ne otvara iz pretrage")
    await t.ev("closeDlg()"); await t.wait()
    # recently opened shows when nothing is typed
    await t.pg.click("#navSearch"); await t.wait(); await t.pg.fill("#gsInput", ""); await t.wait(300)
    res = await t.pg.inner_text("#gsResults")
    check("NEDAVNO OTVARANO" in res.upper() and "Projekat Lovćen" in res and "Uprava" in res, "nema bloka 'Nedavno otvarano'")
    check(not t.errors, f"JS greške: {t.errors}")

@test
async def global_search(t: Ctx):
    """v132: one search (sidebar and Ctrl+K) over obligations, meetings, topics, discussion, conclusions, notes and materials; filters; Enter opens."""
    ser = [{"ID": 1, "Naziv": "JG Georg", "Status": "Aktivan", "Ucesnici": []}]
    topic = dict(TOPIC, KolegijumID=1, Zadatak="Reosiguranje 2027", IzDiskusije="Ponuda Münchener Re je skuplja", Zakljucci=[{"ID": 1, "Tekst": "Tender za reosiguranje u januaru"}],
                 Materijali=[{"ID": "f1", "Naziv": "Reosiguranje_ponude.xlsx"}])
    items = [topic, A(1, "Pripremiti tender za reosiguranje", "Sanja Lončar", d(-2), KolegijumID=1),
             A(2, "Stari tender reosiguranja", "Marko", d(-60), Status="Završeno", ZavrsenDatum=d(-50)),
             {"ID": 3, "Tip": "Beleška", "Zadatak": "Ideja: reosiguranje kroz grupu", "Status": "Arhivirana", "Oblast": "Poslovno"}]
    await t.load(state(items, [dict(MEET, ID=1, SerijaID=1, Datum=d(-3), Status="Završen")], ser))
    await t.pg.click("#navSearch"); await t.wait()
    await t.pg.fill("#gsInput", "reosiguranj tender"); await t.wait(400)
    res = await t.pg.inner_text("#gsResults")
    for s in ["Pripremiti tender za reosiguranje", "Stari tender reosiguranja", "Tender za reosiguranje u januaru"]:
        check(s in res, f"nedostaje u rezultatima: {s}")
    check("ZAKLJUČCI" in res.upper() and "OBAVEZE" in res.upper(), "rezultati nisu grupisani po vrsti")
    await t.pg.fill("#gsInput", "munchener"); await t.wait(400)
    check("Reosiguranje 2027" in await t.pg.inner_text("#gsResults"), "tema nije nađena po diskusiji (ü/u)")
    await t.pg.fill("#gsInput", "reosiguranje"); await t.wait(400)
    res = await t.pg.inner_text("#gsResults")
    check("Ideja: reosiguranje kroz grupu" in res and "Reosiguranje_ponude.xlsx" in res, "arhivirana beleška ili materijal nisu nađeni")
    check("Stari tender reosiguranja" in res, "pretraga ne nalazi drugi padež (reosiguranje → reosiguranja)")
    await t.pg.click('[data-gs-k="obaveze"]'); await t.wait()
    check("Ideja: reosiguranje" not in await t.pg.inner_text("#gsResults"), "filter 'Obaveze' ne radi")
    await t.pg.click('[data-gs-p="30"]'); await t.wait()
    check("Stari tender" not in await t.pg.inner_text("#gsResults"), "filter perioda ne radi")
    await t.pg.press("#gsInput", "Enter"); await t.wait(300)
    check(await t.ev("document.getElementById('dlgBody').innerText.includes('Pripremiti tender za reosiguranje')"), "Enter ne otvara prvi rezultat")
    # v133: mouse click opens a result; typing key by key works; one broken record does not break search
    await t.ev("closeDlg()"); await t.wait()
    await t.ev("S.items.push({ID:999,Tip:'Beleška',Zadatak:'Pokvaren zapis munchener',Zakljucci:'nije lista',AgendaStavka:true});true")
    await t.pg.click("#navSearch"); await t.wait()
    await t.pg.fill("#gsInput", ""); await t.pg.keyboard.type("munch", delay=30); await t.wait(400)
    btn = t.pg.locator("#gsResults [data-gs]", has_text="Reosiguranje 2027").first
    check(await btn.count() == 1, "kucanje slovo po slovo ne daje rezultate (ili jedan pokvaren zapis ruši pretragu)")
    first = await btn.inner_text()
    await btn.click(); await t.wait(300)
    check(await t.ev("document.getElementById('dlgBody').innerText.includes('Reosiguranje 2027')"), "klik mišem ne otvara rezultat")
    await t.ev("closeDlg()"); await t.wait()
    # v134: a filter without typing lists everything of that kind in the period
    await t.ev("closeDlg()"); await t.wait()
    await t.pg.click("#navSearch"); await t.wait(); await t.pg.fill("#gsInput", ""); await t.wait(300)
    await t.pg.click('[data-gs-k="zakljucci"]'); await t.wait()
    res = await t.pg.inner_text("#gsResults")
    check("Tender za reosiguranje u januaru" in res and "Pripremiti tender" not in res, "izbor 'Zaključci' bez kucanja ne prikazuje spisak zaključaka")
    await t.pg.click('[data-gs-p="7"]'); await t.wait()
    check("Tender za reosiguranje u januaru" in await t.pg.inner_text("#gsResults"), "zaključak sa sastanka od prije 3 dana nije u 7 dana")
    await t.pg.click('[data-gs-k="obaveze"]'); await t.wait()
    res = await t.pg.inner_text("#gsResults")
    check("Pripremiti tender" in res and "Stari tender" not in res, "Obaveze + 7 dana ne filtrira po periodu")
    # v136: obligations list late first, then nearest deadline, finished last
    await t.ev("closeDlg()"); await t.wait()
    await t.ev(f"S.items.push({{ID:501,Tip:'Akcija',Zadatak:'Daleki rok u martu',Odgovoran:'Ivan',Rok:'{d(90)}',Status:'Otvoreno',Oblast:'Poslovno'}},{{ID:502,Tip:'Akcija',Zadatak:'Rok sjutra',Odgovoran:'Ivan',Rok:'{d(1)}',Status:'Otvoreno',Oblast:'Poslovno'}});true")
    await t.pg.click("#navSearch"); await t.wait(); await t.pg.fill("#gsInput", ""); await t.wait(300)
    await t.pg.click('[data-gs-k="obaveze"]'); await t.wait()
    order = await t.ev("[...document.querySelectorAll('#gsResults .gsTitle')].map(e=>e.innerText)")
    check(order[:3] == ["Pripremiti tender za reosiguranje", "Rok sjutra", "Daleki rok u martu"] and order[-1] == "Stari tender reosiguranja", f"pogrešan redoslijed obaveza: {order}")
    await t.ev("closeDlg()"); await t.wait()
    await t.pg.keyboard.press("Control+k"); await t.wait()
    check(await t.pg.is_visible("#gsInput"), "Ctrl+K ne otvara pretragu")

@test
async def sidebar_series_submenu_toggles(t: Ctx):
    ser = [{"ID": 1, "Naziv": "Uži kolegijum", "Status": "Aktivan", "Ucesnici": []}]
    await t.load(state([], [{"ID": 1, "SerijaID": 1, "Datum": d(1), "Ucesnici": [], "Status": "Aktivan"}], ser))
    hid = lambda: t.ev("document.getElementById('navSubSastanci').hidden")
    await t.nav("sastanci"); check(not await hid(), "podmeni Sastanci se ne otvara")
    await t.nav("sastanci"); check(await hid(), "ponovni klik ne sklapa podmeni")
    await t.nav("akcije"); check(await hid(), "podmeni ostaje otvoren na drugom ekranu")

@test
async def sidebar_tools_and_counts(t: Ctx):
    """v113: Backup, history, people and update are reachable from the sidebar; counts turn red when something is late."""
    await t.load(state([A(1, "Kasni", "Ivan", d(-1)), A(2, "Uredu", "Ivan", d(2))], _lastBackup=d(-20)))
    cnt = t.pg.locator('[data-navcount="nedjelja"]')
    check(await cnt.inner_text() == "1" and "late" in await cnt.get_attribute("class"), "broj ne pokazuje crveno ono što kasni")
    check("kasni" in (await cnt.get_attribute("title") or ""), "broj nema objašnjenje")
    check(await t.pg.is_visible('[data-tool="backup"] .navDot'), "nema podsjetnika za backup")
    await t.pg.click('[data-tool="backup"]'); await t.wait()
    check(await t.pg.is_visible("#mExport") and await t.pg.is_visible("#mImport"), "Backup nije dostupan iz menija")
    await t.ev("closeDlg()"); await t.pg.click('[data-tool="history"]'); await t.wait()
    check(await t.pg.locator("#crPeriod").count() == 1, "Istorija se ne otvara iz menija")
    await t.ev("closeDlg()"); await t.pg.click('[data-tool="people"]'); await t.wait()
    check(await t.ev("document.getElementById('dlg').open"), "Osobe se ne otvaraju iz menija")
    check("v1" in await t.pg.inner_text("#navVerTxt"), "verzija nije prikazana u meniju")

@test
async def print_minutes_hides_edit_buttons(t: Ctx):
    await t.load(state([dict(TOPIC, Zakljucci=[{"ID": 1, "Tekst": "Odluka"}])], [dict(MEET)]))
    await t.ev("meetingMinutesDialog(1)"); await t.wait()
    await t.pg.emulate_media(media="print")
    vis = await t.ev("[...document.querySelectorAll('#dlgBody .minutesEdit,#dlgBody button')].some(b=>b.offsetParent!==null)")
    await t.pg.emulate_media(media="screen")
    check(not vis, "dugmad 'Ispravi' se vide pri štampi")

# ---------------------------------------------------------------- runner

async def run_one(browser, fn, url):
    ctx = await browser.new_context(viewport={"width": 1536, "height": 870}, accept_downloads=True, timezone_id="Europe/Podgorica", locale="sr-Latn-ME")
    await ctx.add_init_script(STANDALONE)
    page = await ctx.new_page(); errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda dlg: asyncio.ensure_future(dlg.accept()))
    await page.goto(url); await page.wait_for_timeout(300)
    t = Ctx(page, errors, url)
    try:
        await fn(t)
        if errors: raise AssertionError("JS greške u aplikaciji: " + " | ".join(errors))
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}" + ("" if isinstance(e, AssertionError) else "\n" + traceback.format_exc(limit=2))
    finally:
        await ctx.close()

async def main():
    flt = sys.argv[1] if len(sys.argv) > 1 else ""
    sel = [f for f in TESTS if flt in f.__name__]
    srv, url = serve_repo()
    async with async_playwright() as p:
        kw = {"args": ["--no-sandbox"]}
        if os.environ.get("CHROME_PATH"): kw["executable_path"] = os.environ["CHROME_PATH"]
        browser = await p.chromium.launch(**kw)
        failed = 0
        for fn in sel:
            err = await run_one(browser, fn, url)
            print(("  OK   " if not err else "  FAIL ") + fn.__name__ + ("" if not err else "\n         " + err))
            failed += bool(err)
        await browser.close()
    srv.shutdown()
    print(f"\n{len(sel)-failed}/{len(sel)} testova prošlo")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    asyncio.run(main())
