import os
import random
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
import telebot
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN")
bot = telebot.TeleBot(TOKEN)
ADMIN_ID = 8182873186

# Сюда автоматически сохранится песня, когда вы просто перешлёте её боту в личку!
WIN_MUSIC_ID ="AwACAgIAAxkDAAIK2WsiLVdvRgYwhLc0vz7lwYV6LVsMAAL3wAACZxYRSaoDGugMQfOVPQQ"

games = {}

LOTO_NAMES = {
    1: "кол", 11: "барабанные палочки", 13: "чёртова дюжина",
    22: "гуси-лебеди", 44: "стульчики", 55: "перчатки",
    66: "валенки", 77: "топорики", 88: "бабушка", 90: "дедушка"
}

def get_room_id(chat_id):
    return "global_room" if chat_id > 0 else chat_id

def get_game(chat_id):
    room_id = get_room_id(chat_id)
    if room_id not in games:
        games[room_id] = {
            "mode": "bingo",
            "drawn": [],
            "cards": {},
            "auto": False,
            "stage": 1,
            "finished": False,
            "last_msgs": {},
            "last_music": {}
        }
    return games[room_id]

def main_keyboard(mode="bingo", is_admin=True):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    if mode == "bingo":
        markup.row("🎟 Взять карточку")
        if is_admin:
            markup.row("▶️ Авто-игра", "⏹ Стоп авто")
            markup.row("🎱 Следующее число", "🔄 Новая игра")
    else:
        markup.row("🛢 Взять карточку лото")
        if is_admin:
            markup.row("▶️ Авто-бочонки", "⏹ Стоп авто")
            markup.row("🛢 Достать бочонок", "🔄 Новая игра")
    if is_admin:
        markup.row("🔀 Сменить режим (Бинго / Бочонки)")
    return markup

def gen_bingo_card():
    ranges = [range(1, 16), range(16, 31), range(31, 46), range(46, 61), range(61, 76)]
    cols = [random.sample(r, 5) for r in ranges]
    grid = [[cols[c][r] for c in range(5)] for r in range(5)]
    grid[2][2] = "⭐"
    return grid

def gen_loto_card():
    nums = random.sample(range(1, 91), 15)
    grid = [sorted(nums[i*5:(i+1)*5]) for i in range(3)]
    return grid

def build_bingo_kb(card, marked):
    kb = types.InlineKeyboardMarkup(row_width=5)
    kb.add(*[types.InlineKeyboardButton(l, callback_data="ignore") for l in "BINGO"])
    for r in range(5):
        row = []
        for c in range(5):
            val = card[r][c]
            txt = "⭐" if val == "⭐" else ("✅" if (r, c) in marked else str(val))
            row.append(types.InlineKeyboardButton(txt, callback_data=f"b_{r}_{c}"))
        kb.add(*row)
    kb.add(types.InlineKeyboardButton("🎉 БИНГО!", callback_data="claim_bingo"))
    return kb

def build_loto_kb(card, marked):
    kb = types.InlineKeyboardMarkup(row_width=5)
    for r in range(3):
        row = []
        for c in range(5):
            val = card[r][c]
            txt = "✅" if (r, c) in marked else str(val)
            row.append(types.InlineKeyboardButton(txt, callback_data=f"l_{r}_{c}"))
        kb.add(*row)
    kb.add(types.InlineKeyboardButton("🙋 Заявить", callback_data="claim_loto"))
    return kb

# Позволяет админу просто переслать любую песню боту, чтобы сделать её победной
@bot.message_handler(content_types=["audio", "voice"])
def save_win_music(message):
    global WIN_MUSIC_ID
    if message.from_user.id == ADMIN_ID:
        if message.voice:
            WIN_MUSIC_ID = message.voice.file_id
        else:
            file_info = bot.get_file(message.audio.file_id)
            downloaded = bot.download_file(file_info.file_path)
            sent_voice = bot.send_voice(message.chat.id, downloaded)
            WIN_MUSIC_ID = sent_voice.voice.file_id

        bot.reply_to(
            message,
            f"🎵 Песня переведена в голосовое и сохранена! Вставь этот код в 14-ю строку (`WIN_MUSIC_ID`), чтобы не сбрасывалось:\n\n`{WIN_MUSIC_ID}`",
            parse_mode="Markdown"
        )


