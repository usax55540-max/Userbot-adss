# -*- coding: utf-8 -*-
import os
import json
import asyncio
import logging
import threading
import io
import uuid
import qrcode
import requests
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove
)
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError
from telethon.tl.functions.contacts import AddContactRequest

# ================== CONFIG ==================
BOT_TOKEN = "9258593268:AAHk1hYDBv-iJoscm_2JRHNK6WezvSN3elw"
DATA_FILE = "userbot_data.json"

API_ID_DEFAULT = 38746329
API_HASH_DEFAULT = "dc6d3dd0de462ed07952a64c3253c437"

# Payment Gateway Config
PAYMENT_SERVER = "https://paymentgatewayx.apps.bot-hosting.cloud"
PAYMENT_API_KEY = "gwx_Rdlxuj8ZQrild9Lv97L1HPXBg7OS-liF"
UPI_ID = "vansh111@naviaxis"

# ================== LOGGING ==================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ================== STYLISH FONT ==================
FONT_MAP = {
    'a': '𝘢', 'b': '𝘣', 'c': '𝘤', 'd': '𝘥', 'e': '𝘦', 'f': '𝘧', 'g': '𝘨', 'h': '𝘩', 'i': '𝘪', 'j': '𝘫',
    'k': '𝘬', 'l': '𝘭', 'm': '𝘮', 'n': '𝘯', 'o': '𝘰', 'p': '𝘱', 'q': '𝘲', 'r': '𝘳', 's': '𝘴', 't': '𝘵',
    'u': '𝘶', 'v': '𝘷', 'w': '𝘸', 'x': '𝘹', 'y': '𝘺', 'z': '𝘻',
    'A': '𝘈', 'B': '𝘉', 'C': '𝘊', 'D': '𝘋', 'E': '𝘌', 'F': '𝘍', 'G': '𝘎', 'H': '𝘏', 'I': '𝘐', 'J': '𝘑',
    'K': '𝘒', 'L': '𝘓', 'M': '𝘔', 'N': '𝘕', 'O': '𝘖', 'P': '𝘗', 'Q': '𝘘', 'R': '𝘙', 'S': '𝘚', 'T': '𝘛',
    'U': '𝘜', 'V': '𝘝', 'W': '𝘞', 'X': '𝘟', 'Y': '𝘠', 'Z': '𝘡'
}

def style(text: str) -> str:
    return "".join(FONT_MAP.get(c, c) for c in text)

# ================== GLOBAL STATE ==================
login_state = {}
bot_input_state = {}
awaiting_yes = {}
active_payment_checks = {}

# ================== DATA ==================
_lock = threading.Lock()

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE) as f:
            return json.load(f)
    return {
        "ads": [],
        "running": False,
        "session_str": None,
        "api_id": API_ID_DEFAULT,
        "api_hash": API_HASH_DEFAULT,
        "dm_text": "Hello! Contact @YourBot for details.",
        "dm_bot": "@YourBot",
        "quota_text": "Quota full. Try later.",
        "after_payment_text": "Enjoy methods!",
        "amount": "140",
        "owner_id": None,
        "contacts": [],
        "stats": {
            "qr_generated": 0,
            "successful_payments": 0,
            "total_received": 0
        }
    }

def save_data(d):
    with _lock:
        with open(DATA_FILE, "w") as f:
            json.dump(d, f)

data = load_data()
userbot_client = None
ad_task = None

# ================== PAYMENT GATEWAY FUNCTIONS ==================
def create_order(amount: int):
    """Gateway pe order create karo aur order_id return karo."""
    order_id = "ORD" + uuid.uuid4().hex[:8].upper()
    try:
        headers = {
            "X-API-Key": PAYMENT_API_KEY,
            "Content-Type": "application/json"
        }
        resp = requests.post(
            f"{PAYMENT_SERVER}/api/order",
            headers=headers,
            json={"order_id": order_id, "amount": int(amount)},
            timeout=10
        )
        if resp.status_code == 200:
            return order_id
        else:
            logger.error(f"Order create failed: {resp.status_code} {resp.text}")
            return None
    except Exception as e:
        logger.error(f"Create order error: {e}")
        return None

