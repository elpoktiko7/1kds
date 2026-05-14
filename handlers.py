import time
import re
from datetime import datetime
from aiogram import Router, F, Bot
from aiogram.types import Message, ChatPermissions
from aiogram.filters import Command, CommandObject
import database as db
from config import SUPER_ADMIN

router = Router()

TIME_REGEX = re.compile(r"^(\d+)(m|h|w|mn|y)$")

# Список поддерживаемых префиксов для всех команд
ALLOWED_PREFIXES = ["/", "."]

def parse_duration(time_str: str) -> tuple[int, str]:
    match = TIME_REGEX.match(time_str.lower())
    if not match:
        return 0, ""
    
    value = int(match.group(1))
    unit = match.group(2)
    
    if unit == "m":
        return value * 60, f"{value} мин."
    elif unit == "h":
        return value * 3600, f"{value} ч."
    elif unit == "w":
        return value * 7 * 86400, f"{value} нед."
    elif unit == "mn":
        return value * 30 * 86400, f"{value} мес."
    elif unit == "y":
        return value * 365 * 86400, f"{value} г."
    return 0, ""

async def check_permission(user_id: int) -> bool:
    if user_id == SUPER_ADMIN:
        return True
    return await db.is_manager(user_id)

async def get_target_time_reason(message: Message, command: CommandObject, has_time: bool = False) -> tuple[int | None, str | None, int, str, str]:
    duration_sec = 0
    duration_text = "постоянно"
    reason = "Не указана"
    target_id = None
    target_name = None
    
    args_list = command.args.split() if command.args else []

    if message.reply_to_message:
        user = message.reply_to_message.from_user
        await db.save_user(user.username, user.id)
        target_id = user.id
        target_name = user.full_name
        
        if args_list:
            if has_time and TIME_REGEX.match(args_list[0]):
                duration_sec, duration_text = parse_duration(args_list[0])
                if len(args_list) > 1:
                    reason = " ".join(args_list[1:])
            else:
                reason = " ".join(args_list)
                
    elif args_list:
        if args_list[0].startswith("@"):
            username = args_list[0]
            target_id = await db.get_user_id_by_username(username)
            target_name = username
            
            if target_id and len(args_list) > 1:
                if has_time and TIME_REGEX.match(args_list[1]):
                    duration_sec, duration_text = parse_duration(args_list[1])
                    if len(args_list) > 2:
                        reason = " ".join(args_list[2:])
                else:
                    reason = " ".join(args_list[1:])
            elif not target_id:
                await message.reply(f"❌ Я еще не видел пользователя {username} в базах. Не могу узнать его ID.")
                return None, None, 0, "", ""

    if not target_id:
        await message.reply("❌ Ошибка: ответьте на сообщение или укажите @username.")
        
    return target_id, target_name, duration_sec, duration_text, reason

# --- ОБРАБОТЧИК КОМАНДЫ СТАРТ В ЛС ---

