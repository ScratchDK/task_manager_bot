from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardRemove
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.utils.message_manager import MessageManager
from app.bot.dialogs.keyboards import get_return_keyboard
from app.services.user_service import get_user_by_chat_id_or_username

router = Router()


@router.message(Command("language"))
async def cmd_language(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Показывает выбор языка."""
    await MessageManager.delete_before_new_dialog(message, state)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇷🇺 Русский", callback_data="set_lang_ru"),
            InlineKeyboardButton(text="🇬🇧 English", callback_data="set_lang_en"),
        ],
        [
            InlineKeyboardButton(text=t("buttons.return_to_main_menu"), callback_data="return_to_main_menu"),
        ],
    ])
    await MessageManager.add_and_send(state, message, t("language.choose"), reply_markup=keyboard)


@router.callback_query(lambda c: c.data.startswith("set_lang_"))
async def set_language(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    """Меняет язык пользователя и подтверждает."""
    lang = callback.data.split("_")[-1]  # "ru" или "en"

    user = await get_user_by_chat_id_or_username(db, chat_id=str(callback.from_user.id))
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    # Меняем и сохраняем язык
    user.language = lang
    await db.commit()
    await db.refresh(user)

    # После смены языка используем уже новый язык для подтверждения
    from app.bot.i18n import get_text
    new_t = lambda key, **kw: get_text(lang, key, **kw)

    # Чистим все сообщения диалога и показываем меню на новом языке
    await MessageManager.clear_all_and_state(callback.message, state)
    await MessageManager.send_and_delete(callback.message, new_t("language.changed"), delay=2,)
    await callback.message.answer(new_t("menu.main"), reply_markup=ReplyKeyboardRemove(),)  # убираем старую Reply-клавиатуру, если была
    await callback.answer()
