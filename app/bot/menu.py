from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext

from app.bot.utils.message_manager import MessageManager
from app.bot.dialogs.keyboards import get_return_keyboard
from app.bot.filters.main_menu import IsMainMenuButton

router = Router()


# Обработчик инлайн-кнопки "В главное меню"
@router.callback_query(lambda c: c.data == "return_to_main_menu")
async def return_to_main_menu(callback: types.CallbackQuery, state: FSMContext, t):
    """Универсальный обработчик возврата в главное меню."""
    await MessageManager.clear_all_and_state(callback.message, state)
    sent = await callback.message.answer(t("menu.main"))
    await MessageManager.add_message(state, sent)
    await callback.answer()


# Обработчик Reply-кнопки "В главное меню"
@router.message(IsMainMenuButton())
async def return_to_main_menu_text(message: types.Message, state: FSMContext, t):
    """Обработчик для Reply-кнопки возврата."""
    await MessageManager.clear_all_and_state(message, state)
    sent = await message.answer(t("menu.main"))
    await MessageManager.add_message(state, sent)


@router.message(Command("help"))
async def help_command(message: types.Message, state: FSMContext, t):
    """Показывает список команд."""
    await MessageManager.delete_before_new_dialog(message, state)
    await MessageManager.add_and_send(state, message, t("menu.help"), reply_markup=get_return_keyboard(t))


async def show_main_menu(message: types.Message, state: FSMContext = None, t=None):
    """Показывает главное меню и сохраняет его ID."""
    # Очищаем состояние, если оно передано
    if state:
        await state.clear()
    text = t("menu.main") if t else "🏠 Главное меню"
    sent = await message.answer(text)
    if state:
        await MessageManager.add_message(state, sent)
