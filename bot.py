import os
import json
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ============ الأهداف اليومية ============
TARGETS = {"kcal": 2980, "p": 155, "c": 395, "f": 82}

# ============ قاعدة بيانات الأطعمة، منظمة بالفئات ============
# unit=True → القيم لكل وحدة واحدة | unit=False → القيم لكل 100غ
CATEGORIES = {
    "🌅 الفطور": {
        "بيضة":  {"unit": True,  "kcal": 78,  "p": 6.5, "c": 0.6, "f": 5.3},
        "توست":  {"unit": False, "kcal": 265, "p": 9,   "c": 48,  "f": 4},
        "شوفان": {"unit": False, "kcal": 375, "p": 13,  "c": 67,  "f": 7},
        "Amlo":  {"unit": False, "kcal": 520, "p": 12,  "c": 20,  "f": 44},
    },
    "🍗 بروتين": {
        "دجاج":   {"unit": False, "kcal": 165, "p": 31, "c": 0, "f": 3.6},
        "جوانح":  {"unit": False, "kcal": 203, "p": 27, "c": 0, "f": 10},
        "تونة":   {"unit": False, "kcal": 100, "p": 23, "c": 0, "f": 0.8},
        "Whey":   {"unit": True,  "kcal": 120, "p": 24, "c": 3, "f": 1.5},
    },
    "🍚 كارب": {
        "أرز":       {"unit": False, "kcal": 130, "p": 2.7, "c": 28, "f": 0.3},
        "بطاطا":     {"unit": False, "kcal": 87,  "p": 2,   "c": 20, "f": 0.1},
        "معكرونة":   {"unit": False, "kcal": 147, "p": 5.5, "c": 29, "f": 0.9},
    },
    "🥜 سناكس": {
        "زبادي": {"unit": False, "kcal": 97,  "p": 9,   "c": 6,  "f": 3.8},
        "لوز":   {"unit": False, "kcal": 580, "p": 20,  "c": 20, "f": 50},
        "تمرة":  {"unit": True,  "kcal": 23,  "p": 0.2, "c": 6,  "f": 0},
        "موزة":  {"unit": True,  "kcal": 105, "p": 1.3, "c": 27, "f": 0.4},
        "زيت":   {"unit": False, "kcal": 884, "p": 0,   "c": 0,  "f": 100},
    },
}

# فهرس مسطّح: اسم الطعام (lowercase) → بياناته
FOODS = {}
for _cat, _items in CATEGORIES.items():
    for _name, _data in _items.items():
        _entry = dict(_data)
        _entry["display"] = _name
        FOODS[_name.lower()] = _entry

# كميات مقترحة سريعة
QTY_PRESETS_GRAMS = [50, 100, 150, 200, 300]
QTY_PRESETS_UNITS = [1, 2, 3, 4]

DATA_FILE = "data.json"


# ============ تخزين البيانات ============
def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def today_key():
    return datetime.now().strftime("%Y-%m-%d")


def get_user_log(data, user_id):
    user_id = str(user_id)
    day = today_key()
    if user_id not in data:
        data[user_id] = {}
    if day not in data[user_id]:
        data[user_id][day] = []
    return data[user_id][day]


# ============ حسابات ============
def calc_food(food_key, qty):
    food = FOODS.get(food_key)
    if not food:
        return None
    display = food["display"]
    if food["unit"]:
        ratio = qty
        label = display if qty == 1 else f"{display} ×{qty:g}"
    else:
        ratio = qty / 100
        label = f"{display} ({qty:g}غ)"
    return {
        "name": label,
        "kcal": round(food["kcal"] * ratio, 1),
        "p": round(food["p"] * ratio, 1),
        "c": round(food["c"] * ratio, 1),
        "f": round(food["f"] * ratio, 1),
    }


def totals_of(entries):
    t = {"kcal": 0, "p": 0, "c": 0, "f": 0}
    for e in entries:
        t["kcal"] += e["kcal"]
        t["p"] += e["p"]
        t["c"] += e["c"]
        t["f"] += e["f"]
    return t