@router.message(Command("start", "старт", "help", "помощь", prefix=ALLOWED_PREFIXES))
async def start_command(message: Message):
    # Если команда отправлена в личные сообщения боту
    if message.chat.type == "private":
        welcome_text = (
            f"👋 **Привет, {message.from_user.first_name}!**\n"
            f"Я бот для модерации чатов и управления сетями групп.\n\n"
            f"📋 **Список актуальных команд (работают с префиксами / или .):**\n\n"
            f"👑 **Администрирование:**\n"
            f"• `/managers` (`.менеджеры`) — Список менеджеров бота.\n"
            f"• `/add_manager [ID]` — Добавить менеджера (только для Создателя).\n\n"
            f"🤫 **Мут (Ограничение текста/медиа):**\n"
            f"• `/mute [время] [причина]` (`.мут`) — Замутить (Пример: `.мут 2h Спам`).\n"
            f"  _Суффиксы времени: m - мин, h - часы, w - недели, mn - мес, y - года_\n"
            f"• `/unmute` (`.размут`) — Снять ограничения.\n\n"
            f"🔴 **Бан (Блокировка):**\n"
            f"• `/ban [причина]` (`.бан`) — Забанить навсегда.\n"
            f"• `/unban` (`.разбан`) — Разбанить пользователя.\n\n"
            f"⚠️ **Варны (Предупреждения):**\n"
            f"• `/warn [причина]` (`.варн`) — Выдать варн (3 варна = автобан).\n"
            f"• `/unwarn` (`.анварн`) — Снять один варн.\n\n"
            f"🕸️ **Сетки чатов и Глобальные баны:**\n"
            f"• `/create_grid [название]` — Привязать текущую группу к сетке чатов.\n"
            f"• `/gban [причина]` (`.гбан`) — Забанить пользователя во ВСЕХ чатах сетки.\n"
            f"• `/gunban` (`.глоразбан`) — Разбанить пользователя во ВСЕХ чатах сетки.\n\n"
            f"📋 **Информация и настройки:**\n"
            f"• `/history` (`.история`, `.варны`) — Посмотреть логи нарушений пользователя.\n"
            f"• `/set_trigger [слово] | [ответ]` (`.триггер`) — Настроить автоответ на фразу."
        )
        await message.reply(welcome_text, parse_mode="Markdown")
    else:
        # Если команду ввели в группе, бот может просто подсказать, что команды нужно смотреть в ЛС
        await message.reply("📬 Полный список команд доступен в моих личных сообщениях!")

# --- УПРАВЛЕНИЕ МЕНЕДЖЕРАМИ ---

@router.message(Command("add_manager", "добавить_менеджера", prefix=ALLOWED_PREFIXES))
async def add_manager_cmd(message: Message, command: CommandObject):
    if message.from_user.id != SUPER_ADMIN:
        return await message.reply("❌ Доступно только главному админу.")
    if not command.args or not command.args.isdigit():
        return await message.reply("📝 Использование: /add_manager ID или .add_manager ID")
    
    new_id = int(command.args)
    await db.add_manager(new_id)
    await message.reply(f"✅ Пользователь {new_id} добавлен в менеджеры бота.")

@router.message(Command("managers", "менеджеры", "админы", prefix=ALLOWED_PREFIXES))
async def list_managers(message: Message, bot: Bot):
    if not await check_permission(message.from_user.id):
        return

    creator_text = f"👑 **Главный администратор:**\n• ID: `{SUPER_ADMIN}`"
    try:
        creator_member = await message.chat.get_member(user_id=SUPER_ADMIN)
        creator_text = f"👑 **Главный администратор:**\n• [{creator_member.user.full_name}](tg://user?id={SUPER_ADMIN}) (ID: `{SUPER_ADMIN}`)"
    except Exception:
        pass

    manager_ids = await db.get_all_managers()
    
    managers_text = "\n\n🛠 **Менеджеры бота:**"
    if not manager_ids:
        managers_text += "\n_Список пуст_"
    else:
        for m_id in manager_ids:
            try:
                member = await message.chat.get_member(user_id=m_id)
                managers_text += f"\n• [{member.user.full_name}](tg://user?id={m_id}) (ID: `{m_id}`)"
            except Exception:
                managers_text += f"\n• Пользователь ID: `{m_id}`"

    full_response = creator_text + managers_text
    await message.reply(full_response, parse_mode="Markdown")

# --- БЛОКИРОВКА / МУТ / ВАРН ---

