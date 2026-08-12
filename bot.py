import asyncio
import sqlite3
import random
import string
from datetime import datetime, timedelta
import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

# ================== ⚙️ الإعدادات الأساسية ==================
BOT_TOKEN = "8600908150:AAEtjK8tGZ5cngFyFOUuEJ055chURUoYQpQ"
ADMIN_ID = 1727595736

EXCHANGE_RATE = 1450       # سعر الصرف (دينار عراقي لكل دولار)
MIN_WITHDRAWAL = 1000      # الحد الأدنى للسحب
TRANSFER_FEE = 500         # رسوم التحويل

API_KEYS = [
    "71f5f9cbceba10b91ecf8347872cd863f582106b"
]

# ================== 🗄️ تهيئة قاعدة البيانات ==================
def init_db():
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    
    # جدول المستخدمين
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            balance REAL DEFAULT 0.0,
            referred_by INTEGER,
            team_id TEXT
        )
    """)
    
    # فحص وإضافة الأعمدة الناقصة إن كان الجدول قديمًا
    cursor.execute("PRAGMA table_info(users)")
    columns = [column[1] for column in cursor.fetchall()]
    
    if "referred_by" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN referred_by INTEGER")
    if "team_id" not in columns:
        cursor.execute("ALTER TABLE users ADD COLUMN team_id TEXT")
    
    # جدول الروابط والتوقيت
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_links (
            user_id INTEGER,
            api_index INTEGER,
            last_completed DATETIME,
            PRIMARY KEY (user_id, api_index)
        )
    """)

    # جدول الفرق
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS teams (
            team_code TEXT PRIMARY KEY,
            leader_id INTEGER,
            team_name TEXT,
            team_balance REAL DEFAULT 0.0
        )
    """)
    
    conn.commit()
    conn.close()

init_db()

# ================== 🛠️ وظائف مساعدة ==================
def generate_team_code():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

def shorten_url(api_key, target_url):
    api_url = f"https://cuty.io/api?api={api_key}&url={target_url}"
    try:
        response = requests.get(api_url).json()
        if response.get("status") == "success":
            return response.get("shortenedUrl")
    except Exception as e:
        print(f"Error: {e}")
    return None

def get_next_available_api(user_id):
    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    now = datetime.now()

    for idx, api_key in enumerate(API_KEYS):
        cursor.execute("SELECT last_completed FROM user_links WHERE user_id = ? AND api_index = ?", (user_id, idx))
        row = cursor.fetchone()
        
        if not row:
            conn.close()
            return idx, api_key
        
        last_time = datetime.fromisoformat(row[0])
        if now >= last_time + timedelta(hours=24):
            conn.close()
            return idx, api_key

    conn.close()
    return None, None

# ================== 🤖 الأوامر والواجهات ==================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    args = context.args

    conn = sqlite3.connect("bot_database.db")
    cursor = conn.cursor()
    
    # تسجيل المستخدم وتسجيل الإحالة إن وجدت
    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    if not cursor.fetchone():
        referrer = int(args[0]) if args and args[0].isdigit() and int(args[0]) != user_id else None
        cursor.execute("INSERT INTO users (user_id, referred_by) VALUES (?, ?)", (user_id, referrer))
        conn.commit()

    conn.close()

    welcome_text = (
        "💎 **أهلاً بك في المنصة المتقدمة لكسب الأرباح!**\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🚀 **طريقة العمل بسيطة ومربحة:**\n"
        "1️⃣ اضغط على **«🔗 اختصار الروابط»** للحصول على رابطك اليومي.\n"
        "2️⃣ قم بتخطي الرابط لتنزل الأرباح مباشرة في حسابك.\n"
        "3️⃣ يمكنك العمل بمفردك أو **إنضمام/إنشاء فريق** لمضاعفة الأرباح!\n\n"
        "⏰ **التجديد:** يتجدد كل رابط تلقائياً بعد 24 ساعة من تخطيه.\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "اختر خياراً من القائمة أدناه للبدء 👇"
    )

    keyboard = [
        [InlineKeyboardButton("🔗 اختصار الروابط", callback_data="get_link")],
        [InlineKeyboardButton("👥 نظام الفريق", callback_data="team_menu"), InlineKeyboardButton("🎁 نظام الإحالة", callback_data="ref_menu")],
        [InlineKeyboardButton("📊 رصيدي والحساب", callback_data="balance"), InlineKeyboardButton("💸 طلب سحب", callback_data="withdraw")]
    ]

    await update.message.reply_text(welcome_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    # 🔗 اختصار الروابط
    if query.data == "get_link":
        api_idx, api_key = get_next_available_api(user_id)
        if api_idx is None:
            await query.edit_message_text(
                "❌ **لقد أكملت جميع الروابط المتاحة حالياً!**\n\n"
                "⏳ يرجى العودة لاحقاً، حيث يتجدد كل رابط تلقائياً بعد مرور 24 ساعة من وقت تخطيه.",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]])
            )
            return

        target = f"https://google.com?uid={user_id}&step={api_idx}"
        short_link = shorten_url(api_key, target)

        if not short_link:
            await query.edit_message_text("❌ حدث خطأ أثناء توليد الرابط، حاول لاحقاً.")
            return

        keyboard = [
            [InlineKeyboardButton("🌐 فتح الرابط وتخطيه", url=short_link)],
            [InlineKeyboardButton("✅ تأكيد التخطي", callback_data=f"verify_{api_idx}")],
            [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]
        ]
        await query.edit_message_text(
            f"📌 **الرابط رقم ({api_idx + 1}/{len(API_KEYS)})**\n\n"
            f"قم بفتح الرابط واكمله، ثم اضغط على زر **تأكيد التخطي** لإضافة الأرباح.",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    # ✅ تأكيد التخطي وإضافة الأرباح (للفرد أو الفريق)
    elif query.data.startswith("verify_"):
        api_idx = int(query.data.split("_")[1])
        now = datetime.now()

        revenue_usd = 0.0046
        reward_iqd = revenue_usd * EXCHANGE_RATE

        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()

        # معرفة ما إذا كان المستخدم في فريق
        cursor.execute("SELECT team_id FROM users WHERE user_id = ?", (user_id,))
        user_row = cursor.fetchone()
        team_id = user_row[0] if user_row else None

        if team_id:
            cursor.execute("UPDATE teams SET team_balance = team_balance + ? WHERE team_code = ?", (reward_iqd, team_id))
            msg_target = f"🏆 **تم إضافة الأرباح إلى خزينة فريقك!**"
        else:
            cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (reward_iqd, user_id))
            msg_target = f"💰 **تم إضافة الأرباح إلى رصيدك الشخصي!**"

        cursor.execute(
            "INSERT OR REPLACE INTO user_links (user_id, api_index, last_completed) VALUES (?, ?, ?)",
            (user_id, api_idx, now.isoformat())
        )
        conn.commit()
        conn.close()

        keyboard = [
            [InlineKeyboardButton("🔗 الرابط التالي", callback_data="get_link")],
            [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]
        ]
        await query.edit_message_text(
            f"✅ **تم تسجيل الإكمال بنجاح!**\n\n{msg_target}",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown"
        )

    # 📊 رصيدي والحساب
    elif query.data == "balance":
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT balance, team_id FROM users WHERE user_id = ?", (user_id,))
        row = cursor.fetchone()
        balance = row[0]
        team_id = row[1]
        
        team_info = "لا تنتمي لأي فريق حالياً"
        if team_id:
            cursor.execute("SELECT team_name, team_balance FROM teams WHERE team_code = ?", (team_id,))
            t_row = cursor.fetchone()
            if t_row:
                team_info = f"فريق: **{t_row[0]}** | خزينة الفريق: `{t_row[1]:.2f}` د.ع"

        conn.close()

        text = (
            f"📊 **تفاصيل حسابك الشخصي:**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"💰 **رصيدك الفردي:** `{balance:.2f}` د.ع\n"
            f"👥 **حالة الفريق:** {team_info}\n\n"
            f"💸 **الحد الأدنى للسحب:** `{MIN_WITHDRAWAL}` د.ع\n"
            f"📱 **رسوم التحويل:** `{TRANSFER_FEE}` د.ع"
        )
        keyboard = [[InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

    # 👥 نظام الفريق
    elif query.data == "team_menu":
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT team_id FROM users WHERE user_id = ?", (user_id,))
        team_id = cursor.fetchone()[0]

        if team_id:
            cursor.execute("SELECT team_name, leader_id, team_balance FROM teams WHERE team_code = ?", (team_id,))
            t_name, leader_id, t_bal = cursor.fetchone()
            
            cursor.execute("SELECT COUNT(*) FROM users WHERE team_id = ?", (team_id,))
            members_count = cursor.fetchone()[0]
            conn.close()

            is_leader = (user_id == leader_id)
            role_str = "👑 **أنت قائد الفريق**" if is_leader else "👤 **أنت عضو في الفريق**"

            text = (
                f"👥 **معلومات الفريق الحالي:**\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"🏷 **اسم الفريق:** {t_name}\n"
                f"🔑 **رمز الانضمام:** `{team_id}`\n"
                f"📊 **عدد الأعضاء:** {members_count}\n"
                f"💰 **خزينة الفريق:** `{t_bal:.2f}` د.ع\n"
                f"موقعك: {role_str}\n\n"
                f"📌 *تنبيه: قائد الفريق فقط هو من يستطيع سحب أرباح الفريق.*"
            )
            keyboard = []
            if is_leader:
                keyboard.append([InlineKeyboardButton("💸 سحب أرباح الفريق", callback_data="withdraw_team")])
            keyboard.append([InlineKeyboardButton("🚪 مغادرة الفريق", callback_data="leave_team")])
            keyboard.append([InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")])
            
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")
        else:
            conn.close()
            text = (
                "👥 **نظام الفرق والعمل الجماعي**\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                "يمكنك إنشاء فريق خاص بك وتصبح قائداً له، أو الانضمام لفريق صديقك.\n\n"
                "💡 **ملاحظة:** الأرباح المفردة تذهب لرصيدك، أما أرباح أعضاء الفريق فتذهب لخزينة الفريق الموحدة ويحق للقائد فقط سحبها وتوزيعها."
            )
            keyboard = [
                [InlineKeyboardButton("➕ إنشاء فريق جديد", callback_data="create_team")],
                [InlineKeyboardButton("📥 الانضمام إلى فريق", callback_data="join_team")],
                [InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]
            ]
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

    # 🎁 نظام الإحالة (المعدل مع توضيح نسبة 10%)
    elif query.data == "ref_menu":
        bot_info = await context.bot.get_me()
        ref_link = f"https://t.me/{bot_info.username}?start={user_id}"

        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users WHERE referred_by = ?", (user_id,))
        ref_count = cursor.fetchone()[0]
        conn.close()

        text = (
            f"🎁 **نظام الإحالات ودعوة الأصدقاء**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"قم بدعوة أصدقائك عبر رابط الدعوة الخاص بك واكسب **10%** من أرباح الأشخاص الذين تأتي بهم عبر رابط الدعوة!\n\n"
            f"📊 **عدد الأشخاص الذين دعوتهم:** `{ref_count}` مستخدم\n"
            f"🔗 **رابط الإحالة الخاص بك:**\n`{ref_link}`"
        )
        keyboard = [[InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]]
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

    # 💸 طلب السحب
    elif query.data in ["withdraw", "withdraw_team"]:
        is_team = (query.data == "withdraw_team")
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()

        if is_team:
            cursor.execute("SELECT team_id FROM users WHERE user_id = ?", (user_id,))
            team_id = cursor.fetchone()[0]
            cursor.execute("SELECT team_balance FROM teams WHERE team_code = ?", (team_id,))
            balance = cursor.fetchone()[0]
        else:
            cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,))
            balance = cursor.fetchone()[0]

        conn.close()

        if balance < MIN_WITHDRAWAL:
            await query.edit_message_text(
                f"❌ الرصيد المتاح (`{balance:.2f}` د.ع) أقل من الحد الأدنى للسحب وهو `{MIN_WITHDRAWAL}` د.ع.",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]])
            )
        else:
            payout = balance - TRANSFER_FEE
            await query.edit_message_text(
                f"✅ **طلب السحب جاهز!**\n\n"
                f"💰 الرصيد الإجمالي: `{balance:.2f}` د.ع\n"
                f"📱 رسوم التحويل: `{TRANSFER_FEE}` د.ع\n"
                f"💵 المبلغ الصافي المستلم: `{payout:.2f}` د.ع\n\n"
                f"تواصل مع المشرف لإكمال السحب: [{ADMIN_ID}](tg://user?id={ADMIN_ID})",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]])
            )

    # ➕ إنشاء فريق
    elif query.data == "create_team":
        context.user_data["awaiting"] = "team_name"
        await query.edit_message_text("أرسل الآن **اسم الفريق** الذي تريد إنشاءه:")

    # 📥 الانضمام لفريق
    elif query.data == "join_team":
        context.user_data["awaiting"] = "team_code"
        await query.edit_message_text("أرسل الآن **رمز الانضمام (Code)** الخاص بالفريق:")

    # 🚪 مغادرة الفريق
    elif query.data == "leave_team":
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET team_id = NULL WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()
        await query.edit_message_text("✅ تم مغادرة الفريق بنجاح.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 القائمة الرئيسية", callback_data="main_menu")]]))

    # 🔙 العودة للقائمة الرئيسية
    elif query.data == "main_menu":
        welcome_text = (
            "💎 **المنصة المتقدمة لكسب الأرباح**\n\n"
            "اختر خياراً من القائمة أدناه للبدء 👇"
        )
        keyboard = [
            [InlineKeyboardButton("🔗 اختصار الروابط", callback_data="get_link")],
            [InlineKeyboardButton("👥 نظام الفريق", callback_data="team_menu"), InlineKeyboardButton("🎁 نظام الإحالة", callback_data="ref_menu")],
            [InlineKeyboardButton("📊 رصيدي والحساب", callback_data="balance"), InlineKeyboardButton("💸 طلب سحب", callback_data="withdraw")]
        ]
        await query.edit_message_text(welcome_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode="Markdown")

# ================== 📩 استقبال الرسائل النصية (لإنشاء/انضمام الفرق) ==================
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    text = update.message.text.strip()
    awaiting = context.user_data.get("awaiting")

    if awaiting == "team_name":
        team_code = generate_team_code()
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("INSERT INTO teams (team_code, leader_id, team_name) VALUES (?, ?, ?)", (team_code, user_id, text))
        cursor.execute("UPDATE users SET team_id = ? WHERE user_id = ?", (team_code, user_id))
        conn.commit()
        conn.close()

        context.user_data["awaiting"] = None
        await update.message.reply_text(
            f"🎉 **تم إنشاء الفريق بنجاح!**\n\n"
            f"🏷 الاسم: **{text}**\n"
            f"🔑 رمز الانضمام: `{team_code}`\n\n"
            f"شارك الرمز مع أعضاء فريقك لكي ينضموا إليك!",
            parse_mode="Markdown"
        )

    elif awaiting == "team_code":
        conn = sqlite3.connect("bot_database.db")
        cursor = conn.cursor()
        cursor.execute("SELECT team_name FROM teams WHERE team_code = ?", (text,))
        row = cursor.fetchone()

        if row:
            cursor.execute("UPDATE users SET team_id = ? WHERE user_id = ?", (text, user_id))
            conn.commit()
            conn.close()
            context.user_data["awaiting"] = None
            await update.message.reply_text(f"🎉 **تم الانضمام بنجاح إلى فريق: {row[0]}**", parse_mode="Markdown")
        else:
            conn.close()
            await update.message.reply_text("❌ الرمز غير صحيح! حاول مرة أخرى أو ارسل /start للإلغاء.")

# ================== 🚀 التشغيل الرئيسي ==================
def main():
    app = Application.builder().token(BOT_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    
    print("🚀 البوت يعمل بنجاح...")
    app.run_polling()

if __name__ == "__main__":
    main()
