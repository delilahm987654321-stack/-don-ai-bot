import os
import threading
import asyncio
import logging
from flask import Flask
from openai import OpenAI
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

logging.basicConfig(level=logging.INFO)

TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
GROQ_API_KEY = os.environ["GROQ_API_KEY"]
PORT = int(os.environ.get("PORT", "10000"))

# Groq provides an OpenAI-compatible Chat Completions endpoint.
client = OpenAI(
    api_key=GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
)

web = Flask(__name__)
chat_history = {}

SYSTEM_INSTRUCTIONS = """
You are Don, a helpful AI assistant inside Telegram.
Help with ordinary questions and Instagram planning. Be honest: you cannot
register Instagram accounts, bypass verification, or create working login
credentials. Never ask for passwords or verification codes.
"""

@web.get("/")
def health():
    return "Don AI bot is running.", 200

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Hello! I'm Don. I'm online and ready to help. Send me a message. Use /reset to clear our chat."
    )

async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_history.pop(update.effective_chat.id, None)
    await update.message.reply_text("Chat history cleared.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    chat_id = update.effective_chat.id
    history = chat_history.setdefault(chat_id, [])
    history.append({"role": "user", "content": update.message.text})
    history[:] = history[-12:]
    messages = [{"role": "system", "content": SYSTEM_INSTRUCTIONS}] + history
    try:
        result = await asyncio.to_thread(
            client.chat.completions.create,
            model="openai/gpt-oss-20b",
            messages=messages,
        )
        answer = result.choices[0].message.content or "Sorry, I couldn't produce a reply."
        history.append({"role": "assistant", "content": answer})
        history[:] = history[-12:]
        await update.message.reply_text(answer)
    except Exception:
        logging.exception("Groq request failed")
        await update.message.reply_text(
            "I'm having trouble responding right now. Please try again shortly."
        )

def run_health_server():
    web.run(host="0.0.0.0", port=PORT, use_reloader=False)

async def run_telegram():
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("reset", reset))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    await application.initialize()
    await application.bot.delete_webhook(drop_pending_updates=True)
    await application.start()
    await application.updater.start_polling()
    try:
        await asyncio.Event().wait()
    finally:
        await application.updater.stop()
        await application.stop()
        await application.shutdown()

def main():
    threading.Thread(target=run_health_server, daemon=True).start()
    asyncio.run(run_telegram())

if __name__ == "__main__":
    main()
