import os
import json
import random
import re
import threading
import subprocess
import requests
import g4f
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from ddgs import DDGS
from ctypes import windll, c_ulong, byref

try:
    import pyautogui
    PYAUTOGUI_AVAILABLE = True
except Exception:
    PYAUTOGUI_AVAILABLE = False

TOKEN = "сюда_вставь_свой_токен"
ADMIN_ID = 123456789  # ← замени на свой Telegram ID

REPLIT_DOMAIN = os.environ.get("REPLIT_DOMAINS", "").split(",")[0].strip()
MINI_APP_URL = f"https://{REPLIT_DOMAIN}/api/clicker" if REPLIT_DOMAIN else None

SAVE_FILE = "bot/clicker_data.json"


# ── Persistence ────────────────────────────────────────────────────────────────

def load_data():
    if os.path.exists(SAVE_FILE):
        with open(SAVE_FILE, "r") as f:
            return json.load(f)
    return {}


def save_data(data):
    with open(SAVE_FILE, "w") as f:
        json.dump(data, f)


clicker_data = load_data()
data_lock = threading.Lock()


def get_player(user_id):
    uid = str(user_id)
    if uid not in clicker_data:
        clicker_data[uid] = {
            "score": 0,
            "click_power": 1,
            "level": 1,
            "upgrade_cost": 10,
            "auto_level": 0,
            "auto_cost": 25,
        }
    return clicker_data[uid]


def save_player(user_id):
    with data_lock:
        save_data(clicker_data)


# ── Auto-clicker background thread ────────────────────────────────────────────

def auto_tick():
    while True:
        threading.Event().wait(1)
        with data_lock:
            for uid, p in clicker_data.items():
                if p["auto_level"] > 0:
                    p["score"] += p["auto_level"]
        save_data(clicker_data)


threading.Thread(target=auto_tick, daemon=True).start()


# ── Clicker UI ────────────────────────────────────────────────────────────────

def clicker_text(p):
    auto_str = f"🤖 Авто: +{p['auto_level']}/сек" if p["auto_level"] > 0 else "🤖 Авто: нет"
    return (
        f"🪙 *Монеты:* {p['score']}\n"
        f"⚡ *Сила клика:* {p['click_power']} (ур. {p['level']})\n"
        f"{auto_str}\n\n"
        f"_Нажимай кнопку и зарабатывай!_"
    )


def clicker_keyboard(p):
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("👆 Кликнуть", callback_data="click"),
        InlineKeyboardButton(f"⬆️ Улучшить клик ({p['upgrade_cost']} 🪙)", callback_data="upgrade"),
    )
    kb.add(
        InlineKeyboardButton(f"🤖 Авто-клик ({p['auto_cost']} 🪙)", callback_data="auto"),
        InlineKeyboardButton("📊 Статистика", callback_data="stats"),
    )
    if MINI_APP_URL:
        kb.add(
            InlineKeyboardButton("🎮 Открыть кликер", web_app=WebAppInfo(url=MINI_APP_URL)),
        )
    return kb


# ── AI & image helpers ────────────────────────────────────────────────────────

def generate_joke(chat_id, message_id):
    try:
        response = g4f.ChatCompletion.create(
            model=g4f.models.gpt_4,
            messages=[{
                "role": "user",
                "content": (
                    "Придумай один короткий смешной анекдот на русском языке. "
                    "Юмор должен быть тонким или слегка чёрным. "
                    "Отвечай только текстом анекдота, без вступлений и пояснений."
                ),
            }],
        )
        joke = response.strip() if isinstance(response, str) else str(response).strip()
        bot.send_message(chat_id, joke, reply_to_message_id=message_id)
    except Exception:
        bot.send_message(chat_id, "Не смог придумать шутку 😔 Попробуй ещё раз.", reply_to_message_id=message_id)


