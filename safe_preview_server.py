"""Minimal non-gambling Telegram Web App preview server.
Serves a neutral status page and a health endpoint only; no game, payment,
betting, deposit, withdrawal, or user-balance APIs are included.
"""
import os
from aiohttp import web

PAGE = """<!doctype html>
<html lang=\"ru\">
<head>
  <meta charset=\"utf-8\">
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">
  <title>GRINCHBATTLES</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; min-height: 100vh; display: grid; place-items: center;
      padding: 24px; background: #101014; color: #f5f5f7;
      font: 16px system-ui, sans-serif; text-align: center; }
    main { max-width: 440px; padding: 28px; border: 1px solid #34343c;
      border-radius: 20px; background: #1d1d24; }
    h1 { margin-top: 0; font-size: 26px; }
    p { color: #c7c7d0; line-height: 1.5; }
  </style>
</head>
<body><main>
  <h1>GRINCHBATTLES</h1>
  <p>Веб-приложение и сервер доступны.</p>
  <p>Это безопасная диагностическая страница для проверки подключения.</p>
</main></body></html>"""

async def index(_request: web.Request) -> web.Response:
    return web.Response(text=PAGE, content_type="text/html", charset="utf-8")

async def health(_request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})

app = web.Application()
app.add_routes([web.get("/", index), web.get("/health", health)])

if __name__ == "__main__":
    web.run_app(app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
