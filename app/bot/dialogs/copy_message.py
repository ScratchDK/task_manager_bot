from aiogram import Router, types
from aiogram.fsm.context import FSMContext
from aiogram.exceptions import TelegramBadRequest
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.dispatcher import bot
from app.bot.utils.message_manager import MessageManager
from app.services.task_service import get_task_with_assignee
from app.bot.dialogs.states import CreateTaskStates
from app.bot.dialogs.keyboards import get_copy_actions_keyboard, get_return_keyboard

router = Router()


# --- Обработчики формирования и копирования текста для отправки исполнителю ---
@router.callback_query(CreateTaskStates.waiting_for_copy_message, lambda c: c.data == "copy_message_start")
async def start_copy_message(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    """Показывает готовое сообщение для копирования."""
    data = await state.get_data()
    task_id = data.get("task_id")

    task = await get_task_with_assignee(db, task_id)

    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    assignee = task.assignee

    # Редактируем предыдущее сообщение, показываем текст
    try:
        await callback.message.edit_text(
            t("copy.choose_option"),
            reply_markup=get_copy_actions_keyboard(assignee.telegram_chat_id, task.id, t, assignee.username,),)

    # TODO: Проблема: при равных настройках у разных пользователей то есть, то нет ошибок. Выяснить почему!
    except TelegramBadRequest as e:
        if "BUTTON_USER_INVALID" in str(e):
            # Если tg:// не сработал - показываем без кнопки "Написать"
            await callback.message.edit_text(
                t("copy.choose_option_no_button", chat_id=assignee.telegram_chat_id),
                reply_markup=get_copy_actions_keyboard(user_id=None, task_id=task.id, t=t, username=None,))
        else:
            raise
    await callback.answer()


@router.callback_query(lambda c: c.data.startswith("copy_message_"))
async def copy_message_handler(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    """Копирует сообщение в буфер обмена."""
    task_id = int(callback.data.split("_")[-1])

    task = await get_task_with_assignee(db, task_id)
    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    bot_username = (await bot.me()).username
    copy_text = t(
        "copy.message_text",
        creator=task.created_by.username,
        title=task.title,
        description=task.description or t("common.no_description"),
        priority=task.priority.value if hasattr(task.priority, 'value') else task.priority,  # Для лучшего отображения
        # Не знаю так ли нужна проверка на hasattr, но пусть будет
        # priority=getattr(task.priority, "value", task.priority), как вариант короче
        due_date=task.due_date.strftime('%d.%m.%Y') if task.due_date else t("common.not_set"),
        bot_username=bot_username,
        task_id=task.id,
    )

    # Короткое уведомление
    await callback.answer(t("copy.copied_alert"), show_alert=True, cache_time=60)

    # Полный текст в чат + кнопка "В меню"
    sent = await callback.message.answer(t("copy.copy_below", text=copy_text), parse_mode="Markdown")
    await MessageManager.add_message(state, sent)