def stop_music(chat_id):
    room_id = get_room_id(chat_id)
    game = get_game(chat_id)
    recipients = (set(game["cards"].keys()) | {ADMIN_ID}) if room_id == "global_room" else {chat_id}
    for uid in recipients:
        if uid in game.get("last_music", {}):
            try:
                bot.delete_message(uid, game["last_music"][uid])
            except Exception:
                pass
    game["last_music"] = {}

def broadcast(chat_id, text, parse_mode=None, replace_last=False, send_music=False):
    room_id = get_room_id(chat_id)
    game = get_game(chat_id)
    game.setdefault("last_msgs", {})
    game.setdefault("last_music", {})

    if replace_last:
        stop_music(chat_id)

    recipients = (set(game["cards"].keys()) | {ADMIN_ID}) if room_id == "global_room" else {chat_id}

    for uid in recipients:
        if replace_last and uid in game["last_msgs"]:
            try:
                bot.delete_message(uid, game["last_msgs"][uid])
            except Exception:
                pass

        try:
            sent = bot.send_message(uid, text, parse_mode=parse_mode)
            if replace_last:
                game["last_msgs"][uid] = sent.message_id
        except Exception:
            pass

        if send_music and WIN_MUSIC_ID:
            try:
                audio_msg = bot.send_voice(uid, WIN_MUSIC_ID)
                game["last_music"][uid] = audio_msg.message_id
            except Exception:
                pass

@bot.message_handler(commands=["start"])
@bot.message_handler(func=lambda m: m.text == "🔀 Сменить режим (Бинго / Бочонки)")
def choose_mode(message):
    game = get_game(message.chat.id)
    if message.from_user.id != ADMIN_ID:
        bot.send_message(
            message.chat.id,
            "🎮 Добро пожаловать в игру! Нажми кнопку ниже, чтобы взять карточку:",
            reply_markup=main_keyboard(game["mode"], is_admin=False)
        )
        return

    kb = types.InlineKeyboardMarkup()
    kb.add(
        types.InlineKeyboardButton("🎱 Классическое Бинго", callback_data="mode_bingo"),
        types.InlineKeyboardButton("🛢 Бочонки (Лото)", callback_data="mode_loto")
    )
    bot.send_message(message.chat.id, "Выбери режим игры:", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("mode_"))
def set_mode(call):
    if call.from_user.id != ADMIN_ID:
        bot.answer_callback_query(call.id, "⛔ Выбирать игру может только ведущий!", show_alert=True)
        return

    stop_music(call.message.chat.id)
    mode = call.data.split("_")[1]
    room_id = get_room_id(call.message.chat.id)
    games[room_id] = {
        "mode": mode, "drawn": [], "cards": {}, "auto": False, "stage": 1, "finished": False, "last_msgs": {}, "last_music": {}
    }
    if mode == "bingo":
        text = (
            "Привет! 🎱 Это бинго.\n\n"
            "1. Нажми «🎟 Взять карточку».\n"
            "2. Ведущий запускает числа кнопкой или /next.\n"
            "3. Нажимай на выпавшие числа в карточке.\n"
            "4. Собрал линию — жми «🎉 БИНГО!»"
        )
    else:
        text = (
            "🛢 Режим: Русское лото (Бочонки)!\n\n"
            "📌 Как играть:\n"
            "1. Ты получаешь карточку: 3 строки по 5 чисел.\n"
            "2. Бот достаёт бочонки с числами.\n"
            "3. Если такое число есть у тебя — нажми на него ✅\n"
            "4. Закрыл(а) нужное — жми «🙋 Заявить».\n\n"
            "🏆 Три приза по очереди:\n"
            "🥉 первый, кто закрыл одну строку\n"
            "🥈 первый, кто закрыл две строки\n"
            "🥇 первый, кто закрыл всю карточку"
        )
    bot.send_message(call.message.chat.id, text, reply_markup=main_keyboard(mode, is_admin=True))
    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda m: m.text == "🎟 Взять карточку")
