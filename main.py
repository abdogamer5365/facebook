import asyncio
import base64
import logging
import os
import re
import tempfile
import uuid

import yt_dlp
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("bot")

# ---------------------------------------------------------------- الإعدادات
TOKEN = os.environ["BOT_TOKEN"]  # من BotFather (بتحطه في Railway Variables)

# IDs المسموح لها تستخدم البوت، مفصولة بفاصلة. لو فاضية البوت يبقى مفتوح للكل.
ALLOWED = {
    int(x)
    for x in os.environ.get("ALLOWED_IDS", "").replace(" ", "").split(",")
    if x
}

MAX_MB = 50  # حد تيليجرام لرفع الملفات عن طريق البوتات
MAX_BYTES = MAX_MB * 1024 * 1024

# Cookies اختيارية (لتجاوز طلب "Sign in to confirm you're not a bot" في يوتيوب)
COOKIES_PATH = None
if os.environ.get("COOKIES_B64"):
    COOKIES_PATH = os.path.join(tempfile.gettempdir(), "cookies.txt")
    with open(COOKIES_PATH, "wb") as f:
        f.write(base64.b64decode(os.environ["COOKIES_B64"]))
    log.info("Cookies loaded")

SUPPORTED = re.compile(
    r"https?://(?:[\w-]+\.)*(?:facebook\.com|fb\.watch|fb\.com|youtube\.com|youtu\.be|instagram\.com|instagr\.am)/\S+",
    re.I,
)


# ---------------------------------------------------------------- التحميل
def download(url: str, out_dir: str, choice: str):
    opts = {
        "outtmpl": f"{out_dir}/%(id)s.%(ext)s",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_BYTES,
    }
    if COOKIES_PATH:
        opts["cookiefile"] = COOKIES_PATH

    if choice == "audio":
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ]
    else:
        h = int(choice)
        opts["format"] = (
            f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]"
            f"/b[height<={h}][ext=mp4]"
            f"/bv*[height<={h}]+ba"
            f"/b[height<={h}]/b"
        )
        opts["merge_output_format"] = "mp4"

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)

    files = [
        os.path.join(out_dir, f)
        for f in os.listdir(out_dir)
        if not f.endswith((".part", ".ytdl"))
    ]
    path = max(files, key=os.path.getsize) if files else None
    return path, info


# ---------------------------------------------------------------- الصلاحيات
def is_allowed(update: Update) -> bool:
    if not ALLOWED:
        return True
    user = update.effective_user
    return bool(user and user.id in ALLOWED)


# ---------------------------------------------------------------- الأوامر
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        await update.message.reply_text("🚫 البوت ده خاص.")
        return
    await update.message.reply_text(
        "أهلاً 👋\nابعتلي رابط فيديو من يوتيوب أو فيسبوك أو إنستجرام وهسيبك تختار الجودة."
    )


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"الـ ID بتاعك: {update.effective_user.id}")


async def on_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        await update.message.reply_text("🚫 البوت ده خاص.")
        return

    m = SUPPORTED.search(update.message.text or "")
    if not m:
        await update.message.reply_text("ابعتلي رابط يوتيوب أو فيسبوك أو إنستجرام صحيح.")
        return

    key = uuid.uuid4().hex[:8]
    links = context.user_data.setdefault("links", {})
    links[key] = m.group(0)
    while len(links) > 20:  # نحتفظ بآخر 20 رابط بس
        links.pop(next(iter(links)))

    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("360p", callback_data=f"360|{key}"),
                InlineKeyboardButton("480p", callback_data=f"480|{key}"),
            ],
            [
                InlineKeyboardButton("720p", callback_data=f"720|{key}"),
                InlineKeyboardButton("1080p", callback_data=f"1080|{key}"),
            ],
            [InlineKeyboardButton("🎵 صوت فقط (MP3)", callback_data=f"audio|{key}")],
        ]
    )
    await update.message.reply_text("اختار الجودة:", reply_markup=kb)


async def on_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not is_allowed(update):
        return

    choice, key = q.data.split("|", 1)
    url = context.user_data.get("links", {}).get(key)
    if not url:
        await q.edit_message_text("الرابط انتهت صلاحيته، ابعته تاني.")
        return

    await q.edit_message_text("⏳ جاري التحميل...")
    chat_id = q.message.chat_id

    with tempfile.TemporaryDirectory() as tmp:
        try:
            path, info = await asyncio.to_thread(download, url, tmp, choice)

            if not path or os.path.getsize(path) > MAX_BYTES:
                await q.edit_message_text(
                    f"❌ الملف أكبر من {MAX_MB}MB. جرب جودة أقل أو صوت فقط."
                )
                return

            await q.edit_message_text("📤 جاري الرفع...")
            title = (info.get("title") or "")[:200]
            duration = int(info.get("duration") or 0) or None

            with open(path, "rb") as f:
                if choice == "audio":
                    await context.bot.send_audio(
                        chat_id,
                        f,
                        title=title,
                        duration=duration,
                        read_timeout=180,
                        write_timeout=180,
                    )
                else:
                    await context.bot.send_video(
                        chat_id,
                        f,
                        caption=title,
                        duration=duration,
                        width=info.get("width"),
                        height=info.get("height"),
                        supports_streaming=True,
                        read_timeout=180,
                        write_timeout=180,
                    )
            await q.message.delete()

        except yt_dlp.utils.DownloadError as e:
            log.warning("download error: %s", e)
            msg = str(e)
            if "[Instagram" in msg and ("login" in msg.lower() or "cookies" in msg):
                text = "❌ إنستجرام طالب تسجيل دخول. ضيف COOKIES_B64 في إعدادات Railway."
            elif "Sign in" in msg or "bot" in msg.lower():
                text = "❌ يوتيوب طالب تسجيل دخول. ضيف COOKIES_B64 في إعدادات Railway."
            else:
                text = "❌ معرفتش أنزل الفيديو. ممكن يكون خاص أو الرابط غلط."
            await q.edit_message_text(text)
        except Exception:
            log.exception("unexpected error")
            await q.edit_message_text("❌ حصل خطأ غير متوقع، جرب تاني.")


# ---------------------------------------------------------------- التشغيل
def main():
    app = ApplicationBuilder().token(TOKEN).concurrent_updates(True).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CallbackQueryHandler(on_choice, pattern=r"^(360|480|720|1080|audio)\|"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_link))
    if not ALLOWED:
        log.warning("ALLOWED_IDS is empty: the bot is open to everyone!")
    log.info("Bot started")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
