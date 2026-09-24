import asyncio
import logging
import os
import re
import tempfile

import yt_dlp
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(level=logging.INFO)

TOKEN = "8693079747:AAHRTgzvt4VvZiCHlFEcauaSXoHMSlf9SgI"
MAX_MB = 50  # حد تيليجرام لرفع الملفات عن طريق البوتات

FB_RE = re.compile(
    r"https?://(?:www\.|m\.|web\.|mbasic\.)?(?:facebook\.com|fb\.watch|fb\.com)/\S+",
    re.I,
)


def download(url: str, out_dir: str):
    opts = {
        "outtmpl": f"{out_dir}/%(id)s.%(ext)s",
        # أفضل ملف mp4 جاهز (فيه صوت وصورة) وحجمه أقل من الحد
        "format": f"b[ext=mp4][filesize<{MAX_MB}M]/b[ext=mp4][filesize_approx<{MAX_MB}M]/b[ext=mp4]/b",
        "max_filesize": MAX_MB * 1024 * 1024,
        "noplaylist": True,
        "quiet": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info), info.get("title") or ""


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("أهلاً 👋 ابعتلي رابط فيديو فيسبوك وأنا أنزلهولك.")


async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    match = FB_RE.search(update.message.text or "")
    if not match:
        await update.message.reply_text("ابعتلي رابط فيديو فيسبوك صحيح.")
        return

    status = await update.message.reply_text("⏳ جاري التحميل...")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            path, title = await asyncio.to_thread(download, match.group(0), tmp)

            if not os.path.exists(path) or os.path.getsize(path) > MAX_MB * 1024 * 1024:
                await status.edit_text(f"❌ الفيديو أكبر من {MAX_MB}MB ومقدرش أبعته.")
                return

            await status.edit_text("📤 جاري الرفع...")
            with open(path, "rb") as f:
                await update.message.reply_video(
                    f,
                    caption=title[:200],
                    supports_streaming=True,
                    read_timeout=180,
                    write_timeout=180,
                )
            await status.delete()
        except yt_dlp.utils.DownloadError:
            await status.edit_text(
                "❌ معرفتش أنزل الفيديو. ممكن يكون خاص (Private) أو الرابط غلط."
            )
        except Exception:
            logging.exception("unexpected error")
            await status.edit_text("❌ حصل خطأ غير متوقع، جرب تاني.")


def main():
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle))
    app.run_polling()


if __name__ == "__main__":
    main()
