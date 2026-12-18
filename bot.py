import os, json, asyncio, logging, re, time
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (ApplicationBuilder, CommandHandler, CallbackQueryHandler,
                          MessageHandler, ContextTypes, filters)
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import FloodWaitError

# ================== CONFIG (Host ke Environment tab se) ==================
BOT_TOKEN = os.environ["9258593268:AAH3KRCuCHyvpMtfui7uqb9Y6AyMmqxhdRM"]
API_ID = int(os.environ["38746329"])
API_HASH = os.environ["dc6d3dd0de462ed07952a64c3253c437"]
SESSION_STRING = os.environ["1BVtsOJ8Bu6DOLogSdAwI75cu3VQ6wKKjOrEb-o01mkBbedb-GXgWaBzrP4d-c9V6aFnL3fxlxDhuPjRQuTACYYJgG_LIU-RQr_4v-D_TgGp9hwFSpODWM6WjBWgdDtNwXUIoFmkz92n_wPjviIFiPDS4jfMLAd0MHsEVVlkazeDUjcgGYqJavr7734jtaHn-8UsJ5WBJPSbKVLc9vYk3DlqhuuIo_2mnbRfhbWPvU1BwXgfBAax7uGDpYbeqnlaEeU6zq2Zo3lPajIetHC3JBKDop5a1rbkmMbI5mb4dX5p9Ya9wozdhl6sPM_WE_57a_h1XlfPvljzWru_ae6L0ze0XJYiujLo="]

DATA_FILE = "userbot_data.json"
MIN_GROUP_DELAY = 3          # 3 sec gap (risk: account flood-limit ho sakta hai)
CYCLE_PAUSE = 600            # sab groups ke baad 10 min rest
GROUP_REPLY_COOLDOWN = 300   # ek user ko ek group me 5 min me ek reply

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ads")

# ================== FONT STYLE ==================
FONT = {}
for i, c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    FONT[c] = chr(0x1D622 + i)
    FONT[c.upper()] = chr(0x1D608 + i)
for i, d in enumerate("0123456789"):
    FONT[d] = chr(0x1D7EC + i)

def style(text: str) -> str:
    return "".join(FONT.get(c, c) for c in text)

def style_text(text: str) -> str:
    out = []
    for line in text.split("\n"):
        if "http" in line or "@" in line:
            out.append(line)
        else:
            out.append(style(line))
    return "\n".join(out)

# ================== DATA ==================
def load():
    d = {
        "owner_id": None,
        "dm_text": "Hello! Ye bot se milne ke liye DM kiya hai.",
        "quota_text": "Quota full hai. Thodi der baad try karo.",
        "bot_username": "@YourBot",
        "ad_text": "",
        "group_delay": 3,
        "group_reply": "Bro main ek AI agent hu. Agar aapko ye chahiye to mujhe DM karo.",
        "ads_running": False,
        "replied": {},
    }
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE) as f:
            d.update(json.load(f))
    return d

def save():
    with open(DATA_FILE, "w") as f:
        json.dump(data, f)

data = load()
userbot = None
ad_task = None
pending = {}
group_cooldown = {}

def is_owner(uid):
    return data["owner_id"] is not None and uid == data["owner_id"]

# ================== USERBOT: PRIVATE DM (ek user ko ek baar) ==================
async def on_private(event):
    sender = await event.get_sender()
    if sender is None or getattr(sender, "bot", False):
        return

    text = (event.raw_text or "").lower()
    kind = "dm" if re.search(r"\bdm\b", text) else "quota"

    key = str(sender.id)
    sent = data["replied"].setdefault(key, [])
    if kind in sent:
        return
    sent.append(kind)
    save()

    body = data["dm_text"] if kind == "dm" else data["quota_text"]
    msg = style_text(body) + "\n\n" + style("Buy from this bot ") + data["bot_username"]
    await event.reply(msg)

# ================== USERBOT: GROUP REPLY (sirf aapke message ke reply par) ==================
async def on_group(event):
    if not event.is_reply:
        return
    replied = await event.get_reply_message()
    if replied is None or not replied.out:
        return

    sender = await event.get_sender()
    if sender is None or getattr(sender, "bot", False):
        return

    key = (event.chat_id, sender.id)
    now = time.time()
    if now - group_cooldown.get(key, 0) < GROUP_REPLY_COOLDOWN:
        return
    group_cooldown[key] = now

    await event.reply(style_text(data["group_reply"]))

# ================== USERBOT: GROUP ADS ==================
async def ads_loop():
    global ad_task
    try:
        while data["ads_running"] and data["ad_text"]:
            groups = []
            async for d in userbot.iter_dialogs():
                if d.is_group:
                    groups.append(d.id)
            log.info("Groups mile: %d", len(groups))

            for gid in groups:
                if not data["ads_running"]:
                    return
                try:
                    await userbot.send_message(gid, style_text(data["ad_text"]))
                except FloodWaitError as e:
                    log.warning("FloodWait %s sec", e.seconds)
                    await asyncio.sleep(e.seconds)
                except Exception as e:
                    log.warning("Group %s me send fail: %s", gid, e)
                await asyncio.sleep(max(MIN_GROUP_DELAY, int(data["group_delay"])))

            await asyncio.sleep(CYCLE_PAUSE)
    finally:
        ad_task = None