async def check_payment_status(order_id: str) -> bool:
    """Gateway se verify karo ki payment hua ya nahi."""
    try:
        headers = {"X-API-Key": PAYMENT_API_KEY}
        resp = requests.get(
            f"{PAYMENT_SERVER}/api/verify/{order_id}",
            headers=headers,
            timeout=10
        )
        if resp.status_code == 200:
            result = resp.json()
            # Gateway response check: paid/success/status
            if (
                result.get("status") == "paid" or
                result.get("paid") is True or
                result.get("success") is True or
                result.get("payment_status") == "success"
            ):
                return True
        return False
    except Exception as e:
        logger.error(f"Verify error: {e}")
        return False

# ================== QR GENERATOR ==================
def generate_upi_qr(upi_id: str, amount: str = None) -> io.BytesIO:
    if amount:
        upi_link = f"upi://pay?pa={upi_id}&pn=Merchant&am={amount}&cu=INR"
    else:
        upi_link = f"upi://pay?pa={upi_id}&pn=Merchant&cu=INR"
    img = qrcode.make(upi_link)
    bio = io.BytesIO()
    img.save(bio, "PNG")
    bio.seek(0)
    return bio

# ================== KEYBOARDS ==================
def main_kb():
    kb = [
        [InlineKeyboardButton(style("Login Userbot"), callback_data="ub_login")],
        [InlineKeyboardButton(style("Add Ad Text"), callback_data="ad_add")],
        [InlineKeyboardButton(style("View Ads"), callback_data="ad_view")],
        [InlineKeyboardButton(style("Run Ads"), callback_data="ad_run"),
         InlineKeyboardButton(style("Stop Ads"), callback_data="ad_stop")],
        [InlineKeyboardButton(style("Set DM Bot & Text"), callback_data="set_dm")],
        [InlineKeyboardButton(style("Set Quota Text"), callback_data="set_quota")],
        [InlineKeyboardButton(style("Set Amount"), callback_data="set_amount")],
        [InlineKeyboardButton(style("Set After Payment Text"), callback_data="set_after")],
        [InlineKeyboardButton(style("Stats"), callback_data="stats")],
        [InlineKeyboardButton(style("Status"), callback_data="status")],
    ]
    return InlineKeyboardMarkup(kb)

def contact_kb():
    kb = [[KeyboardButton(style("Share My Contact"), request_contact=True)]]
    return ReplyKeyboardMarkup(kb, resize_keyboard=True, one_time_keyboard=True)

# ================== START ==================
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if data.get("owner_id") is None:
        data["owner_id"] = update.effective_user.id
        save_data(data)
    await update.message.reply_text(
        style("Welcome to Userbot Ad Manager\n\nChoose an option:"),
        reply_markup=main_kb()
    )

# ================== CALLBACK BUTTONS ==================
async def ub_login_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    login_state[uid] = {"step": "contact"}
    await q.message.reply_text(
        style("Please share your phone number using the button below:"),
        reply_markup=contact_kb()
    )

async def ad_add_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    bot_input_state[uid] = "ad_add"
    await q.edit_message_text(style("Send the ad text:"))

async def ad_view_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not data["ads"]:
        await q.edit_message_text(style("No ads added yet."), reply_markup=main_kb())
        return
    txt = "\n\n".join([f"{i+1}. {a}" for i, a in enumerate(data["ads"])])
    await q.edit_message_text(style(f"Ads:\n\n{txt}"), reply_markup=main_kb())

async def ad_run_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not data.get("session_str"):
        await q.edit_message_text(style("Login userbot first!"), reply_markup=main_kb())
        return
    if not data["ads"]:
        await q.edit_message_text(style("Add at least one ad text."), reply_markup=main_kb())
        return
    data["running"] = True
    save_data(data)
    global ad_task
    if ad_task is None or ad_task.done():
        ad_task = asyncio.create_task(ad_loop())
    await q.edit_message_text(style("Ads started!"), reply_markup=main_kb())