def bar(current, target, length=10):
    filled = min(length, round((current / target) * length)) if target else 0
    return "█" * filled + "░" * (length - filled)


def format_summary(entries):
    t = totals_of(entries)
    lines = [
        f"🔥 السعرات: {round(t['kcal'])} / {TARGETS['kcal']}",
        bar(t["kcal"], TARGETS["kcal"]),
        "",
        f"🥩 بروتين: {round(t['p'])}غ / {TARGETS['p']}غ",
        bar(t["p"], TARGETS["p"]),
        f"🍚 كارب: {round(t['c'])}غ / {TARGETS['c']}غ",
        bar(t["c"], TARGETS["c"]),
        f"🥑 دهون: {round(t['f'])}غ / {TARGETS['f']}غ",
        bar(t["f"], TARGETS["f"]),
    ]
    return "\n".join(lines)


# ============ لوحات الأزرار ============
def categories_keyboard():
    buttons = [[InlineKeyboardButton(cat, callback_data=f"cat|{cat}")] for cat in CATEGORIES]
    return InlineKeyboardMarkup(buttons)


def foods_keyboard(category):
    items = CATEGORIES[category]
    buttons = []
    row = []
    for name in items:
        row.append(InlineKeyboardButton(name, callback_data=f"food|{name.lower()}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("« رجوع للفئات", callback_data="back_cat")])
    return InlineKeyboardMarkup(buttons)


def qty_keyboard(food_key):
    food = FOODS[food_key]
    presets = QTY_PRESETS_UNITS if food["unit"] else QTY_PRESETS_GRAMS
    unit_label = "" if food["unit"] else "غ"
    buttons = []
    row = []
    for q in presets:
        row.append(InlineKeyboardButton(f"{q}{unit_label}", callback_data=f"add|{food_key}|{q}"))
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("« رجوع", callback_data="back_food")])
    return InlineKeyboardMarkup(buttons)


# ============ Handlers: أوامر ============
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "أهلا 👋 أنا بوت التغذية ديالك.\n\n"
        "استعمل /add باش تزيد أكلة بالأزرار (أسهل طريقة) 👇\n"
        "أو اكتب مباشرة: `دجاج 200`\n\n"
        "أوامر مفيدة:\n"
        "/add → إضافة أكلة بالأزرار\n"
        "/today → ملخص اليوم\n"
        "/foods → لائحة الأطعمة المتوفرة\n"
        "/undo → حذف آخر أكلة\n"
        "/reset → مسح سجل اليوم"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


async def add_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("اختار الفئة:", reply_markup=categories_keyboard())


