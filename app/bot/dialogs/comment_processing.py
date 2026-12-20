from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from aiogram import Router, types
from aiogram.fsm.context import FSMContext

from app.bot.dispatcher import bot
from app.bot.menu import show_main_menu
from app.bot.utils.message_manager import MessageManager
from app.models import User
from app.models.task import TaskStatusEnum
from app.services.task_service import get_task_by_id
from app.bot.dialogs.states import CommentStates
from app.bot.dialogs.keyboards import get_confirm_task_keyboard

from app.services.task_event_service import log_task_event
from app.models.task_event import TaskEventTypeEnum

router = Router()


@router.message(CommentStates.waiting_for_comment)
async def process_processing_comment(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Принимает комментарий и отправляет задачу на доработку, либо добавляет комментарий при выполнении задачи исполнителем."""
    comment = (message.text or "").strip()
    has_media = bool(message.photo or message.document)

    # Получаем ID задачи из состояния
    data = await state.get_data()
    task_id = data.get("task_id")
    comment_type = data.get("type_comment")

    task = await get_task_by_id(db, task_id)
    if not task:
        await message.answer(t("tasks.not_found"))
        await show_main_menu(message, state, t)
        return

    if comment_type == "rework":
        if not comment:
            await message.answer(t("comments.rework_empty"))
            return

        # Отправляем на доработку
        task.status = TaskStatusEnum.in_progress
        task.review_requested_at = None
        task.completion_comment = None
        # Логирование
        await log_task_event(db, task.id, TaskEventTypeEnum.rework, user_id=task.created_by_id, comment=comment)
        await db.commit()

        # Уведомляем исполнителя
        assignee = await db.get(User, task.assignee_id)
        # if assignee:
        #     await bot.send_message(
        #         chat_id=assignee.telegram_chat_id,
        #         text=t("comments.rework_notification", title=task.title, comment=comment)
        #     )
        if assignee:
            from app.bot.i18n import get_text
            await bot.send_message(
                chat_id=assignee.telegram_chat_id,
                text=get_text(
                    assignee.language,
                    "comments.rework_notification",
                    title=task.title,
                    comment=comment,
                )
            )

        # Очищаем состояние и показываем меню
        await MessageManager.send_and_delete(message, t("comments.rework_sent"), delay=3)
        await show_main_menu(message, state, t)

    elif comment_type == "completion":
        if not comment:
            # если есть фото/документ — принимаем, иначе просим
            if has_media:
                comment = "[media]"  # или "[photo]" или "[document]"
            else:
                await message.answer(t("comments.completion_empty"))
                return

        # Исполнитель выполнил задачу, отправляем на проверку
        task.status = TaskStatusEnum.review
        task.review_requested_at = datetime.now()
        task.completion_comment = comment  # Комментарий исполнителя при выполнении задачи
        # Логирование
        await log_task_event(db, task.id, TaskEventTypeEnum.review_requested, user_id=task.assignee_id, comment=comment)
        await db.commit()

        # Уведомляем создателя с кнопками
        creator = await db.get(User, task.created_by_id)
        # if creator:
        #     await bot.send_message(
        #         chat_id=creator.telegram_chat_id,
        #         text=t(
        #             "comments.completion_notification",
        #             name=message.from_user.username or message.from_user.first_name or t("common.user"),
        #             title=task.title,
        #             description=task.description or t("common.no_description"),
        #             comment=comment,
        #         ),
        #         reply_markup=get_confirm_task_keyboard(task.id, t)
        #     )

        if creator:
            from app.bot.i18n import get_text
            creator_t = lambda key, **kw: get_text(creator.language, key, **kw)
            await bot.send_message(
                chat_id=creator.telegram_chat_id,
                text=creator_t(
                    "comments.completion_notification",
                    name=message.from_user.username or message.from_user.first_name or creator_t("common.user"),
                    title=task.title,
                    description=task.description or creator_t("common.no_description"),
                    comment=comment,
                ),
                reply_markup=get_confirm_task_keyboard(task.id, creator_t)
            )

        await MessageManager.send_and_delete(message, t("comments.completion_sent"), delay=3)