async def ad_stop_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data["running"] = False
    save_data(data)
    await q.edit_message_text(style("Ads stopped."), reply_markup=main_kb())

async def set_dm_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    bot_input_state[uid] = "set_dm"
    await q.edit_message_text(
        style("Send in format:\nbot_username | dm_text\n\nExample:\n@MyBot | Hello! Contact @MyBot")
    )

async def set_quota_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    bot_input_state[uid] = "set_quota"
    await q.edit_message_text(style("Send quota text:"))

async def set_amount_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    bot_input_state[uid] = "set_amount"
    await q.edit_message_text(style(f"Current amount: ₹{data.get('amount')}\nSend new amount (number):"))

async def set_after_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    bot_input_state[uid] = "set_after"
    await q.edit_message_text(style("Send text to deliver after payment (e.g. Enjoy methods!):"))

async def stats_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    s = data.get("stats", {})
    txt = (
        f"{style('STATS')}:\n"
        f"{style('Total QR Generated')}: {s.get('qr_generated', 0)}\n"
        f"{style('Total Successful Payments')}: {s.get('successful_payments', 0)}\n"
        f"{style('Total Amount Received')}: ₹{s.get('total_received', 0)}\n"
        f"{style('Current Amount')}: ₹{data.get('amount')}"
    )
    await q.edit_message_text(txt, reply_markup=main_kb())

async def status_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    txt = (
        f"{style('Status')}:\n"
        f"{style('Running')}: {data['running']}\n"
        f"{style('Ads Count')}: {len(data['ads'])}\n"
        f"{style('Userbot')}: {'Logged In' if data.get('session_str') else 'Not Logged'}\n"
        f"{style('DM Bot')}: {data.get('dm_bot')}\n"
        f"{style('DM Text')}: {data.get('dm_text')}\n"
        f"{style('Amount')}: ₹{data.get('amount')}"
    )
    await q.edit_message_text(txt, reply_markup=main_kb())