def translate_text(chat_id, message_id, text):
    try:
        response = g4f.ChatCompletion.create(
            model=g4f.models.gpt_4,
            messages=[{
                "role": "user",
                "content": (
                    f"Определи язык следующего текста и переведи его по правилу:\n"
                    f"- Если английский → дай два перевода: сначала на русский, потом на украинский.\n"
                    f"- Если русский → переведи на английский.\n"
                    f"- Если украинский → переведи на английский.\n"
                    f"Отвечай строго по формату, без лишних пояснений.\n\n"
                    f"Для английского:\n"
                    f"🇷🇺 Русский: <перевод>\n"
                    f"🇺🇦 Украинский: <перевод>\n\n"
                    f"Для русского или украинского:\n"
                    f"🇬🇧 English: <перевод>\n\n"
                    f"Текст: {text}"
                ),
            }],
        )
        result = response.strip() if isinstance(response, str) else str(response).strip()
        bot.send_message(chat_id, result, reply_to_message_id=message_id)
    except Exception:
        bot.send_message(chat_id, "😕 Не смог перевести, попробуй ещё раз.", reply_to_message_id=message_id)


def send_funny_image(chat_id, message_id, topic=None):
    try:
        query = f"funny meme {topic}" if topic else "funny meme random"
        with DDGS() as ddgs:
            results = list(ddgs.images(query, safesearch="moderate", max_results=20))
        if not results:
            bot.send_message(chat_id, "😕 Не нашёл картинки, попробуй позже.", reply_to_message_id=message_id)
            return
        random.shuffle(results)
        for result in results:
            url = result.get("image")
            if not url:
                continue
            try:
                resp = requests.get(url, timeout=5)
                if resp.status_code == 200 and "image" in resp.headers.get("Content-Type", ""):
                    bot.send_photo(chat_id, url, reply_to_message_id=message_id)
                    return
            except Exception:
                continue
        bot.send_message(chat_id, "😕 Не смог загрузить картинку.", reply_to_message_id=message_id)
    except Exception:
        bot.send_message(chat_id, "😕 Ошибка поиска, попробуй позже.", reply_to_message_id=message_id)


# ── Screenshot helper ─────────────────────────────────────────────────────────

def take_and_send_screenshot(chat_id, message_id):
    if not PYAUTOGUI_AVAILABLE:
        bot.send_message(chat_id, "😕 pyautogui не установлен или нет дисплея.", reply_to_message_id=message_id)
        return
    try:
        screenshot = pyautogui.screenshot()
        path = "screenshot.png"
        screenshot.save(path)
        with open(path, "rb") as photo:
            bot.send_photo(chat_id, photo, reply_to_message_id=message_id)
    except Exception as e:
        bot.send_message(chat_id, f"😕 Не смог сделать скриншот: {e}", reply_to_message_id=message_id)


# ── Volume helpers (встроенный Windows API, без pycaw) ───────────────────────

def set_volume(level):
    """Установить громкость 0-100"""
    vol = int(65535 * level / 100)
    windll.winmm.waveOutSetVolume(None, vol | (vol << 16))


def get_volume():
    """Получить текущую громкость 0-100"""
    vol = c_ulong()
    windll.winmm.waveOutGetVolume(None, byref(vol))
    left = vol.value & 0xFFFF
    return round(left / 65535 * 100)


# ── Admin check helper ────────────────────────────────────────────────────────

def is_admin(message):
    if message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "⛔ У тебя нет доступа к этой команде.")
        return False
    return True


# ── Bot init ──────────────────────────────────────────────────────────────────

bot = telebot.TeleBot(TOKEN)


# ── Command handlers ───────────────────────────────────────────────────────────

@bot.message_handler(commands=["start"])
def handle_start(message):
    bot.reply_to(
        message,
        f"Привет, {message.from_user.first_name}! Я многофункциональный бот.\n\n"
        "🎮 «кликер» — игра-кликер\n"
        "😂 «пошути» — анекдот от ИИ\n"
        "🌐 «переведи [текст]» — перевод\n"
        "🖼 «картинку» — смешная картинка\n"
        "🎲 «рандом» / «рандом 10-49» — случайное число\n"
        "🎲 /random или /random 1-100 — то же самое\n"
        "🖥 «экран» — скриншот рабочего стола\n"
        "🔇 «тихо» — выключить звук\n"
        "🔊 «громко» — максимальная громкость\n"
        "🔉 «громкость 50» — установить громкость (0-100)\n"
        "🔉 «громкость?» — узнать текущую громкость\n"
        "🔴 «выключить» — выключить ПК через 10 сек\n"
        "🔄 «перезагрузить» — перезагрузить ПК через 10 сек\n"
        "💤 «спать» — режим сна\n"
        "❌ «отмена выключения» — отменить выключение\n\n"
        "⚠️ Команды управления ПК доступны только админу.",
    )