@router.message(Command("ban", "бан", prefix=ALLOWED_PREFIXES))
async def ban_user(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, reason = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    await message.chat.ban(user_id=target_id)
    await db.log_punishment(message.chat.id, target_id, "ban", reason, "permanent", int(time.time()))
    await message.reply(f"🔴 Пользователь {target_name} забанен.\n📝 Причина: {reason}")

@router.message(Command("mute", "мут", prefix=ALLOWED_PREFIXES))
async def mute_user(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, duration_sec, duration_text, reason = await get_target_time_reason(message, command, has_time=True)
    if not target_id: return
    
    if duration_sec == 0:
        duration_sec = 600
        duration_text = "10 мин. (авто)"
            
    until_timestamp = int(time.time()) + duration_sec
    
    await message.chat.restrict(
        user_id=target_id,
        permissions=ChatPermissions(
            can_send_messages=False, can_send_audios=False, can_send_documents=False,
            can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
            can_send_voice_notes=False, can_send_other_messages=False
        ),
        until_date=until_timestamp
    )
    await db.log_punishment(message.chat.id, target_id, "mute", reason, duration_text, int(time.time()))
    await message.reply(f"🤫 {target_name} замучен на {duration_text}\n📝 Причина: {reason}")

@router.message(Command("warn", "варн", prefix=ALLOWED_PREFIXES))
async def warn_user(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, reason = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    chat_id = message.chat.id
    count = await db.add_warn(chat_id, target_id, reason, "permanent", int(time.time()))
    
    if count >= 3:
        await message.chat.ban(user_id=target_id)
        await db.reset_warns(chat_id, target_id)
        await db.log_punishment(chat_id, target_id, "ban", "Автобан за 3 варна", "permanent", int(time.time()))
        await message.reply(f"💥 {target_name} получил 3-й варн и был забанен.\nПоследняя причина: {reason}")
    else:
        await message.reply(f"⚠️ {target_name} получил варн [{count}/3].\n📝 Причина: {reason}")

# --- СНЯТИЕ НАКАЗАНИЙ ---

@router.message(Command("unban", "разбан", "анбан", prefix=ALLOWED_PREFIXES))
async def unban_user(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, _ = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    await message.chat.unban(user_id=target_id, only_if_banned=True)
    await message.reply(f"🟢 Пользователь {target_name} успешно разбанен.")

@router.message(Command("unmute", "размут", "анмут", prefix=ALLOWED_PREFIXES))
async def unmute_user(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, _ = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    await message.chat.restrict(
        user_id=target_id,
        permissions=ChatPermissions(
            can_send_messages=True, can_send_audios=True, can_send_documents=True,
            can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
            can_send_voice_notes=True, can_send_other_messages=True, 
            can_add_web_page_previews=True, can_invite_users=True
        )
    )
    await message.reply(f"🔊 С пользователя {target_name} сняты ограничения (размучен).")

@router.message(Command("unwarn", "анварн", "снять_варн", "снятьварн", prefix=ALLOWED_PREFIXES))
async def unwarn_user(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, _ = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    current_warns = await db.remove_warn(message.chat.id, target_id)
    await message.reply(f"✅ С пользователя {target_name} снят один варн. Текущее количество: [{current_warns}/3].")

# --- СЕТКИ ЧАТОВ, ГЛОБАЛЬНЫЙ БАН И РАЗБАН ---

@router.message(Command("create_grid", "создать_сетку", prefix=ALLOWED_PREFIXES))
async def create_grid_cmd(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    if not command.args:
        return await message.reply("📝 Использование: /create_grid НАЗВАНИЕ или .create_grid НАЗВАНИЕ")
    
    grid_name = command.args.strip()
    await db.add_to_grid(message.chat.id, grid_name)
    await message.reply(f"🕸 Этот чат успешно привязан к сетке '{grid_name}'.")

@router.message(Command("gban", "гбан", prefix=ALLOWED_PREFIXES))
async def global_ban(message: Message, command: CommandObject, bot: Bot):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, reason = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    current_chat = message.chat.id
    grids = await db.get_chat_grids(current_chat)
    if not grids:
        return await message.reply("❌ Этот чат не привязан ни к одной сетке.")
    
    banned_count = 0
    for grid_name in grids:
        chat_ids = await db.get_chats_in_grid(grid_name)
        for c_id in chat_ids:
            try:
                await bot.ban_chat_member(chat_id=c_id, user_id=target_id)
                await db.log_punishment(c_id, target_id, "gban", reason, "permanent", int(time.time()))
                banned_count += 1
            except Exception:
                continue
                
    await message.reply(f"🌐 Глобальный бан! {target_name} заблокирован в {banned_count} чатах сетки.\n📝 Причина: {reason}")

@router.message(Command("gunban", "гразбан", "глоразбан", prefix=ALLOWED_PREFIXES))
async def global_unban(message: Message, command: CommandObject, bot: Bot):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, _ = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    current_chat = message.chat.id
    grids = await db.get_chat_grids(current_chat)
    if not grids:
        return await message.reply("❌ Этот чат не привязан ни к одной сетке.")
        
    unbanned_count = 0
    for grid_name in grids:
        chat_ids = await db.get_chats_in_grid(grid_name)
        for c_id in chat_ids:
            try:
                await bot.unban_chat_member(chat_id=c_id, user_id=target_id, only_if_banned=True)
                unbanned_count += 1
            except Exception:
                continue
                
    await message.reply(f"🌐 Глобальный разбан! {target_name} амнистирован в {unbanned_count} чатах сетки.")

# --- ПРОСМОТР ИСТОРИИ И ПРИЧИН НАКАЗАНИЙ ---

@router.message(Command("history", "история", "варны", "warns", "причины", prefix=ALLOWED_PREFIXES))
async def show_history(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    target_id, target_name, _, _, _ = await get_target_time_reason(message, command, has_time=False)
    if not target_id: return
    
    local_logs = await db.get_chat_history(message.chat.id, target_id)
    
    grids = await db.get_chat_grids(message.chat.id)
    grid_logs = []
    if grids:
        grid_chats = []
        for g_name in grids:
            grid_chats.extend(await db.get_chats_in_grid(g_name))
        grid_chats = list(set(grid_chats))
        grid_logs = await db.get_grid_history(grid_chats, target_id)

    type_trans = {"mute": "🤫 МУТ", "ban": "🔴 БАН", "warn": "⚠️ ВАРН", "gban": "🌐 ГЛОБ.БАН"}

    text = f"📋 **История наказаний пользователя {target_name}**\n\n"
    text += "🔹 **В этом чате:**\n"
    
    if not local_logs:
        text += "   Записи не найдены (чист)\n"
    else:
        for p_type, reason, duration, ts in local_logs[:10]:
            dt = datetime.fromtimestamp(ts).strftime('%d.%m.%Y %H:%M')
            text += f"  • [{dt}] {type_trans.get(p_type, p_type)} на {duration} | Причина: {reason}\n"
            
    if grids:
        text += f"\n🕸 **По всей сетке чатов ({', '.join(grids)}):**\n"
        if not grid_logs:
            text += "   Записи не найдены (чист)\n"
        else:
            for p_type, reason, duration, ts, c_id in grid_logs[:10]:
                dt = datetime.fromtimestamp(ts).strftime('%d.%m.%Y %H:%M')
                text += f"  • Чат ID: `{c_id}` | [{dt}] {type_trans.get(p_type, p_type)} ({duration}) | Причина: {reason}\n"

    await message.reply(text, parse_mode="Markdown")

# --- ТРИГГЕРЫ НА СЛОВА ---

@router.message(Command("set_trigger", "триггер", prefix=ALLOWED_PREFIXES))
async def set_trigger_cmd(message: Message, command: CommandObject):
    if not await check_permission(message.from_user.id): return
    if not command.args or " | " not in command.args:
        return await message.reply("📝 Использование: /триггер СЛОВО | ОТВЕТ или .триггер СЛОВО | ОТВЕТ")
    
    word, action = command.args.split(" | ", 1)
    await db.set_trigger(message.chat.id, word.strip().lower(), action.strip())
    await message.reply(f"✅ Триггер на '{word}' сохранен.")

# --- СБОР USER_ID И ОБРАБОТКА ТЕКСТА ---

@router.message(F.text)
async def check_text(message: Message):
    if message.from_user.username:
        await db.save_user(message.from_user.username, message.from_user.id)
        
    chat_id = message.chat.id
    text = message.text.lower()
    
    triggers = await db.get_triggers(chat_id)
    for word, response in triggers.items():
        if word in text:
            await message.reply(response)
            break
