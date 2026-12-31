import json
import logging
import os
from pathlib import Path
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

BOT_TOKEN = os.getenv("BOT_TOKEN", "9247479920:AAGtnxxs-c_lUP7By22ooNq73FIcvnew238").strip()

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


async def send_to_admins(context: ContextTypes.DEFAULT_TYPE, text: str, reply_markup=None) -> None:
    for admin_id in ADMIN_CHAT_IDS:
        try:
            await context.bot.send_message(chat_id=admin_id, text=text, reply_markup=reply_markup)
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
        eta = order.get("eta")
        text = f"📦 Заявка #{order_id}\nСтатус: {status}"
        if eta:
            text += f"\nСтроки доставки: {eta}"
        if order.get("reject_reason"):
            text += f"\nПричина: {order['reject_reason']}"
        await msg.reply_text(text)
        return

    await msg.reply_text(
        "Привіт! Це бот Supreme's Shop.\n"
        "Перевірте статус замовлення командою /status <номер> або напишіть @managersupremeshop."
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
    text = f"📦 Заявка #{order_id}\nСтатус: {order.get('status', 'Очікує')}"
    if order.get("eta"):
        text += f"\nСтроки доставки: {order['eta']}"
    await msg.reply_text(text)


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
        context,
        f"🛍 Нова заявка #{order_id}\n{orders[order_id]['summary']}",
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
        await send_to_admins(context, f"✅ Заявку #{order_id} схвалено. Строки: {text_val}.")
        buyer_chat_id = order.get("buyer_chat_id")
        if buyer_chat_id:
            try:
                await context.bot.send_message(
                    chat_id=buyer_chat_id,
                    text=f"✅ Заявку #{order_id} перевірено та схвалено!\nСтроки доставки: {text_val}.",
                )
            except Exception:
                pass
    elif action == "reject":
        order["status"] = "Відхилено"
        order["reject_reason"] = text_val
        save_orders(orders)
        await send_to_admins(context, f"❌ Заявку #{order_id} відхилено. Причина: {text_val}.")
        buyer_chat_id = order.get("buyer_chat_id")
        if buyer_chat_id:
            try:
                await context.bot.send_message(
                    chat_id=buyer_chat_id,
                    text=f"❌ Заявку #{order_id} відхилено.\nПричина: {text_val}",
                )
            except Exception:
                pass

    context.user_data.pop("mod_action", None)
    context.user_data.pop("mod_order_id", None)


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in environment variables.")
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("new_order", cmd_new_order))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling()


if __name__ == "__main__":
    main()