async def list_foods(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lines = ["📋 الأطعمة المتوفرة:\n"]
    for cat, items in CATEGORIES.items():
        lines.append(f"\n{cat}")
        for name, f in items.items():
            unit_label = "/وحدة" if f["unit"] else "/100غ"
            lines.append(f"  • {name} — {f['kcal']} سعرة {unit_label}")
    lines.append("\nمثال كتابة مباشرة: `دجاج 150` أو `بيضة 2`\nولا استعمل /add للأزرار.")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def today_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = load_data()
    entries = get_user_log(data, update.effective_user.id)
    if not entries:
        await update.message.reply_text("مازال ماكلتيش والو اليوم 🙂 جرب /add")
        return
    text = "📊 *ملخص اليوم*\n\n" + format_summary(entries)
    text += "\n\n🍽️ *الوجبات:*\n"
    for e in entries:
        text += f"• {e['name']} — {round(e['kcal'])} سعرة\n"
    await update.message.reply_text(text, parse_mode="Markdown")


async def undo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = load_data()
    entries = get_user_log(data, update.effective_user.id)
    if not entries:
        await update.message.reply_text("ماكاين والو نحيدو.")
        return
    removed = entries.pop()
    save_data(data)
    await update.message.reply_text(f"✅ تحيدات: {removed['name']}")


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = load_data()
    user_id = str(update.effective_user.id)
    day = today_key()
    if user_id in data and day in data[user_id]:
        data[user_id][day] = []
        save_data(data)
    await update.message.reply_text("🗑️ تمسح سجل اليوم بالكامل.")


# ============ Handlers: أزرار (Callback) ============
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data_str = query.data

    if data_str == "back_cat":
        await query.edit_message_text("اختار الفئة:", reply_markup=categories_keyboard())
        return

    if data_str == "back_food":
        category = context.user_data.get("last_category")
        if category:
            await query.edit_message_text(f"{category}\nاختار الطعام:", reply_markup=foods_keyboard(category))
        else:
            await query.edit_message_text("اختار الفئة:", reply_markup=categories_keyboard())
        return

    if data_str.startswith("cat|"):
        category = data_str.split("|", 1)[1]
        context.user_data["last_category"] = category
        await query.edit_message_text(f"{category}\nاختار الطعام:", reply_markup=foods_keyboard(category))
        return

    if data_str.startswith("food|"):
        food_key = data_str.split("|", 1)[1]
        food = FOODS[food_key]
        unit_label = "وحدة" if food["unit"] else "غرام"
        await query.edit_message_text(
            f"اختار الكمية ({unit_label}) لـ {food['display']}:",
            reply_markup=qty_keyboard(food_key),
        )
        return

    if data_str.startswith("add|"):
        _, food_key, qty_str = data_str.split("|")
        qty = float(qty_str)
        entry = calc_food(food_key, qty)

        data = load_data()
        entries = get_user_log(data, update.effective_user.id)
        entries.append(entry)
        save_data(data)

        t = totals_of(entries)
        msg = (
            f"✅ تزاد: {entry['name']} — {round(entry['kcal'])} سعرة "
            f"(ب{entry['p']:g} ك{entry['c']:g} د{entry['f']:g})\n\n"
            f"📊 مجموع اليوم: {round(t['kcal'])}/{TARGETS['kcal']} سعرة\n"
            f"ب{round(t['p'])}غ | ك{round(t['c'])}غ | د{round(t['f'])}غ\n\n"
            f"اكتب /add باش تزيد حاجة أخرى"
        )
        await query.edit_message_text(msg)
        return


# ============ Handler: كتابة نصية مباشرة ============
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip().lower()
    parts = text.split()

    if len(parts) != 2:
        await update.message.reply_text(
            "❓ ماشي فاهم. اكتب: `اسم_الطعام الكمية`\nمثال: `دجاج 200`\n\nولا استعمل /add للأزرار.",
            parse_mode="Markdown",
        )
        return

    food_name, qty_str = parts
    try:
        qty = float(qty_str)
    except ValueError:
        await update.message.reply_text("⚠️ الكمية خاصها تكون رقم. مثال: `دجاج 200`", parse_mode="Markdown")
        return

    entry = calc_food(food_name, qty)
    if not entry:
        await update.message.reply_text(
            f"⚠️ ماعرفتش '{food_name}'. شوف /foods للائحة، ولا استعمل /add للأزرار.",
            parse_mode="Markdown",
        )
        return

    data = load_data()
    entries = get_user_log(data, update.effective_user.id)
    entries.append(entry)
    save_data(data)

    t = totals_of(entries)
    msg = (
        f"✅ تزاد: {entry['name']} — {round(entry['kcal'])} سعرة "
        f"(ب{entry['p']:g} ك{entry['c']:g} د{entry['f']:g})\n\n"
        f"📊 مجموع اليوم: {round(t['kcal'])}/{TARGETS['kcal']} سعرة | "
        f"ب{round(t['p'])}غ ك{round(t['c'])}غ د{round(t['f'])}غ"
    )
    await update.message.reply_text(msg)


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("لازم تحط TELEGRAM_BOT_TOKEN فـ environment variables")

    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("add", add_menu))
    app.add_handler(CommandHandler("today", today_summary))
    app.add_handler(CommandHandler("foods", list_foods))
    app.add_handler(CommandHandler("undo", undo))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Bot starting...")
    app.run_polling()


if __name__ == "__main__":
    main()
