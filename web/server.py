import base64
import aiosqlite
from aiohttp import web
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

from config import DB_PATH, WEB_HOST, WEB_PORT, DASH_USER, DASH_PASS


@web.middleware
async def basic_auth(request, handler):
    if request.path == "/metrics":
        return await handler(request)
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Basic "):
        return web.Response(status=401, headers={"WWW-Authenticate": "Basic"})
    try:
        login, pwd = base64.b64decode(auth[6:]).decode().split(":", 1)
    except Exception:
        return web.Response(status=401, headers={"WWW-Authenticate": "Basic"})
    if login != DASH_USER or pwd != DASH_PASS:
        return web.Response(status=401, headers={"WWW-Authenticate": "Basic"})
    return await handler(request)


async def metrics(request):
    return web.Response(body=generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


async def leaderboard_api(request):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, title FROM contests WHERE active = 1 ORDER BY id DESC LIMIT 1"
        )
        contest = await cur.fetchone()
        if not contest:
            return web.json_response({"contest": None, "top": []})
        cur = await db.execute(
            "SELECT u.username, e.tickets FROM entries e "
            "LEFT JOIN users u ON u.user_id = e.user_id "
            "WHERE e.contest_id = ? AND e.tickets > 0 "
            "ORDER BY e.tickets DESC LIMIT 50",
            (contest[0],)
        )
        top = [{"username": r[0] or "—", "tickets": r[1]} for r in await cur.fetchall()]
    return web.json_response({"contest": contest[1], "top": top})


async def dashboard_api(request):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "SELECT substr(ts,1,10) AS day, COUNT(DISTINCT user_id) FROM events "
            "WHERE event = 'register' GROUP BY day ORDER BY day"
        )
        regs = [{"day": d, "count": c} for d, c in await cur.fetchall()]

        cur = await db.execute(
            "SELECT id, title FROM contests WHERE active = 1 ORDER BY id DESC LIMIT 1"
        )
        contest = await cur.fetchone()
        top = []
        if contest:
            cur = await db.execute(
                "SELECT u.username, e.tickets FROM entries e "
                "LEFT JOIN users u ON u.user_id = e.user_id "
                "WHERE e.contest_id = ? ORDER BY e.tickets DESC LIMIT 20",
                (contest[0],)
            )
            top = [{"username": u or "—", "tickets": t} for u, t in await cur.fetchall()]

    return web.json_response({
        "registrations": regs,
        "top": top,
        "contest": contest[1] if contest else None,
    })


LEADERBOARD_HTML = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Leaderboard</title>
<style>body{font-family:-apple-system,sans-serif;background:#17212b;color:#fff;padding:16px}
.row{display:flex;justify-content:space-between;padding:8px;border-bottom:1px solid #2b3a4a}
.place{width:32px;color:#7aa7d9}</style></head><body>
<h2 id="title">Загрузка…</h2><div id="list"></div>
<script>
async function load(){
  const r = await fetch('/api/leaderboard'); const d = await r.json();
  document.getElementById('title').textContent = d.contest || 'Нет конкурса';
  const list = document.getElementById('list'); list.innerHTML = '';
  d.top.forEach((u,i)=>{const div=document.createElement('div');div.className='row';
    div.innerHTML=`<span class="place">#${i+1}</span><span>@${u.username}</span><span>${u.tickets} 🎟</span>`;
    list.appendChild(div);});
}
load(); setInterval(load, 10000);
</script></body></html>"""


DASHBOARD_HTML = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dashboard</title>
<style>body{font-family:-apple-system,sans-serif;background:#17212b;color:#fff;padding:16px;max-width:800px;margin:auto}
.bar{background:#2b6cb0;height:20px;margin:4px 0;border-radius:3px}
.row{display:flex;justify-content:space-between;border-bottom:1px solid #2b3a4a;padding:6px 0}
.muted{color:#7aa7d9;font-size:13px}</style></head><body>
<h2 id="title">…</h2><h3>Регистрации по дням</h3><div id="chart"></div>
<h3>Топ-20 по билетам</h3><div id="top"></div>
<script>
async function load(){
  const r = await fetch('/api/dashboard'); const d = await r.json();
  document.getElementById('title').textContent = d.contest || 'Нет активного конкурса';
  const max = Math.max(1, ...d.registrations.map(x=>x.count));
  const chart = document.getElementById('chart'); chart.innerHTML='';
  d.registrations.forEach(x=>{const w=Math.round(x.count/max*100);const div=document.createElement('div');div.className='row';
    div.innerHTML=`<span class="muted">${x.day}</span><div style="flex:1;margin:0 8px"><div class="bar" style="width:${w}%"></div></div><span>${x.count}</span>`;
    chart.appendChild(div);});
  const top = document.getElementById('top'); top.innerHTML='';
  d.top.forEach((u,i)=>{const div=document.createElement('div');div.className='row';
    div.innerHTML=`<span class="muted">#${i+1}</span><span>@${u.username}</span><span>${u.tickets} 🎟</span>`;
    top.appendChild(div);});
}
load(); setInterval(load, 15000);
</script></body></html>"""


async def leaderboard_page(request):
    return web.Response(text=LEADERBOARD_HTML, content_type="text/html")


async def dashboard_page(request):
    return web.Response(text=DASHBOARD_HTML, content_type="text/html")


async def start_web():
    app = web.Application(middlewares=[basic_auth])
    app.router.add_get("/metrics", metrics)
    app.router.add_get("/api/leaderboard", leaderboard_api)
    app.router.add_get("/leaderboard", leaderboard_page)
    app.router.add_get("/api/dashboard", dashboard_api)
    app.router.add_get("/dashboard", dashboard_page)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, WEB_HOST, WEB_PORT)
    await site.start()
