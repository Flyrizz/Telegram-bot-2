
import logging
import re
import pyotp
from aiogram import Bot, Dispatcher, Router, F
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.state import StatesGroup, State
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.client.default import DefaultBotProperties

def build_account_groups(user_id: int):
    accounts = account_history.get(user_id, [])
    groups = []
    for i in range(0, len(accounts), 10):
        group_index = i // 10 + 1
        group_label = f"📁 Группа {group_index} ({i+1}-{min(i+10, len(accounts))})"
        groups.append((group_label, f"group:{group_index}"))
    return groups

logging.basicConfig(level=logging.INFO)

class SelectAccounts(StatesGroup):
    waiting_for_accounts = State()

bot = Bot(
    token="7390060053:AAFGnUuzJN9QVfbKQE-HJt2FBb0JdcchwU8",
    default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN)
)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)
router = Router()

account_history = {}
message_links = {}

@router.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer("Привет! Используй команду /select чтобы загрузить аккаунты.")

@router.message(Command("select"))
async def cmd_select(message: Message, state: FSMContext):
    await message.answer("""Отправь мне аккаунты в формате:
email|password|username|country|authenticator""")
    await state.set_state(SelectAccounts.waiting_for_accounts)

@router.message(Command("accounts"))
async def cmd_show_accounts(message: Message):
    user_id = message.from_user.id
    if user_id not in account_history or not account_history[user_id]:
        await message.answer("У вас нет сохранённых аккаунтов.")
        return

    builder = InlineKeyboardBuilder()
    for label, cb_data in build_account_groups(user_id):
        builder.button(text=label, callback_data=cb_data)
    await message.answer("Выберите группу аккаунтов:", reply_markup=builder.as_markup())

@router.callback_query(F.data.startswith("group:"))
async def show_account_group(callback_query: CallbackQuery):
    user_id = callback_query.from_user.id
    group_index = int(callback_query.data.split(":")[1]) - 1
    accounts = account_history.get(user_id, [])
    start = group_index * 10
    end = start + 10
    selected = accounts[start:end]

    builder = InlineKeyboardBuilder()
    for i in range(len(selected)):
        builder.button(text=f"📂 Аккаунт {start + i + 1}", callback_data=f"details:{start + i}")
    await callback_query.message.answer(f"Аккаунты {start+1}–{min(end, len(accounts))}:", reply_markup=builder.as_markup())
    await callback_query.answer()

@router.message(SelectAccounts.waiting_for_accounts)
async def handle_account_upload(message: Message, state: FSMContext):
    text = message.text.strip()
    if text.startswith("/"):
        await message.answer("Это команда, а не список аккаунтов.")
        return

    lines = [line.strip() for line in text.splitlines() if "|" in line]
    valid = []
    for line in lines:
        parts = line.split("|")
        if len(parts) == 5:
            email, password, username, country, auth = parts
            valid.append(f"{password}|{username}|{auth}")

    if not valid:
        await message.answer("Нет валидных аккаунтов.")
        await state.clear()
        return

    user_id = message.from_user.id
    if user_id not in account_history:
        account_history[user_id] = []

    account_history[user_id].extend(valid)

    builder = InlineKeyboardBuilder()
    for label, cb_data in build_account_groups(user_id):
        builder.button(text=label, callback_data=cb_data)
    await message.answer("Обновлён список аккаунтов. Выберите группу:", reply_markup=builder.as_markup())
    await state.clear()

@router.callback_query(F.data.startswith("details:"))
async def show_account(callback_query: CallbackQuery):
    user_id = callback_query.from_user.id
    index = int(callback_query.data.split(":")[1])

    if user_id not in account_history or index >= len(account_history[user_id]):
        await callback_query.answer("Нет такого аккаунта.", show_alert=True)
        return

    password, username, auth = account_history[user_id][index].split("|")
    text = f"""*Аккаунт {index + 1}:*
Пароль: `{password}`
Username: `{username}`
Authenticator: `{auth}`"""

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔑 Пароль", callback_data=f"copy:password:{password}")],
        [InlineKeyboardButton(text="👤 Username", callback_data=f"copy:username:{username}")],
        [InlineKeyboardButton(text="🔐 Authenticator", callback_data=f"copy:auth:{auth}")],
        [InlineKeyboardButton(text="📥 Получить код", callback_data=f"totp:{index}")],
        [InlineKeyboardButton(text="🗑️ Удалить", callback_data=f"delete:{index}:{callback_query.message.message_id}")]
    ])
    msg = await callback_query.message.answer(text, reply_markup=markup)
    message_links.setdefault(user_id, {}).setdefault(index, []).append(msg.message_id)
    await callback_query.answer()


@router.callback_query(F.data.startswith("totp:"))
async def generate_totp(callback_query: CallbackQuery):
    user_id = callback_query.from_user.id
    index = int(callback_query.data.split(":")[1])

    if user_id not in account_history or index >= len(account_history[user_id]):
        await callback_query.answer("Аккаунт не найден.", show_alert=True)
        return

    try:
        _, _, auth = account_history[user_id][index].split("|")
        totp = pyotp.TOTP(auth)
        code = totp.now()
        msg = await callback_query.message.answer(f"Ваш код: `{code}`", parse_mode="Markdown")
        message_links.setdefault(user_id, {}).setdefault(index, []).append(msg.message_id)
        await callback_query.answer("Код сгенерирован ✅")
    except Exception as e:
        await callback_query.message.answer(f"""❌ Ошибка генерации кода:
`{e}`""", parse_mode="Markdown")
        await callback_query.answer("Ошибка!", show_alert=True)


@router.callback_query(F.data.startswith("copy:"))
async def copy_data(callback_query: CallbackQuery):
    _, label, value = callback_query.data.split(":", 2)
    names = {"password": "Пароль", "username": "Username", "auth": "Authenticator"}
    await callback_query.message.answer(f"*{names.get(label)}:* `{value}`", parse_mode="Markdown")
    await callback_query.answer("Скопировано!")


@router.callback_query(F.data.startswith("delete:"))
async def delete_account(callback_query: CallbackQuery):
    user_id = callback_query.from_user.id
    _, idx_str, msg_id_str = callback_query.data.split(":")
    index = int(idx_str)
    msg_id = int(msg_id_str)

    if user_id not in account_history or index >= len(account_history[user_id]):
        await callback_query.answer("Невозможно удалить.", show_alert=True)
        return

    del account_history[user_id][index]

    # Удаление всех связанных сообщений
    msgs = message_links.get(user_id, {}).pop(index, [])
    for mid in msgs:
        try:
            await bot.delete_message(chat_id=callback_query.message.chat.id, message_id=mid)
        except:
            pass

    builder = InlineKeyboardBuilder()
    for label, cb_data in build_account_groups(user_id):
        builder.button(text=label, callback_data=cb_data)

    if account_history[user_id]:
        await bot.edit_message_reply_markup(
            chat_id=callback_query.message.chat.id,
            message_id=msg_id,
            reply_markup=builder.as_markup()
        )
    else:
        await bot.edit_message_text(
            "Все аккаунты удалены.",
            chat_id=callback_query.message.chat.id,
            message_id=msg_id
        )

    try:
        await callback_query.message.delete()
    except:
        pass

    await callback_query.answer("Удалено!")


async def main():
    dp.include_router(router)
    await dp.start_polling(bot)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
