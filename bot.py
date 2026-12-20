import os, json, asyncio, logging, re, time
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (ApplicationBuilder, CommandHandler, CallbackQueryHandler,
                          MessageHandler, ContextTypes, filters)
from telethon import TelegramClient, events
from telethon.sessions import StringSession
from telethon.errors import FloodWaitError

# ================== CONFIG (Hardcoded) ==================
BOT_TOKEN = "9007769996:AAFZ4Z2idKJnVmh_LUrahcmZZFl_N85ORfs"
API_ID = 38746329
API_HASH = "dc6d3dd0de462ed07952a64c3253c437"
SESSION_STRING = "1BVtsOKABu5wPtguhcpbnI-1eAr6wv8OrAyYFMjQ5dlZ3Ib9GRVN8KB0q4sIpLyg6_PLusDWbzyMPXXDUAN5bGxBAAutLnQ_oXiKtNm-ntb_2eZ-qVotbp_Q4N6b-roXElqxnmMynadzmDL2eLR9_5xBbIU0cCbGF-_VAO0fyjM7olCdyQDFtF0ROKKT8o7ueGSP4qFayCKvTE_T-bsdWbv50BdYSdpxPPThjyxxurr6lw7C6nLab_NdiIIS7AW1Gfs7i9AZ3TTgBEA9AX4kDxrJI2sxweWFB7b9ZWNyrB1_v1lxE0RGgWKtR5YEQgBBq6oaa-VDIqXgNLZdKtXCQ2Pa_0H3nis4="

DATA_FILE = "userbot_data.json"
MIN_GROUP_DELAY = 3          # har group ke beech gap (sec)
INBOX_LIMIT = 200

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
        "group_replied": {},
        "inbox": [],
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
app = None

def is_owner(uid):
    return data["owner_id"] is not None and uid == data["owner_id"]

# ================== OWNER NOTIFY ==================
async def notify(text: str):
    log.info(text)
    if data["owner_id"] and app is not None:
        try:
            await app.bot.send_message(data["owner_id"], text[:3900])
        except Exception as e:
            log.warning("Owner ko notify nahi ho paya: %s", e)

# ================== INBOX ==================
def now_str():
    return time.strftime("%d-%m-%Y %H:%M:%S")

async def add_inbox(kind, sender, chat_title, text):
    last = getattr(sender, "last_name", None) or ""
    name = ((sender.first_name or "") + (" " + last if last else "")).strip()
    entry = {
        "time": now_str(),
        "kind": kind,
        "chat": chat_title or "Private",
        "name": name,
        "username": sender.username or "",
        "user_id": sender.id,
        "text": (text or "")[:200],
    }
    data["inbox"].append(entry)
    data["inbox"] = data["inbox"][-INBOX_LIMIT:]
    save()

    uname = f"@{entry['username']}" if entry["username"] else "no username"
    await notify(f"📥 {entry['kind']}\n"
                 f"Chat: {entry['chat']}\n"
                 f"User: {entry['name']} ({uname})\n"
                 f"ID: {entry['user_id']}\n"
                 f"Message: {entry['text']}\n"
                 f"Time: {entry['time']}")

async def chat_title_of(event):
    if event.is_private:
        return "Private"
    try:
        chat = await event.get_chat()
        return getattr(chat, "title", "") or "Group"
    except Exception:
        return "Group"

# ================== USERBOT: PRIVATE DM ==================
async def on_private(event):
    sender = await event.get_sender()
    if sender is None or getattr(sender, "bot", False):
        return

    await add_inbox("DM", sender, "Private", event.raw_text)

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

# ================== USERBOT: GROUP TAG + REPLY ==================
async def on_group(event):
    sender = await event.get_sender()
    if sender is None or getattr(sender, "bot", False):
        return

    is_tag = bool(getattr(event.message, "mentioned", False))

    is_reply_to_me = False
    if event.is_reply:
        replied = await event.get_reply_message()
        is_reply_to_me = bool(replied and replied.out)

    if not (is_tag or is_reply_to_me):
        return

    title = await chat_title_of(event)
    kind = "REPLY" if is_reply_to_me else "TAG"
    await add_inbox(kind, sender, title, event.raw_text)

    if not is_reply_to_me:
        return

    key = f"{event.chat_id}:{sender.id}"
    if key in data["group_replied"]:
        return
    data["group_replied"][key] = time.time()
    save()
    await event.reply(style_text(data["group_reply"]))

# ================== USERBOT: GROUP ADS (poora text ek message me) ==================
async def get_groups():
    groups = []
    async for d in userbot.iter_dialogs():
        if d.is_group:
            groups.append(d.id)
    return groups

