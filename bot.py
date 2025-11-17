import sqlite3
from datetime import date, datetime

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
)

# =========================
# CONFIG
# =========================

# ⚠️ REPLACE this with your NEW BotFather token (do NOT post it here)
TOKEN = "8258832430:AAFkfMQIMnKJBQ55DHSRyg8BJtwLE6LzfuU"

DB_PATH = "nutbot.db"

# =========================
# DATABASE
# =========================

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS nuts (
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            PRIMARY KEY (user_id, date)
        )
    """)
    conn.commit()
    conn.close()

init_db()

# =========================
# HELPER FUNCTIONS
# =========================

def today_str() -> str:
    return date.today().isoformat()

def log_nut(user_id: int) -> bool:
    """
    Log today's nut. Returns True if new, False if already logged today.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    today = today_str()
    try:
        cur.execute(
            "INSERT INTO nuts (user_id, date) VALUES (?, ?)",
            (user_id, today)
        )
        conn.commit()
        inserted = True
    except sqlite3.IntegrityError:
        inserted = False
    finally:
        conn.close()
    return inserted

def delete_today_nut(user_id: int) -> bool:
    """
    Delete today's nut record. Returns True if deleted, False if none existed.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    today = today_str()
    cur.execute("DELETE FROM nuts WHERE user_id = ? AND date = ?", (user_id, today))
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    return deleted

def get_basic_stats(user_id: int):
    """
    Returns (total_nuts, last_nut_date, streak_days)
    """
    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) AS c FROM nuts WHERE user_id = ?", (user_id,))
    total_nuts = cur.fetchone()["c"]

    cur.execute(
        "SELECT date FROM nuts WHERE user_id = ? ORDER BY date DESC LIMIT 1",
        (user_id,)
    )
    row = cur.fetchone()
    conn.close()

    if row is None:
        return total_nuts, None, None

    last_date_str = row["date"]
    last_date = datetime.strptime(last_date_str, "%Y-%m-%d").date()
    streak_days = (date.today() - last_date).days

    return total_nuts, last_date_str, streak_days

def get_month_stats(user_id: int):
    conn = get_db_connection()
    cur = conn.cursor()

    today = date.today()
    year_str = f"{today.year:04d}"
    month_str = f"{today.month:02d}"

    cur.execute(
        """
        SELECT COUNT(*) AS c
        FROM nuts
        WHERE user_id = ?
          AND strftime('%Y', date) = ?
          AND strftime('%m', date) = ?
        """,
        (user_id, year_str, month_str)
    )
    count = cur.fetchone()["c"]
    conn.close()
    return count

def get_month_history(user_id: int, limit: int = 12):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT strftime('%Y-%m', date) AS ym, COUNT(*) AS c
        FROM nuts
        WHERE user_id = ?
        GROUP BY ym
        ORDER BY ym DESC
        LIMIT ?
        """,
        (user_id, limit)
    )
    rows = cur.fetchall()
    conn.close()
    return [(r["ym"], r["c"]) for r in rows]

# =========================
# COMMAND HANDLERS
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "👋 Hi! I'm Countie!\n\n"
        "Commands:\n"
        "/count - record today's nut\n"
        "/uncount - delete today's nut\n"
        "/steak - days since last nut\n"
        "/month - nuts this month\n"
        "/info - full statistics\n"
    )
    await update.message.reply_text(text)

async def count_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    new_log = log_nut(user_id)

    if new_log:
        msg = "📝 Nut recorded for today."
    else:
        msg = "⚠️ You've already logged today."

    await update.message.reply_text(msg)

async def uncount_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    deleted = delete_today_nut(user_id)

    if deleted:
        msg = "❌ Today's nut has been deleted."
    else:
        msg = "ℹ️ No nut was recorded today, nothing to delete."

    await update.message.reply_text(msg)

async def steak_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    total, last, streak = get_basic_stats(user_id)

    if last is None:
        msg = "No nut logged yet."
    else:
        msg = f"🥩 You have not nutted for **{streak} days**."

    await update.message.reply_text(msg)

async def month_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    count = get_month_stats(user_id)
    msg = f"📆 Nuts this month: **{count}**"
    await update.message.reply_text(msg)

async def info_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    total, last, streak = get_basic_stats(user_id)
    month = get_month_stats(user_id)
    hist = get_month_history(user_id)

    msg = "📊 *Your Nut Stats*\n\n"
    msg += f"Total nuts: {total}\n"
    msg += f"Last nut: {last}\n"
    msg += f"No-nut streak: {streak} days\n"
    msg += f"Month nuts: {month}\n\n"
    msg += "📅 History:\n"
    for ym, c in hist:
        msg += f"- {ym}: {c}\n"

    await update.message.reply_text(msg)

# =========================
# MAIN
# =========================

def main():
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("count", count_cmd))
    app.add_handler(CommandHandler("uncount", uncount_cmd))
    app.add_handler(CommandHandler("steak", steak_cmd))
    app.add_handler(CommandHandler("month", month_cmd))
    app.add_handler(CommandHandler("info", info_cmd))

    print("Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()