def give_bingo(message):
    game = get_game(message.chat.id)
    if game.get("mode") != "bingo":
        bot.reply_to(message, "⛔ Сейчас ведущий выбрал другую игру! Нажми /start, чтобы обновить кнопку.")
        return

    card = gen_bingo_card()
    marked = {(2, 2)}
    game["cards"][message.from_user.id] = {"grid": card, "marked": marked}
    bot.send_message(message.chat.id, "🎟 Твоя карточка! Жди выпадения чисел.", reply_markup=build_bingo_kb(card, marked))

@bot.message_handler(func=lambda m: m.text == "🛢 Взять карточку лото")
def give_loto(message):
    game = get_game(message.chat.id)
    if game.get("mode") != "loto":
        bot.reply_to(message, "⛔ Сейчас ведущий выбрал другую игру! Нажми /start, чтобы обновить кнопку.")
        return

    card = gen_loto_card()
    marked = set()
    game["cards"][message.from_user.id] = {"grid": card, "marked": marked}
    bot.send_message(message.chat.id, "🛢 Твоя карточка лото!", reply_markup=build_loto_kb(card, marked))

def draw_step(chat_id):
    game = get_game(chat_id)
    if game.get("finished"):
        game["auto"] = False
        return

    max_num = 75 if game["mode"] == "bingo" else 90
    available = list(set(range(1, max_num + 1)) - set(game["drawn"]))
    if not available:
        game["auto"] = False
        broadcast(chat_id, "Все числа уже выпали!", replace_last=True)
        return

    num = random.choice(available)
    game["drawn"].append(num)

    if game["mode"] == "bingo":
        letter = "BINGO"[(num - 1) // 15]
        broadcast(chat_id, f"🎱 Выпало число: {letter}-{num}", replace_last=True)
    else:
        last_three = game["drawn"][-3:][::-1]
        lines = []
        for n in last_three:
            alias = f" — «{LOTO_NAMES[n]}»" if n in LOTO_NAMES else ""
            lines.append(f"🛢 {n}{alias}")
        stages = {1: "🥉 Одна строка", 2: "🥈 Две строки", 3: "🥇 Вся карточка"}
        msg = (
            "🛢 Бочонки из мешка:\n\n" +
            "\n".join(lines) +
            f"\n\nВыпало: {len(game['drawn'])} из 90\n"
            f"Сейчас разыгрываем: {stages.get(game['stage'], '🥇 Вся карточка')}"
        )
        broadcast(chat_id, msg, replace_last=True)

@bot.message_handler(commands=["next"])
@bot.message_handler(func=lambda m: m.text in ["🎱 Следующее число", "🛢 Достать бочонок"])
def manual_draw(message):
    if message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "⛔ Управлять игрой может только ведущий!")
        return

    draw_step(message.chat.id)

@bot.message_handler(func=lambda m: m.text in ["▶️ Авто-игра", "▶️ Авто-бочонки"])
def auto_on(message):
    if message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "⛔ Управлять игрой может только ведущий!")
        return
    game = get_game(message.chat.id)
    if game["auto"]:
        return
    game["auto"] = True
    bot.send_message(message.chat.id, "▶️ Авто-режим запущен (каждые 10 сек).")

    def loop():
        while get_game(message.chat.id)["auto"]:
            draw_step(message.chat.id)
            time.sleep(10)

    threading.Thread(target=loop, daemon=True).start()

@bot.message_handler(func=lambda m: m.text == "⏹ Стоп авто")
def auto_off(message):
    if message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "⛔ Управлять игрой может только ведущий!")
        return

    get_game(message.chat.id)["auto"] = False
    bot.send_message(message.chat.id, "⏹ Авто-режим остановлен.")