async def ads_loop():
    global ad_task
    try:
        while data["ads_running"]:
            text = data["ad_text"].strip()
            if not text:
                await notify("Ad text khali hai, ads ruk gaye.")
                data["ads_running"] = False
                save()
                break

            groups = await get_groups()
            log.info("Groups mile: %d", len(groups))

            if not groups:
                await notify("Koi group nahi mila. 60 sec baad dobara check karunga.")
                await asyncio.sleep(60)
                continue

            errors = 0
            for gid in groups:
                if not data["ads_running"]:
                    return
                try:
                    await userbot.send_message(gid, style_text(text))
                except FloodWaitError as e:
                    await notify(f"FloodWait: {e.seconds} sec wait karunga.")
                    await asyncio.sleep(e.seconds)
                except Exception as e:
                    errors += 1
                    if errors <= 3:
                        await notify(f"Group {gid} me send fail: {type(e).__name__}: {e}")
                await asyncio.sleep(max(MIN_GROUP_DELAY, int(data["group_delay"])))
    except Exception as e:
        await notify(f"Ads loop error: {type(e).__name__}: {e}")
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

# ================== POST INIT ==================
async def post_init(application):
    global userbot, app
    app = application
    userbot = TelegramClient(StringSession(SESSION_STRING), API_ID, API_HASH)
    await userbot.connect()
    if not await userbot.is_user_authorized():
        log.error("SESSION_STRING galat hai. Naya session banao.")
        await notify("⚠️ Userbot login nahi hai. SESSION_STRING galat ya expire ho gaya hai.")
        return
    userbot.add_event_handler(on_private,
                              events.NewMessage(incoming=True, func=lambda e: e.is_private))
    userbot.add_event_handler(on_group,
                              events.NewMessage(incoming=True, func=lambda e: e.is_group))
    log.info("Userbot ready")
    if data["ads_running"]:
        start_ads()

# ================== OWNER PANEL ==================
def owner_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📥 " + style("Inbox"), callback_data="own_inbox")],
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

def inbox_text(limit=20):
    items = data["inbox"][-limit:]
    if not items:
        return "Abhi tak koi message nahi aaya."
    lines = []
    for e in reversed(items):
        uname = f"@{e['username']}" if e["username"] else "no username"
        lines.append(f"{e['time']} | {e['kind']} | {e['chat']}\n"
                     f"{e['name']} ({uname}) ID {e['user_id']}\n"
                     f"{e['text']}")
    return "📥 Last messages\n\n" + "\n\n".join(lines)

PROMPTS = {
    "own_bot": ("bot", "Bot username bhejo (example: @MyBot)"),
    "own_dm": ("dm_text", "DM text bhejo (ye user ko pehli baar DM karne par jayega)"),
    "own_quota": ("quota_text", "Quota text bhejo"),
    "own_greply": ("group_reply", "Group reply text bhejo (jab koi aapke message pe reply kare)"),
    "own_ad": ("ad_text", "Group ad ka poora text bhejo. Ye ek hi message ban kar har group me jayega."),
    "own_delay": ("group_delay", f"Groups ke beech gap seconds me bhejo (minimum {MIN_GROUP_DELAY})"),
}

async def owner_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    if not is_owner(uid):
        return

    if q.data == "own_inbox":
        await q.message.reply_text(inbox_text()[:3800])

    elif q.data in PROMPTS:
        pending[uid] = PROMPTS[q.data][0]
        await q.message.reply_text(PROMPTS[q.data][1])

    elif q.data == "own_start":
        if not data["ad_text"].strip():
            await q.message.reply_text("Pehle Group Ad Text set karo.")
        elif userbot is None or not await userbot.is_user_authorized():
            await q.message.reply_text("Userbot login nahi hai. SESSION_STRING check karo.")
        else:
            groups = await get_groups()
            await q.message.reply_text(f"Groups mile: {len(groups)}\nAds start ho rahe hain.")
            start_ads()

    elif q.data == "own_stop":
        stop_ads()
        await q.message.reply_text("Ads band ho gaye.")

    elif q.data == "own_show":
        await q.message.reply_text(
            f"Bot username: {data['bot_username']}\n"
            f"DM text: {data['dm_text']}\n"
            f"Quota text: {data['quota_text']}\n"
            f"Group reply: {data['group_reply']}\n"
            f"Ad text length: {len(data['ad_text'])} characters\n"
            f"Group delay: {data['group_delay']} sec\n"
            f"Ads running: {data['ads_running']}\n"
            f"Users replied: {len(data['replied'])}\n"
            f"Inbox messages: {len(data['inbox'])}")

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
    elif key == "ad_text":
        if len(text) > 4000:
            await update.message.reply_text("Ad text 4000 characters se zyada hai. Chhota karke bhejo.")
            return
        data["ad_text"] = text
        msg = "Ad text saved ✅ (ek message ban kar jayega)"
    else:
        data[key] = text
        msg = "Saved ✅"

    save()
    await update.message.reply_text(msg)

# ================== MAIN ==================
app_bot = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init).build()
app_bot.add_handler(CommandHandler("start", start_cmd))
app_bot.add_handler(CommandHandler("owner", owner_cmd))
app_bot.add_handler(CallbackQueryHandler(owner_cb, pattern="^own_"))
app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, text_handler))
app_bot.run_polling(drop_pending_updates=True)