@bot.message_handler(commands=["random"])
def handle_random_command(message):
    arg = message.text.partition(" ")[2].strip()
    match = re.match(r"^(\d+)-(\d+)$", arg)
    if match:
        a, b = int(match.group(1)), int(match.group(2))
        if a > b:
            a, b = b, a
        bot.reply_to(message, str(random.randint(a, b)))
    elif arg == "":
        bot.reply_to(message, str(random.randint(0, 1_000_000)))
    else:
        bot.reply_to(message, "Использование: /random или /random 10-49")


@bot.message_handler(func=lambda message: True)
def handle_message(message):
    text = message.text.strip()

    # ── Кликер ────────────────────────────────────────────────────────────────
    if re.match(r"^кликер$", text, re.IGNORECASE):
        p = get_player(message.from_user.id)
        bot.reply_to(
            message,
            clicker_text(p),
            parse_mode="Markdown",
            reply_markup=clicker_keyboard(p),
        )
        return

    # ── Шутка ─────────────────────────────────────────────────────────────────
    if re.match(r"^пошути$", text, re.IGNORECASE):
        sent = bot.reply_to(message, "⏳ Так-так, генерирую шутку, подожди пару секунд...")
        threading.Thread(target=generate_joke, args=(message.chat.id, sent.message_id), daemon=True).start()
        return

    # ── Перевод ───────────────────────────────────────────────────────────────
    match_translate = re.match(r"^переведи\s+(.+)$", text, re.IGNORECASE)
    if match_translate:
        to_translate = match_translate.group(1).strip()
        sent = bot.reply_to(message, "🌐 Перевожу...")
        threading.Thread(target=translate_text, args=(message.chat.id, sent.message_id, to_translate), daemon=True).start()
        return

    # ── Картинка ──────────────────────────────────────────────────────────────
    match_pic = re.match(r"^картинку(?:\s+(.+))?$", text, re.IGNORECASE)
    if match_pic:
        topic = match_pic.group(1)
        sent = bot.reply_to(message, "🔍 Ищу смешную картинку...")
        threading.Thread(target=send_funny_image, args=(message.chat.id, sent.message_id, topic), daemon=True).start()
        return

    # ── Скриншот ──────────────────────────────────────────────────────────────
    if re.match(r"^экран$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        sent = bot.reply_to(message, "🖥 Делаю скриншот...")
        threading.Thread(target=take_and_send_screenshot, args=(message.chat.id, sent.message_id), daemon=True).start()
        return

    # ── Громкость: выключить ──────────────────────────────────────────────────
    if re.match(r"^тихо$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        try:
            set_volume(0)
            bot.reply_to(message, "🔇 Звук выключен.")
        except Exception as e:
            bot.reply_to(message, f"😕 Ошибка: {e}")
        return

    # ── Громкость: максимум ───────────────────────────────────────────────────
    if re.match(r"^громко$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        try:
            set_volume(100)
            bot.reply_to(message, "🔊 Максимальная громкость!")
        except Exception as e:
            bot.reply_to(message, f"😕 Ошибка: {e}")
        return

    # ── Громкость: установить уровень ─────────────────────────────────────────
    match_vol = re.match(r"^громкость\s+(\d+)$", text, re.IGNORECASE)
    if match_vol:
        if not is_admin(message):
            return
        level = max(0, min(100, int(match_vol.group(1))))
        try:
            set_volume(level)
            bot.reply_to(message, f"🔉 Громкость установлена: {level}%")
        except Exception as e:
            bot.reply_to(message, f"😕 Ошибка: {e}")
        return

    # ── Громкость: узнать текущую ─────────────────────────────────────────────
    if re.match(r"^громкость\?$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        try:
            bot.reply_to(message, f"🔉 Текущая громкость: {get_volume()}%")
        except Exception as e:
            bot.reply_to(message, f"😕 Ошибка: {e}")
        return

    # ── Питание: выключить ────────────────────────────────────────────────────
    if re.match(r"^выключить$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        bot.reply_to(message, "🔴 Выключаю компьютер через 10 секунд...\nОтправь «отмена выключения» чтобы остановить.")
        subprocess.run(["shutdown", "/s", "/t", "10"])
        return

    # ── Питание: перезагрузить ────────────────────────────────────────────────
    if re.match(r"^перезагрузить$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        bot.reply_to(message, "🔄 Перезагружаю через 10 секунд...\nОтправь «отмена выключения» чтобы остановить.")
        subprocess.run(["shutdown", "/r", "/t", "10"])
        return

    # ── Питание: спящий режим ─────────────────────────────────────────────────
    if re.match(r"^спать$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        bot.reply_to(message, "💤 Перевожу в режим сна...")
        subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return

    # ── Питание: отмена выключения ────────────────────────────────────────────
    if re.match(r"^отмена выключения$", text, re.IGNORECASE):
        if not is_admin(message):
            return
        subprocess.run(["shutdown", "/a"])
        bot.reply_to(message, "✅ Выключение отменено!")
        return

    # ── Рандом с диапазоном ───────────────────────────────────────────────────
    match_range = re.match(r"^рандом\s+(\d+)-(\d+)$", text, re.IGNORECASE)
    if match_range:
        a, b = int(match_range.group(1)), int(match_range.group(2))
        if a > b:
            a, b = b, a
        bot.reply_to(message, str(random.randint(a, b)))
        return

    # ── Рандом без диапазона ──────────────────────────────────────────────────
    if re.match(r"^рандом$", text, re.IGNORECASE):
        bot.reply_to(message, str(random.randint(0, 1_000_000)))
        return

    # ── Эхо ───────────────────────────────────────────────────────────────────
    bot.reply_to(message, text)


# ── Clicker callback queries ───────────────────────────────────────────────────

@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    uid = call.from_user.id
    p = get_player(uid)

    if call.data == "click":
        is_crit = random.random() < 0.1
        earned = p["click_power"] * (2 if is_crit else 1)
        p["score"] += earned
        save_player(uid)
        crit_note = " 💥 КРИТ!" if is_crit else ""
        bot.answer_callback_query(call.id, f"+{earned} монет{crit_note}")

    elif call.data == "upgrade":
        if p["score"] >= p["upgrade_cost"]:
            p["score"] -= p["upgrade_cost"]
            p["click_power"] += 1
            p["level"] += 1
            p["upgrade_cost"] = int(p["upgrade_cost"] * 1.8)
            save_player(uid)
            bot.answer_callback_query(call.id, f"⬆️ Клик улучшен до {p['click_power']}!")
        else:
            bot.answer_callback_query(call.id, f"Нужно {p['upgrade_cost']} монет 😕", show_alert=True)
        return

    elif call.data == "auto":
        if p["score"] >= p["auto_cost"]:
            p["score"] -= p["auto_cost"]
            p["auto_level"] += 1
            p["auto_cost"] = int(p["auto_cost"] * 2)
            save_player(uid)
            bot.answer_callback_query(call.id, f"🤖 Авто-клик: +{p['auto_level']}/сек!")
        else:
            bot.answer_callback_query(call.id, f"Нужно {p['auto_cost']} монет 😕", show_alert=True)
        return

    elif call.data == "stats":
        bot.answer_callback_query(
            call.id,
            f"🪙 Монеты: {p['score']}\n"
            f"⚡ Клик: {p['click_power']} (ур. {p['level']})\n"
            f"🤖 Авто: {p['auto_level']}/сек\n"
            f"⬆️ След. улучшение: {p['upgrade_cost']}",
            show_alert=True,
        )
        return

    try:
        bot.edit_message_text(
            clicker_text(p),
            call.message.chat.id,
            call.message.message_id,
            parse_mode="Markdown",
            reply_markup=clicker_keyboard(p),
        )
    except Exception:
        pass


if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling()
