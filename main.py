import os
import logging
from flask import Flask
from threading import Thread
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, CallbackQueryHandler, ContextTypes
from supabase import create_client, Client
from dotenv import load_dotenv

# Load variables from .env file
load_dotenv()

# 1. SETUP LOGGING (Untuk tengok error kalau ada)
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# 2. KOD KEEP ALIVE (Supaya Replit tak tutup bot)
app_flask = Flask('')
@app_flask.route('/')
def home():
    return "Bot is alive and running!"

def run_flask():
    app_flask.run(host='0.0.0.0', port=8080)

def keep_alive():
    t = Thread(target=run_flask)
    t.daemon = True
    t.start()

# 3. AMBIL MAKLUMAT DARI SECRETS REPLIT
TOKEN = os.environ.get('TOKEN')
ADMIN_ID = os.environ.get('ADMIN_ID')
SUPABASE_URL = os.environ.get('SUPABASE_URL')
SUPABASE_KEY = os.environ.get('SUPABASE_KEY')

# Pastikan ADMIN_ID ditukar kepada integer
if ADMIN_ID:
    ADMIN_ID = int(ADMIN_ID)

# Sambungkan ke Supabase
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# --- FUNGSI BOT ---

# Mula (Bila user datang dari App dengan link ?start=MATRIK)
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args # Tangkap matrik dari link (cth: /start 2024001)
    
    if args:
        matrik_id = args[0]
        context.user_data['matrik'] = matrik_id
        msg = f"Helo {user.first_name}! 👋\n\nKami dapati anda mahu unlock akses **Pintar Fizik** untuk No. Matrik: `{matrik_id}`.\n\nAdakah anda mahu unlock semua fungsi premium?"
    else:
        msg = f"Helo {user.first_name}! 👋\n\nAnda mahu unlock semua fungsi premium dalam App Pintar Fizik?"

    keyboard = [[InlineKeyboardButton("Ya, Saya Nak Full Access! 🚀", callback_data='get_full_access')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(msg, reply_markup=reply_markup, parse_mode='Markdown')

# Handle Klik Butang (User klik Full Access ATAU Admin klik Approve)
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    # A. Jika user tekan "Nak Full Access"
    if query.data == 'get_full_access':
        await query.message.reply_text("Sila buat pembayaran RM50 melalui QR Code di bawah:")
        try:
            await query.message.reply_photo(
                photo=open('qr.jpeg', 'rb'), 
                caption="Selepas bayar, sila UPLOAD GAMBAR RESIT di sini untuk pengesahan admin."
            )
            context.user_data['state'] = 'tunggu_resit'
        except FileNotFoundError:
            await query.message.reply_text("⚠️ Ralat: Gambar qr.jpeg tidak dijumpai di server. Sila hubungi admin.")

    # B. Jika Admin tekan "Approve"
    elif query.data.startswith('approve_'):
        # Data format: approve_TELEGRAMID_MATRIK
        # Guna maxsplit=2 supaya matrik_id yang ada '_' (cth: guest_123) tak terpotong
        parts = query.data.split('_', 2)
        target_user_id = parts[1]
        matrik_id = parts[2] if len(parts) > 2 else None
        
        try:
            # AUTO UNLOCK DALAM SUPABASE
            if matrik_id and matrik_id != "TIADA_MATRIK":
                # Cuba update dan ambil respon
                response = supabase.table("players").update({
                    "unlocked": True
                }).eq("matrik", matrik_id).execute()
                
                # Semak samada ada row yang berubah
                if len(response.data) > 0:
                    status_msg = f"✅ BERJAYA UNLOCK!\nMatrik: `{matrik_id}` kini aktif."
                else:
                    status_msg = f"⚠️ REKOD TIADA: No Matrik `{matrik_id}` tidak dijumpai dalam table 'players'."
            else:
                status_msg = "⚠️ RALAT: No Matrik tidak diterima oleh bot. Pastikan user guna link /start dari App."

            # Update mesej di Telegram Admin
            await query.edit_message_caption(caption=status_msg, parse_mode='Markdown')
            
            # Hantar mesej kepada User jika berjaya
            if len(response.data) > 0:
                await context.bot.send_message(
                    chat_id=target_user_id, 
                    text=(
                        f"🎉 **TAHNIAH!** Pembayaran anda telah disahkan.\n\n"
                        f"🔐 **Username anda:** `{matrik_id}`\n\n"
                        f"Akses Tingkatan 5 anda telah diaktifkan! 🚀\n\n"
                        f"---------------------------------\n"
                        f"💬 Ada masalah? Hubungi Admin: @khairee1997"
                    ),
                    parse_mode='Markdown'
                )
        except Exception as e:
            await query.edit_message_caption(caption=f"❌ Ralat Supabase: {e}")

    # C. Jika Admin tekan "Reject"
    elif query.data.startswith('reject_'):
        target_user_id = query.data.split('_')[1]
        await query.edit_message_caption(caption="❌ PEMBAYARAN DITOLAK.")
        await context.bot.send_message(chat_id=target_user_id, text="⚠️ Maaf, resit anda tidak dapat disahkan. Sila hubungi admin.")

# Fungsi Bantuan: /bantuan
async def bantuan(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "👋 **Bantuan Pintar Fizik**\n\n"
        "Jika anda menghadapi sebarang masalah teknikal atau mempunyai soalan mengenai pembayaran, sila hubungi Admin terus:\n\n"
        "➡️ @khairee1997\n\n"
        "Kami akan membantu anda secepat mungkin. 😊",
        parse_mode='Markdown'
    )

# Terima Gambar Resit dari User
async def handle_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get('state') == 'tunggu_resit':
        user = update.effective_user
        matrik_id = context.user_data.get('matrik', 'TIADA_MATRIK')
        
        # Sediakan butang untuk Admin dengan meletakkan Matrik dalam callback_data
        keyboard = [[
            InlineKeyboardButton("Approve ✅", callback_data=f"approve_{user.id}_{matrik_id}"),
            InlineKeyboardButton("Reject ❌", callback_data=f"reject_{user.id}")
        ]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        # Hantar resit kepada Admin
        await context.bot.send_message(chat_id=ADMIN_ID, text=f"🔔 RESIT BARU DITERIMA\nUser: @{user.username}\nID Telegram: {user.id}\nMatrik: {matrik_id}")
        await context.bot.send_photo(
            chat_id=ADMIN_ID,
            photo=update.message.photo[-1].file_id,
            caption=f"Sila semak resit untuk Matrik: {matrik_id}. Jika sah, tekan Approve.",
            reply_markup=reply_markup
        )
        
        await update.message.reply_text("Resit anda telah dihantar! Admin sedang menyemak. 😊")
        context.user_data['state'] = None
    else:
        await update.message.reply_text("Sila taip /start untuk memulakan proses.")

# Jalankan segalanya
def main():
    if not TOKEN:
        print("Ralat: TOKEN tidak dijumpai dalam Secrets!")
        return

    # Bina bot
    app = Application.builder().token(TOKEN).build()

    # Tambah handler
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("bantuan", bantuan))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.PHOTO, handle_receipt))
    
    # Jalankan Flask (Keep Alive)
    keep_alive()
    
    print("Bot sedang berjalan...")
    app.run_polling()

if __name__ == '__main__':
    main()