import asyncio
import logging
import os
import httpx
from aiohttp import web
from catalog_api import create_app

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("supreme_bot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "9247479920:AAGtnxxs-c_lUP7By22ooNq73FIcvnew238").strip()
PORT = int(os.getenv("PORT", "10000"))


async def start_api_server() -> web.AppRunner:
    app = create_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=PORT)
    await site.start()
    logger.info("API server listening on 0.0.0.0:%s", PORT)
    return runner


async def poll_telegram() -> None:
    if not BOT_TOKEN:
        logger.warning("BOT_TOKEN is not set; polling skipped")
        while True:
            await asyncio.sleep(3600)

    base_url = f"https://api.telegram.org/bot{BOT_TOKEN}"
    offset = 0

    async with httpx.AsyncClient(timeout=35.0) as client:
        while True:
            try:
                resp = await client.get(
                    f"{base_url}/getUpdates",
                    params={"offset": offset, "timeout": 25},
                )
                data = resp.json()
                if not data.get("ok"):
                    await asyncio.sleep(3)
                    continue

                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    message = update.get("message") or update.get("edited_message")
                    if not message:
                        continue

                    chat_id = message["chat"]["id"]
                    text = (message.get("text") or "").strip()

                    if text == "/start":
                        reply = "Бот работает. Каталог доступен через API."
                    elif text:
                        reply = f"Принято: {text}"
                    else:
                        continue

                    await client.post(
                        f"{base_url}/sendMessage",
                        json={"chat_id": chat_id, "text": reply},
                    )
            except Exception as exc:
                logger.error("Polling error: %s", exc)
                await asyncio.sleep(3)


async def main() -> None:
    runner = await start_api_server()
    try:
        await poll_telegram()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
