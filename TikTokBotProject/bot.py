import os
import psycopg2 
import random
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes, ConversationHandler

# --- إعدادات البوت وقاعدة البيانات (تُقرأ من متغيرات البيئة على السيرفر) ---
TOKEN = os.environ.get("TOKEN")

DB_NAME = os.environ.get("PGDATABASE")
DB_USER = os.environ.get("PGUSER")
DB_PASS = os.environ.get("PGPASSWORD")
DB_HOST = os.environ.get("PGHOST") 
DB_PORT = os.environ.get("PGPORT")

# إعدادات النقاط والتكاليف
POINTS_FOR_FOLLOW = 5
POINTS_FOR_LIKE = 3
COST_ADD_FOLLOW_TASK = 50
COST_ADD_LIKE_TASK = 30
POINTS_FOR_REFERRAL = 50
GIFT_POINTS_ON_START = 20

# تعريف состояний (states) للمحادثات
ASK_FOLLOW_USERNAME = 1
ASK_LIKE_URL = 2

# --- دوال قاعدة البيانات ---
def get_db_connection():
    conn = psycopg2.connect(dbname=DB_NAME, user=DB_USER, password=DB_PASS, host=DB_HOST, port=DB_PORT)
    return conn

def init_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users (
            telegram_id BIGINT PRIMARY KEY,
            user_name TEXT NOT NULL,
            points INTEGER DEFAULT 0
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS follow_tasks (
            task_id SERIAL PRIMARY KEY,
            owner_id BIGINT NOT NULL,
            tiktok_username TEXT NOT NULL,
            required_follows INTEGER NOT NULL,
            completed_follows INTEGER DEFAULT 0,
            status TEXT DEFAULT 'active'
        )
    ''')
    cur.execute('''
        CREATE TABLE IF NOT EXISTS like_tasks (
            task_id SERIAL PRIMARY KEY,
            owner_id BIGINT NOT NULL,
            video_url TEXT NOT NULL,
            required_likes INTEGER NOT NULL,
            completed_likes INTEGER DEFAULT 0,
            status TEXT DEFAULT 'active'
        )
    ''')
    conn.commit()
    cur.close()
    conn.close()
    print("Database tables checked/created successfully.")

# --- تعريف لوحات المفاتيح (الأزرار) ---
main_menu_keyboard = [
    [KeyboardButton("جمع النقاط 🪙"), KeyboardButton("الترويج لحسابي 🚀")],
    [KeyboardButton("رصيدي 💰"), KeyboardButton("رابط الإحالة 🔗")]
]
main_menu_markup = ReplyKeyboardMarkup(main_menu_keyboard, resize_keyboard=True)

collect_points_menu_keyboard = [
    [KeyboardButton(f"متابعة حسابات ({POINTS_FOR_FOLLOW} نقاط)"), KeyboardButton(f"لايك لفيديو ({POINTS_FOR_LIKE} نقاط)")],
    [KeyboardButton("➡️ العودة للقائمة الرئيسية")]
]
collect_points_markup = ReplyKeyboardMarkup(collect_points_menu_keyboard, resize_keyboard=True)

promote_menu_keyboard = [
    [KeyboardButton("إضافة حساب للمتابعة"), KeyboardButton("إضافة فيديو للايك")],
    [KeyboardButton("➡️ العودة للقائمة الرئيسية")]
]
promote_markup = ReplyKeyboardMarkup(promote_menu_keyboard, resize_keyboard=True)


# --- دوال القوائم الرئيسية ---
async def back_to_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("تم إرجاعك إلى القائمة الرئيسية.", reply_markup=main_menu_markup)

async def show_collect_points_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("اختر نوع المهمة التي تريد تنفيذها لجمع النقاط:", reply_markup=collect_points_markup)

async def show_promote_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("اختر نوع الترويج الذي تريده:", reply_markup=promote_markup)

# --- نظام الإحالة ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    display_name_to_save = user.username if user.username else user.first_name
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE telegram_id = %s", (user.id,))
    is_new_user = not cur.fetchone()

    if is_new_user:
        cur.execute("INSERT INTO users (telegram_id, user_name, points) VALUES (%s, %s, %s)",
                    (user.id, display_name_to_save, GIFT_POINTS_ON_START))
        conn.commit()
        await update.message.reply_text(
            f'🎉 أهلاً بك يا {user.first_name}! لقد حصلت على {GIFT_POINTS_ON_START} نقطة هدية.',
            reply_markup=main_menu_markup
        )
        if context.args and context.args[0].startswith('ref_'):
            try:
                referrer_id = int(context.args[0].split('_')[1])
                if referrer_id != user.id:
                    cur.execute("UPDATE users SET points = points + %s WHERE telegram_id = %s", (POINTS_FOR_REFERRAL, referrer_id))
                    conn.commit()
                    await context.bot.send_message(
                        chat_id=referrer_id,
                        text=f"🎉 تهانينا! انضم مستخدم جديد عبر رابطك وحصلت على {POINTS_FOR_REFERRAL} نقطة هدية!"
                    )
            except (IndexError, ValueError):
                pass
    else:
        await update.message.reply_text(f"أهلاً بعودتك يا {user.first_name}!", reply_markup=main_menu_markup)
        
    cur.close()
    conn.close()

async def get_referral_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    bot_username = context.bot.username
    referral_link = f"https://t.me/{bot_username}?start=ref_{user_id}"
    await update.message.reply_text(
        "هذا هو رابط الإحالة الخاص بك. شاركه مع أصدقائك!\n\n"
        f"ستحصل على *{POINTS_FOR_REFERRAL} نقطة* عن كل شخص ينضم للبوت عبر هذا الرابط.\n\n"
        f"`{referral_link}`",
        parse_mode='Markdown'
    )

# --- بقية الدوال ---
async def show_balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT points FROM users WHERE telegram_id = %s", (user_id,))
    result = cur.fetchone()
    user_points = result[0] if result else 0
    cur.close()
    conn.close()
    await update.message.reply_text(f"💰 رصيدك الحالي هو: *{user_points}* نقطة.", parse_mode='Markdown')

# --- دوال مهام المتابعة ---
async def get_follow_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT task_id, tiktok_username FROM follow_tasks WHERE status = 'active' AND owner_id != %s", (user_id,))
    tasks = cur.fetchall()
    cur.close()
    conn.close()
    if not tasks:
        await update.message.reply_text("عذراً، لا توجد مهام متابعة متاحة حالياً.")
        return
    task_id, tiktok_username = random.choice(tasks)
    context.user_data['current_follow_task_id'] = task_id
    