def start_ads():
    global ad_task
    data["ads_running"] = True
    save()
    if ad_task is None or ad_task.done():
        ad_task = asyncio.create_task(ads_loop())

def stop_ads():
    data["ads_running"] = False
    save()

# ================== POST INIT: userbot start ==================
async def post_init(application):
    global userbot
    userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)
    await userbot.connect()
    if not await userbot.is_user_authorized():
        log.error("SESSION_STRING galat hai. Naya session banao.")
        return
    userbot.add_event_handler(on_private,
                              events.NewMessage(incoming=True, func=lambda e: e.is_private))
    userbot.add_event_handler(on_group,
                              events.NewMessage(incoming=True, func=lambda e: e.is_group))
    log.info("Userbot ready")
    if data["ads_running"]:
        start_ads()

# ================== OWNER PANEL (bot) ==================
def owner_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🤖 " + style("Add Bot Username"), callback_data="own_bot")],
        [InlineKeyboardButton("✉️ " + style("Set DM Text"), callback_data="own_dm")],
        [InlineKeyboardButton("📊 " + style("Set Quota Text"), callback_data="own_quota")],
        [InlineKeyboardButton("💬 " + style("Set Group Reply"), callback_data="own_greply")],
        [InlineKeyboardButton("📢 " + style("Set Group Ad Text"), callback_data="own_ad")],
        [InlineKeyboardButton("⏱ " + style("Set Group Delay"), callback_data="own_delay")],
        [InlineKeyboardButton("▶️ " + style("Start Ads"), callback_data="own_start"),
         InlineKeyboardButton("⏹ " + style("Stop Ads"), callback_data="own_stop")],
        [InlineKeyboardButton("👀 " + style("Show Settings"), callback_data="own_show")],
    ])

async def start_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if data["owner_id"] is None:
        data["owner_id"] = update.effective_user.id
        save()
    await update.message.reply_text(style("Welcome. Owner panel: /owner"))

async def owner_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update.effective_user.id):
        await update.message.reply_text("Sirf owner ye panel use kar sakta hai.")
        return
    await update.message.reply_text(style("👑 Owner Panel"), reply_markup=owner_kb())

PROMPTS = {
    "own_bot": ("bot", "Bot username bhejo (example: @MyBot)"),
    "own_dm": ("dm_text", "DM text bhejo (ye user ko pehli baar DM karne par jayega)"),
    "own_quota": ("quota_text", "Quota text bhejo"),
    "own_greply": ("group_reply", "Group reply text bhejo (jab koi aapke message pe reply kare)"),
    "own_ad": ("ad_text", "Group ad text bhejo"),
    "own_delay": ("group_delay", f"Group ke beech gap seconds me bhejo (minimum {MIN_GROUP_DELAY})"),
}

async def owner_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    if not is_owner(uid):
        return

    if q.data in PROMPTS:
        pending[uid] = PROMPTS[q.data][0]
        await q.message.reply_text(PROMPTS[q.data][1])

    elif q.data == "own_start":
        if not data["ad_text"]:
            await q.message.reply_text("Pehle Group Ad Text set karo.")
        elif userbot is None:
            await q.message.reply_text("Userbot ready nahi hai. Logs check karo.")
        else:
            start_ads()
            await q.message.reply_text("Ads start ho gaye.")

    elif q.data == "own_stop":
        stop_ads()
        await q.message.reply_text("Ads band ho gaye.")

    elif q.data == "own_show":
        await q.message.reply_text(
            f"Bot username: {data['bot_username']}\n"
            f"DM text: {data['dm_text']}\n"
            f"Quota text: {data['quota_text']}\n"
            f"Group reply: {data['group_reply']}\n"
            f"Group ad: {data['ad_text'][:100] or '(none)'}\n"
            f"Group delay: {data['group_delay']} sec\n"
            f"Ads running: {data['ads_running']}\n"
            f"Users replied: {len(data['replied'])}")

async def text_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid not in pending:
        return
    key = pending.pop(uid)
    text = (update.message.text or "").strip()

    if key == "group_delay":
        if not text.isdigit():
            await update.message.reply_text("Sirf number bhejo (seconds).")
            return
        data["group_delay"] = max(MIN_GROUP_DELAY, int(text))
        msg = f"Group delay set: {data['group_delay']} sec"
    elif key == "bot":
        data["bot_username"] = text if text.startswith("@") else "@" + text
        msg = f"Bot username set: {data['bot_username']}"
    else:
        data[key] = text
        msg = "Saved ✅"

    save()
    await update.message.reply_text(msg)

# ================== MAIN ==================
app = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init).build()
app.add_handler(CommandHandler("start", start_cmd))
app.add_handler(CommandHandler("owner", owner_cmd))
app.add_handler(CallbackQueryHandler(owner_cb, pattern="^own_"))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, text_handler))
app.run_polling(drop_pending_updates=True)
