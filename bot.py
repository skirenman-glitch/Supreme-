import asyncio
import json
import logging
import os
from pathlib import Path
from aiohttp import web
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

NL = chr(10)
BOT_TOKEN = os.getenv("BOT_TOKEN", "9247479920:AAGtnxxs-c_lUP7By22ooNq73FIcvnew238").strip()
ORDER_WEBHOOK_SECRET = os.getenv("ORDER_WEBHOOK_SECRET", "").strip()
PORT = int(os.getenv("PORT", "10000"))

DEFAULT_ADMIN_IDS = {5267155481, 1966069994}
raw_admin_ids = os.getenv("ADMIN_CHAT_IDS", "").strip()
if raw_admin_ids:
    ADMIN_CHAT_IDS = {
        int(x.strip())
        for x in raw_admin_ids.replace(";", ",").split(",")
        if x.strip().lstrip("-").isdigit()
    }
else:
    ADMIN_CHAT_IDS = DEFAULT_ADMIN_IDS

DB_PATH = Path("orders_db.json")
app_ref: Application | None = None


def is_admin(chat_id: int | None) -> bool:
    return chat_id is not None and chat_id in ADMIN_CHAT_IDS


def load_orders() -> dict:
    if not DB_PATH.exists():
        return {}
    try:
        return json.loads(DB_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_orders(data: dict) -> None:
    DB_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def moderation_kb(order_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ Схвалити", callback_data=f"approve:{order_id}"),
                InlineKeyboardButton("❌ Відхилити", callback_data=f"reject:{order_id}"),
            ]
        ]
    )


async def send_to_admins(bot, text: str, reply_markup=None) -> None:
    for admin_id in ADMIN_CHAT_IDS:
        try:
            await bot.send_message(chat_id=admin_id, text=text, reply_markup=reply_markup)
        except Exception as e:
            logger.warning("Failed to send to admin %s: %s", admin_id, e)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat:
        return

    args = context.args or []
    orders = load_orders()

    if args and args[0].startswith("order_"):
        order_id = args[0].removeprefix("order_")
        order = orders.get(order_id)
        if not order:
            await msg.reply_text(f"Заявку #{order_id} не знайдено. Якщо що — пишіть @managersupremeshop.")
            return
        order["buyer_chat_id"] = chat.id
        save_orders(orders)
        status = order.get("status", "Очікує перевірки")
        parts = [f"📦 Заявка #{order_id}", f"Статус: {status}"]
        if order.get("eta"):
            parts.append(f"Строки доставки: {order['eta']}")
        if order.get("reject_reason"):
            parts.append(f"Причина: {order['reject_reason']}")
        await msg.reply_text(NL.join(parts))
        return

    await msg.reply_text(
        NL.join(
            [
                "Привіт! Це бот Supreme's Shop.",
                "Перевірте статус замовлення командою /status <номер> або напишіть @managersupremeshop.",
            ]
        )
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if not msg:
        return
    if not context.args:
        await msg.reply_text("Формат: /status 123456")
        return
    order_id = context.args[0].strip().lstrip("#")
    order = load_orders().get(order_id)
    if not order:
        await msg.reply_text(f"Заявку #{order_id} не знайдено.")
        return
    parts = [f"📦 Заявка #{order_id}", f"Статус: {order.get('status', 'Очікує')}"]
    if order.get("eta"):
        parts.append(f"Строки доставки: {order['eta']}")
    await msg.reply_text(NL.join(parts))


async def cmd_new_order(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat or not is_admin(chat.id):
        return

    order_id = str(msg.message_id)
    orders = load_orders()
    orders[order_id] = {
        "id": order_id,
        "summary": "Кофта Hellstar hoodie (L, #1) × 1 — 1900 ₴",
        "status": "Очікує перевірки",
    }
    save_orders(orders)

    await send_to_admins(
        context.bot,
        NL.join([f"🛍 Нова заявка #{order_id}", orders[order_id]["summary"]]),
        reply_markup=moderation_kb(order_id),
    )


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    chat_id = query.message.chat.id if query.message else query.from_user.id
    if not is_admin(chat_id):
        await query.answer("Недостатньо прав", show_alert=True)
        return

    action, order_id = query.data.split(":", 1)
    if action == "approve":
        context.user_data["mod_action"] = "approve"
        context.user_data["mod_order_id"] = order_id
        await query.message.reply_text(f"Вкажіть строки доставки для заявки #{order_id} (наприклад: 2–3 дні):")
    elif action == "reject":
        context.user_data["mod_action"] = "reject"
        context.user_data["mod_order_id"] = order_id
        await query.message.reply_text(f"Вкажіть причину відхилення для заявки #{order_id}:")
    await query.answer()


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    chat = update.effective_chat
    if not msg or not chat or not is_admin(chat.id):
        return

    action = context.user_data.get("mod_action")
    order_id = context.user_data.get("mod_order_id")
    if not action or not order_id:
        return

    text_val = (msg.text or "").strip()
    orders = load_orders()
    order = orders.setdefault(order_id, {"id": order_id})

    if action == "approve":
        order["status"] = "Схвалено"
        order["eta"] = text_val
        save_orders(orders)
        await send_to_admins(context.bot, f"✅ Заявку #{order_id} схвалено. Строки: {text_val}.")
        buyer_chat_id = order.get("buyer_chat_id")
        if buyer_chat_id:
            try:
                await context.bot.send_message(
                    chat_id=buyer_chat_id,
                    text=NL.join(
                        [
                            f"✅ Заявку #{order_id} перевірено та схвалено!",
                            f"Строки доставки: {text_val}.",
                        ]
                    ),
                )
            except Exception:
                pass
    elif action == "reject":
        order["status"] = "Відхилено"
        order["reject_reason"] = text_val
        save_orders(orders)
        await send_to_admins(context.bot, f"❌ Заявку #{order_id} відхилено. Причина: {text_val}.")
        buyer_chat_id = order.get("buyer_chat_id")
        if buyer_chat_id:
            try:
                await context.bot.send_message(
                    chat_id=buyer_chat_id,
                    text=NL.join(
                        [
                            f"❌ Заявку #{order_id} відхилено.",
                            f"Причина: {text_val}",
                        ]
                    ),
                )
            except Exception:
                pass

    context.user_data.pop("mod_action", None)
    context.user_data.pop("mod_order_id", None)


def cors_headers() -> dict:
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, X-Webhook-Secret",
    }


async def handle_options(request: web.Request) -> web.Response:
    return web.Response(status=204, headers=cors_headers())


async def handle_health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True}, headers=cors_headers())


