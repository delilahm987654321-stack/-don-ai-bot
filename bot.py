import os
import threading
import asyncio
import logging
import tempfile
from flask import Flask
from openai import OpenAI
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters
from playwright.sync_api import sync_playwright

logging.basicConfig(level=logging.INFO)
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
GROQ_API_KEY = os.environ["GROQ_API_KEY"]
PORT = int(os.environ.get("PORT", "10000"))

client = OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")
web = Flask(__name__)
chat_history = {}

SYSTEM_INSTRUCTIONS = """
You are Don, a helpful Telegram assistant. Help the user prepare for Instagram
and Facebook account setup, suggest usernames, and create strong passwords
for the user to store privately. You may open official registration pages and
send screenshots when asked. Opening a page is NOT creating an account.
Never claim an account exists until the user completes the official process.
Do not bypass CAPTCHA, phone/email verification, identity checks, rate limits,
or other platform security controls. Never ask the user to send passwords,
one-time codes, recovery codes, or payment details in Telegram. The user must
personally complete and submit registration and verification.
"""

REGISTRATION_PAGES = {
    "instagram": "https://www.instagram.com/accounts/emailsignup/",
    "facebook": "https://www.facebook.com/reg/",
}

@web.get("/")
def health():
    return "Don AI bot is running.", 200

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Hello! I'm Don. Try /instagram or /facebook to open an official signup page. "
        "You must complete registration and verification yourself."
    )

async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_history.pop(update.effective_chat.id, None)
    await update.message.reply_text("Chat history cleared.")

def capture_page(site: str):
    url = REGISTRATION_PAGES[site]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2000)
        path = os.path.join(tempfile.gettempdir(), f"don_{site}_signup.png")
        page.screenshot(path=path, full_page=False)
        title = page.title() or site.capitalize()
        browser.close()
    return path, title

async def open_registration(update: Update, site: str):
    await update.message.reply_text(
        f"Opening the official {site.capitalize()} registration page in my cloud browser. "
        "I'll send a screenshot. This does not create an account; you must complete "
        "signup and security checks yourself."
    )
    try:
        path, title = await asyncio.to_thread(capture_page, site)
        with open(path, "rb") as image_file:
            await update.message.reply_photo(
                photo=image_file,
                caption=f"{title}\nOfficial page: {REGISTRATION_PAGES[site]}\n"
                         "Complete registration directly in the official app or website."
            )
    except Exception:
        logging.exception("Browser action failed for %s", site)
        await update.message.reply_text(
            "I couldn't open the page in my cloud browser. Use the official page instead:\n"
            + REGISTRATION_PAGES[site]
        )

async def instagram(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await open_registration(update, "instagram")

async def facebook(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await open_registration(update, "facebook")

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
        await update.message.reply_text("I'm having trouble responding right now. Please try again shortly.")

def run_health_server():
    web.run(host="0.0.0.0", port=PORT, use_reloader=False)

async def run_telegram():
    application = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("reset", reset))
    application.add_handler(CommandHandler("instagram", instagram))
    application.add_handler(CommandHandler("facebook", facebook))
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