# ================== CONTACT HANDLER ==================
async def handle_contact(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    state = login_state.get(uid)
    if not state or state.get("step") != "contact":
        return
    contact = update.message.contact
    if not contact:
        return
    phone = contact.phone_number
    if not phone.startswith("+"):
        phone = "+" + phone

    state["phone"] = phone
    state["step"] = "otp"

    await update.message.reply_text(style("Sending OTP..."), reply_markup=ReplyKeyboardRemove())

    try:
        client = TelegramClient(StringSession(), data["api_id"], data["api_hash"])
        await client.connect()
        await client.send_code_request(phone)
        state["client"] = client
        await update.message.reply_text(style("OTP sent to your Telegram app. Please send the OTP code:"))
    except Exception as e:
        await update.message.reply_text(style(f"Error: {e}"))
        login_state.pop(uid, None)

# ================== TEXT / OTP HANDLER ==================
async def handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    text = (update.message.text or "").strip()

    state = login_state.get(uid)
    if state:
        step = state.get("step")
        if step == "otp":
            client = state.get("client")
            phone = state.get("phone")
            try:
                await client.sign_in(phone, text)
                session_str = client.session.save()
                data["session_str"] = session_str
                save_data(data)
                login_state.pop(uid, None)
                await update.message.reply_text(style("Userbot logged in successfully!\nSession saved."))
                await start_userbot_client()
            except SessionPasswordNeededError:
                state["step"] = "2fa"
                await update.message.reply_text(style("2FA password required. Please send your password:"))
            except Exception as e:
                await update.message.reply_text(style(f"OTP failed: {e}"))
            return
        elif step == "2fa":
            client = state.get("client")
            try:
                await client.sign_in(password=text)
                session_str = client.session.save()
                data["session_str"] = session_str
                save_data(data)
                login_state.pop(uid, None)
                await update.message.reply_text(style("Userbot logged in with 2FA! Session saved."))
                await start_userbot_client()
            except Exception as e:
                await update.message.reply_text(style(f"2FA failed: {e}"))
            return

    bstate = bot_input_state.get(uid)
    if bstate == "ad_add":
        if text:
            data["ads"].append(text)
            save_data(data)
            bot_input_state.pop(uid, None)
            await update.message.reply_text(
                style(f"Ad added! Total ads: {len(data['ads'])}"),
                reply_markup=main_kb()
            )
        return

    elif bstate == "set_dm":
        if "|" not in text:
            await update.message.reply_text(style("Format galat hai. Use: bot_username | text"))
            return
        bot, dm_text = [x.strip() for x in text.split("|", 1)]
        data["dm_bot"] = bot
        data["dm_text"] = dm_text
        save_data(data)
        bot_input_state.pop(uid, None)
        await update.message.reply_text(style("DM bot and text saved."), reply_markup=main_kb())
        return

    elif bstate == "set_quota":
        data["quota_text"] = text
        save_data(data)
        bot_input_state.pop(uid, None)
        await update.message.reply_text(style("Quota text saved."), reply_markup=main_kb())
        return

    elif bstate == "set_amount":
        if text.isdigit():
            data["amount"] = text
            save_data(data)
            bot_input_state.pop(uid, None)
            await update.message.reply_text(style(f"Amount set to ₹{text}"), reply_markup=main_kb())
        else:
            await update.message.reply_text(style("Valid number daal."))
        return

    elif bstate == "set_after":
        data["after_payment_text"] = text
        save_data(data)
        bot_input_state.pop(uid, None)
        await update.message.reply_text(style("After payment text saved."), reply_markup=main_kb())
        return

    if update.message.chat.type == "private":
        low = text.lower()
        if "dm" in low:
            bot = data.get("dm_bot", "")
            dm_text = data.get("dm_text", "")
            await update.message.reply_text(style(f"{dm_text}\n\n{bot}"))
        else:
            await update.message.reply_text(style(data.get("quota_text", "Quota full.")))

# ================== USERBOT START & EVENTS ==================
async def start_userbot_client():
    global userbot_client
    if not data.get("session_str"):
        return
    try:
        if userbot_client:
            await userbot_client.disconnect()
        userbot_client = TelegramClient(
            StringSession(data["session_str"]),
            data["api_id"], data["api_hash"]
        )
        await userbot_client.connect()
        if await userbot_client.is_user_authorized():

            @userbot_client.on(events.NewMessage(incoming=True))
            async def handler(event):
                sender = await event.get_sender()
                if not sender:
                    return

                # Group Reply Detection
                if event.is_group:
                    if event.message.is_reply:
                        try:
                            replied_msg = await event.get_reply_message()
                            if replied_msg and replied_msg.out:
                                msg_text = (event.message.message or "").lower()

                                try:
                                    await app.bot.send_message(
                                        chat_id=data["owner_id"],
                                        text=style(f"New reply on Ad:\nUser: @{sender.username or sender.id}\nText: {event.message.message}")
                                    )
                                except: pass

                                if "dm" in msg_text:
                                    await event.reply(
                                        "Bhai me ek AI agent hu, ye ads run kr ra hu. DM aap kro, me aapko add to contact kr rha hu."
                                    )
                                    try:
                                        await userbot_client(AddContactRequest(
                                            id=sender.id,
                                            first_name=sender.first_name or "User",
                                            last_name=sender.last_name or "",
                                            phone="",
                                            add_phone_privacy_exception=False
                                        ))
                                        if sender.id not in data["contacts"]:
                                            data["contacts"].append(sender.id)
                                            save_data(data)
                                    except Exception as e:
                                        logger.error(f"Add contact error: {e}")
                        except Exception as e:
                            logger.error(f"Reply detect error: {e}")
                    return

                # Private DM
                elif event.is_private:
                    if sender.bot:
                        return

                    if awaiting_yes.get(sender.id):
                        msg_low = (event.message.message or "").strip().lower()
                        if msg_low in ["yes", "y", "haan", "ha", "ok"]:
                            awaiting_yes.pop(sender.id, None)

                            amount_str = data.get("amount", "140")
                            order_id = create_order(int(amount_str))
                            if not order_id:
                                await userbot_client.send_message(
                                    sender.id,
                                    style("Order create nahi hua, try again.")
                                )
                                return

                            qr_bio = generate_upi_qr(UPI_ID, amount_str)
                            await userbot_client.send_file(
                                sender.id,
                                qr_bio,
                                caption=style(f"Order ID: {order_id}\nPayment will verify automatically, waiting for payment...")
                            )
                            data["stats"]["qr_generated"] += 1
                            save_data(data)

                            task = asyncio.create_task(
                                payment_check_loop(sender.id, order_id)
                            )
                            active_payment_checks[sender.id] = task
                            return

                    dm_text = data.get("dm_text", "Hello!")
                    dm_bot = data.get("dm_bot", "")
                    await event.reply(style(f"{dm_text}\n\n{dm_bot}"))
                    awaiting_yes[sender.id] = True

                    try:
                        await app.bot.send_message(
                            chat_id=data["owner_id"],
                            text=style(f"New DM from @{sender.username or sender.id}:\n{event.message.message}")
                        )
                    except: pass
        else:
            logger.warning("Userbot session invalid.")
    except Exception as e:
        logger.error(f"Userbot connect error: {e}")

# ================== PAYMENT CHECK LOOP ==================
async def payment_check_loop(user_id: int, order_id: str):
    for _ in range(300):
        await asyncio.sleep(2)
        try:
            paid = await check_payment_status(order_id)
            if paid:
                data["stats"]["successful_payments"] += 1
                try:
                    data["stats"]["total_received"] += int(data.get("amount", 0))
                except: pass
                save_data(data)

                try:
                    await userbot_client.send_message(
                        user_id,
                        style("Payment received! Quota me check karo.\n\n" + data.get("after_payment_text", "Enjoy methods!"))
                    )
                except: pass

                try:
                    await app.bot.send_message(
                        chat_id=data["owner_id"],
                        text=style(f"Payment Received!\nUser ID: {user_id}\nOrder ID: {order_id}\nAmount: ₹{data.get('amount')}\nTotal Successful: {data['stats']['successful_payments']}")
                    )
                except: pass
                return
        except Exception as e:
            logger.error(f"Payment loop error: {e}")

# ================== AD LOOP ==================
async def ad_loop():
    global userbot_client
    while data.get("running"):
        try:
            if not userbot_client:
                await start_userbot_client()
            if not userbot_client:
                data["running"] = False
                save_data(data)
                return

            dialogs = await userbot_client.get_dialogs()
            groups = [d for d in dialogs if d.is_group]

            for ad_text in data["ads"]:
                for g in groups:
                    if not data.get("running"):
                        return
                    try:
                        await userbot_client.send_message(g.id, ad_text)
                        await asyncio.sleep(3)
                    except Exception as e:
                        logger.error(f"Send error: {e}")
                        await asyncio.sleep(3)

            await asyncio.sleep(3)
        except Exception as e:
            logger.error(f"Loop error: {e}")
            await asyncio.sleep(5)

# ================== MAIN ==================
app = None

def main():
    global app
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(ub_login_cb, pattern="^ub_login$"))
    app.add_handler(CallbackQueryHandler(ad_add_cb, pattern="^ad_add$"))
    app.add_handler(CallbackQueryHandler(ad_view_cb, pattern="^ad_view$"))
    app.add_handler(CallbackQueryHandler(ad_run_cb, pattern="^ad_run$"))
    app.add_handler(CallbackQueryHandler(ad_stop_cb, pattern="^ad_stop$"))
    app.add_handler(CallbackQueryHandler(set_dm_cb, pattern="^set_dm$"))
    app.add_handler(CallbackQueryHandler(set_quota_cb, pattern="^set_quota$"))
    app.add_handler(CallbackQueryHandler(set_amount_cb, pattern="^set_amount$"))
    app.add_handler(CallbackQueryHandler(set_after_cb, pattern="^set_after$"))
    app.add_handler(CallbackQueryHandler(stats_cb, pattern="^stats$"))
    app.add_handler(CallbackQueryHandler(status_cb, pattern="^status$"))

    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    app.run_polling()

if __name__ == "__main__":
    main()