async def handle_order(request: web.Request) -> web.Response:
    if ORDER_WEBHOOK_SECRET:
        secret = request.headers.get("X-Webhook-Secret", "").strip()
        if secret != ORDER_WEBHOOK_SECRET:
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401, headers=cors_headers())

    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid_json"}, status=400, headers=cors_headers())

    order = payload.get("order") if isinstance(payload, dict) and isinstance(payload.get("order"), dict) else payload
    if not isinstance(order, dict):
        return web.json_response({"ok": False, "error": "missing_order"}, status=400, headers=cors_headers())

    order_id = str(order.get("id") or "").strip()
    if not order_id:
        return web.json_response({"ok": False, "error": "missing_order_id"}, status=400, headers=cors_headers())

    event_type = str(payload.get("event") or "new_order") if isinstance(payload, dict) else "new_order"

    orders = load_orders()
    existing = orders.get(order_id, {})
    existing.update(order)
    existing["id"] = order_id
    if event_type == "payment_submitted":
        existing["status"] = "Очікує перевірки оплати"
    else:
        existing.setdefault("status", "Очікує оплати")
    orders[order_id] = existing
    save_orders(orders)

    items = existing.get("items") or []
    item_lines = [
        f"• {i.get('name', 'Товар')} ({i.get('variant', '-')}, {i.get('size', '-')}) × {i.get('qty', 1)} = {int(i.get('price', 0)) * int(i.get('qty', 1))} ₴"
        for i in items
    ]
    header = "💸 Клієнт зазначив оплату" if event_type == "payment_submitted" else "🛍 Нове замовлення з сайту"
    lines = [
        f"{header} #{order_id}",
        f"👤 {existing.get('name', '-')} ({existing.get('phone', '-')})",
        f"🚚 {existing.get('carrier', '-')}: {existing.get('city', '-')}, відд. №{existing.get('branch', '-')}",
        f"💳 {existing.get('payment', '-')} · До переказу: {existing.get('requiredAmount', existing.get('total', 0))} ₴ (разом {existing.get('total', 0)} ₴)",
    ]
    if existing.get("receipt"):
        lines.append(f"🧾 Квитанція/коментар: {existing['receipt']}")
    if item_lines:
        lines.append("")
        lines.extend(item_lines)

    if app_ref is not None:
        await send_to_admins(app_ref.bot, NL.join(lines), reply_markup=moderation_kb(order_id))

    return web.json_response({"ok": True, "id": order_id}, headers=cors_headers())


async def run_all() -> None:
    global app_ref
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in environment variables.")

    tg_app = Application.builder().token(BOT_TOKEN).build()
    app_ref = tg_app
    tg_app.add_handler(CommandHandler("start", cmd_start))
    tg_app.add_handler(CommandHandler("status", cmd_status))
    tg_app.add_handler(CommandHandler("new_order", cmd_new_order))
    tg_app.add_handler(CallbackQueryHandler(on_callback))
    tg_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    web_app = web.Application()
    web_app.router.add_options("/api/order", handle_options)
    web_app.router.add_get("/health", handle_health)
    web_app.router.add_post("/api/order", handle_order)

    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info("HTTP bridge listening on 0.0.0.0:%s", PORT)

    await tg_app.initialize()
    await tg_app.start()
    await tg_app.updater.start_polling()
    try:
        await asyncio.Event().wait()
    finally:
        await tg_app.updater.stop()
        await tg_app.stop()
        await tg_app.shutdown()
        await runner.cleanup()


def main() -> None:
    asyncio.run(run_all())


if __name__ == "__main__":
    main()