@bot.message_handler(func=lambda m: m.text == "🔄 Новая игра")
def reset_game(message):
    if message.from_user.id != ADMIN_ID:
        bot.reply_to(message, "⛔ Управлять игрой может только ведущий!")
        return

    stop_music(message.chat.id)
    room_id = get_room_id(message.chat.id)
    mode = get_game(message.chat.id)["mode"]
    games[room_id] = {"mode": mode, "drawn": [], "cards": {}, "auto": False, "stage": 1, "finished": False, "last_msgs": {}, "last_music": {}}
    broadcast(message.chat.id, "🔄 Игра сброшена! Берите новые карточки.")

@bot.callback_query_handler(func=lambda c: c.data.startswith(("b_", "l_")))
def mark_cell(call):
    game = get_game(call.message.chat.id)
    user = game["cards"].get(call.from_user.id)
    if not user:
        bot.answer_callback_query(call.id, "Сначала возьми карточку!")
        return

    prefix, r, c = call.data.split("_")
    r, c = int(r), int(c)
    val = user["grid"][r][c]

    if val != "⭐" and val not in game["drawn"]:
        bot.answer_callback_query(call.id, f"Число {val} ещё не выпадало!", show_alert=True)
        return

    user["marked"].add((r, c))
    kb = build_bingo_kb(user["grid"], user["marked"]) if prefix == "b" else build_loto_kb(user["grid"], user["marked"])
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=kb)
    bot.answer_callback_query(call.id)

@bot.callback_query_handler(func=lambda c: c.data == "claim_loto")
def check_loto(call):
    game = get_game(call.message.chat.id)
    if game.get("finished"):
        bot.answer_callback_query(call.id, "Игра уже окончена! Ждите новую.")
        return

    user = game["cards"].get(call.from_user.id)
    if not user:
        return
    closed_rows = sum(1 for r in range(3) if all((r, c) in user["marked"] for c in range(5)))
    need = game["stage"]
    if closed_rows >= need:
        names = {1: "одну строку 🥉", 2: "две строки 🥈", 3: "всю карточку 🥇"}
        if game["stage"] < 3:
            game["stage"] += 1
        else:
            game["auto"] = False
            game["finished"] = True

        broadcast(
            call.message.chat.id,
            f"🎉 {call.from_user.first_name} первым закрыл(а) {names[need]}!",
            send_music=True
        )
        if game["finished"]:
            broadcast(call.message.chat.id, "🏆 Все призы разыграны! Ведущий может нажать «🔄 Новая игра».")
        bot.answer_callback_query(call.id)
    else:
        bot.answer_callback_query(call.id, f"Пока закрыто строк: {closed_rows}, а нужно: {need}!", show_alert=True)

@bot.callback_query_handler(func=lambda c: c.data == "claim_bingo")
def check_bingo(call):
    game = get_game(call.message.chat.id)
    if game.get("finished"):
        bot.answer_callback_query(call.id, "Игра уже окончена! Ждите новую.")
        return

    user = game["cards"].get(call.from_user.id)
    if not user:
        return
    m = user["marked"]
    win = (
        any(all((r, c) in m for c in range(5)) for r in range(5)) or
        any(all((r, c) in m for r in range(5)) for c in range(5)) or
        all((i, i) in m for i in range(5)) or
        all((i, 4 - i) in m for i in range(5))
    )
    if win:
        game["auto"] = False
        game["finished"] = True
        broadcast(
            call.message.chat.id,
            f"🎉 БИНГО! Победил(а) {call.from_user.first_name}!",
            send_music=True
        )
        bot.answer_callback_query(call.id)
    else:
        bot.answer_callback_query(call.id, "❌ Бинго пока не собрано!", show_alert=True)

class DummyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), DummyHandler).serve_forever()

threading.Thread(target=keep_alive, daemon=True).start()

if __name__ == "__main__":
    bot.infinity_polling()


