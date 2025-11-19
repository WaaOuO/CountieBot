import sqlite3
import os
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

# Read token from environment variable (Render)
TOKEN = os.getenv("TOKEN")

DB_PATH = "nutbot.db"

# =========================
# DATABASE
# =========================

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """
    Ensure table exists and has a `count` column.
    Old rows become count = 1 so history is preserved.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    # Create table if it doesn't exist yet
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS nuts (
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            count INTEGER,
            PRIMARY KEY (user_id, date)
        )
        """
    )

    # Try to add `count` column if it's missing (SQLite will error if it exists)
    try:
        cur.execute("ALTER TABLE nuts ADD COLUMN count INTEGER DEFAULT 1")
    except sqlite3.OperationalError:
        # Column already exists; ignore
        pass

    # Make sure old rows (with NULL count) get count = 1
    cur.execute("UPDATE nuts SET count = 1 WHERE count IS NULL")

    conn.commit()
    conn.close()

init_db()

# =========================
# HELPER FUNCTIONS
# =========================

def today_str() -> str:
    return date.today().isoformat()

def log_nut(user_id: int) -> int:
    """
    Log a nut for this user today.
    Returns today's total count after logging (1, 2, 3, ...).
    """
    conn = get_db_connection()
    cur = conn.cursor()
    today = today_str()

    # Check if there's already a row for today
    cur.execute(
        "SELECT count FROM nuts WHERE user_id = ? AND date = ?",
        (user_id, today),
    )
    row = cur.fetchone()

    if row is None:
        # First nut today
        today_count = 1
        cur.execute(
            "INSERT INTO nuts (user_id, date, count) VALUES (?, ?, ?)",
            (user_id, today, today_count),
        )
    else:
        current = row["count"] if row["count"] is not None else 1
        today_count = current + 1
        cur.execute(
            "UPDATE nuts SET count = ? WHERE user_id = ? AND date = ?",
            (today_count, user_id, today),
        )

    conn.commit()
    conn.close()
    return today_count

def delete_today_nut(user_id: int) -> bool:
    """
    Delete ALL of today's nuts for this user (resets today's count).
    Returns True if something was deleted.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    today = today_str()
    cur.execute(
        "DELETE FROM nuts WHERE user_id = ? AND date = ?",
        (user_id, today),
    )
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    return deleted

def get_basic_stats(user_id: int):
    """
    Returns (total_nuts, last_nut_date_str, streak_days)
    total_nuts = sum of counts over all days.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    # Total nuts = sum of daily counts
    cur.execute(
        "SELECT SUM(COALESCE(count, 1)) AS total FROM nuts WHERE user_id = ?",
        (user_id,),
    )
    row_total = cur.fetchone()
    total_nuts = row_total["total"] if row_total["total"] is not None else 0

    # Last nut date (latest date)
    cur.execute(
        "SELECT date FROM nuts WHERE user_id = ? ORDER BY date DESC LIMIT 1",
        (user_id,),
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
    """
    Returns total nuts (sum of counts) for the current month.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    today = date.today()
    year_str = f"{today.year:04d}"
    month_str = f"{today.month:02d}"

    cur.execute(
        """
        SELECT SUM(COALESCE(count, 1)) AS c
        FROM nuts
        WHERE user_id = ?
          AND strftime('%Y', date) = ?
          AND strftime('%m', date) = ?
        """,
        (user_id, year_str, month_str),
    )
    row = cur.fetchone()
    count = row["c"] if row["c"] is not None else 0
    conn.close()
    return count

def get_month_history(user_id: int, limit: int = 12):
    """
    Returns list of (ym_str, nuts) for last `limit` months.
    Nuts = sum of counts in that month.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT strftime('%Y-%m', date) AS ym,
               SUM(COALESCE(count, 1)) AS c
        FROM nuts
        WHERE user_id = ?
        GROUP BY ym
        ORDER BY ym DESC
        LIMIT ?
        """,
        (user_id, limit),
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
        "/count - record a nut (can be used multiple times per day)\n"
        "/uncount - delete ALL of today's nuts\n"
        "/steak - days since last nut\n"
        "/month - total nuts this month\n"
        "/info - full stats\n"
    )
    await update.message.reply_text(text)

async def count_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    today_count = log_nut(user_id)

    if today_count == 1:
        msg = "📝 Nut recorded for today. (Today's total: 1)"
    else:
        msg = f"📝 Nut recorded. You've nutted **{today_count} times** today."

    await update.message.reply_text(msg)

async def uncount_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    deleted = delete_today_nut(user_id)

    if deleted:
        msg = "❌ All nuts recorded for today have been deleted."
    else:
        msg = "ℹ️ There were no nuts recorded today, nothing to delete."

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
    msg += f"No-nut steak: {streak} days\n"
    msg += f"Nuts this month: {month}\n\n"
    msg += "📅 History (per month):\n"
    for ym, c in hist:
        msg += f"- {ym}: {c}\n"

    await update.message.reply_text(msg)

# =========================
# MAIN
# =========================

def main():
    if not TOKEN:
        print("ERROR: TOKEN environment variable is not set.")
        return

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


