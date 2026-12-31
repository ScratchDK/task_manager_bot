from datetime import datetime
from app.bot.i18n import get_text

from sqlalchemy.ext.asyncio import AsyncSession

from aiogram import Router, types
from aiogram.fsm.context import FSMContext

from app.bot.dispatcher import bot
from app.bot.menu import show_main_menu
from app.bot.utils.message_manager import MessageManager
from app.models import User
from app.models.task import TaskStatusEnum
from app.services.task_service import get_task_by_id, delete_task, get_task_with_assignee
from app.services.user_service import get_user_by_chat_id_or_username
from app.bot.dialogs.states import CreateTaskStates, CommentStates
from app.bot.dialogs.crud_task import finalize_task_creation
from app.bot.dialogs.keyboards import get_confirm_keyboard, get_return_keyboard

from app.services.task_event_service import log_task_event
from app.models.task_event import TaskEventTypeEnum

router = Router()


# --- Обработчики кнопок ---
@router.callback_query(lambda c: c.data == "cancel_creation")
async def cancel_creation(callback: types.CallbackQuery, state: FSMContext, t):
    """Отменяет создание задачи и возвращает в главное меню."""
    await MessageManager.clear_all_and_state(callback.message, state)
    await MessageManager.send_and_delete(
        callback.message,
        t("callbacks.creation_cancelled"),
        delay=2
    )
    # Показываем меню новым сообщением
    await show_main_menu(callback.message, state, t)
    await callback.answer()


@router.callback_query(lambda c: c.data.startswith("complete_task_"))
async def complete_task(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    # TODO: Для себя! middleware в main.py перед роутами, в middleware мы и создаем ключ db и передаем сессию
    """Отмечает задачу как выполненную."""
    task_id = int(callback.data.split("_")[2])

    user = await get_user_by_chat_id_or_username(db, callback.from_user.id)
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    # Находим задачу
    task = await get_task_by_id(db, task_id)

    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    # Проверяем, что задача не на проверке и не выполнена
    if task.status in [TaskStatusEnum.review, TaskStatusEnum.completed]:
        await callback.answer(t("callbacks.task_already_review_or_done"), show_alert=True)
        return

    # Проверяем, что пользователь — создатель или исполнитель
    if task.created_by_id != user.id and task.assignee_id != user.id:
        await callback.answer(t("errors.no_permission"), show_alert=True)
        return

    # --- Логика проверки выполнения задачи ---
    if task.created_by_id == user.id:
        # Создатель выполнил свою задачу, сразу завершаем и логируем
        task.status = TaskStatusEnum.completed
        task.completed_at = datetime.now()
        await log_task_event(db, task.id, TaskEventTypeEnum.completed, user_id=user.id)
        await db.commit()

        # Редактируем изначальное сообщение кнопки выполнить в списке задач
        await callback.message.edit_text(callback.message.text + "\n\n" + t("callbacks.task_completed_suffix"), reply_markup=None)
        # TODO: Проверить 👇
        await callback.answer(t("callbacks.task_completed_alert"))

    elif task.assignee_id == user.id:
        # Переключаем состояние
        await state.update_data(task_id=task_id, type_comment="completion")
        await state.set_state(CommentStates.waiting_for_comment)

        # Редактируем сообщение, чтобы убрать кнопки
        await callback.message.edit_text(t("callbacks.completion_comment_prompt"), reply_markup=None)
        await callback.answer()


# --- Новая логика подтверждения выполнения задач ---
@router.callback_query(lambda c: c.data.startswith("approve_task_"))
async def approve_task(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    task_id = int(callback.data.split("_")[2])

    # task = await get_task_by_id(db, task_id)  # Меняем на get_task_with_assignee чтобы жадно подгружать и использовать created_by
    task = await get_task_with_assignee(db, task_id)
    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    # Проверка, что нажал создатель
    if str(task.created_by.telegram_chat_id) != str(callback.from_user.id):
        await callback.answer(t("errors.no_permission"), show_alert=True)
        return

    creator_id = task.created_by_id

    # Утверждаем задачу и логируем
    task.status = TaskStatusEnum.completed
    task.completed_at = datetime.now()
    await log_task_event(db, task.id, TaskEventTypeEnum.approved, user_id=creator_id)
    await db.commit()

    # Уведомляем исполнителя - на его языке
    assignee = await db.get(User, task.assignee_id)
    if assignee:
        from app.bot.i18n import get_text
        await bot.send_message(
            chat_id=assignee.telegram_chat_id,
            text=get_text(
                assignee.language,
                "callbacks.task_approved_notification",
                title=task.title,
            )
        )

    await MessageManager.send_and_delete(
        callback.message,
        t("callbacks.task_approved_alert"),
        delay=3
    )
    await show_main_menu(callback.message, state, t)
    await callback.answer()


@router.callback_query(lambda c: c.data.startswith("rework_task_"))
async def rework_task(callback: types.CallbackQuery, state: FSMContext, t):
    """Запрашивает комментарий для доработки."""
    task_id = int(callback.data.split("_")[2])

    # Очищаем сообщения (уведомление + список, если есть)
    await MessageManager.clear_all_and_state(callback.message, state)

    # Сохраняем ID задачи в состояние и тип ожидаемого комментария
    await state.update_data(task_id=task_id, type_comment="rework")

    # Переключаем состояние
    await state.set_state(CommentStates.waiting_for_comment)

    # Редактируем сообщение, чтобы убрать кнопки
    await callback.message.edit_text(callback.message.text + "\n\n" + t("callbacks.rework_comment_prompt"), reply_markup=None)
    await callback.answer()


@router.callback_query(lambda c: c.data.startswith("delete_task_"))
async def delete_task_callback(callback: types.CallbackQuery, db: AsyncSession, t):
    """Удаляет задачу."""
    task_id = int(callback.data.split("_")[2])

    user = await get_user_by_chat_id_or_username(db, callback.from_user.id)
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    # Удаляем задачу
    success = await delete_task(db, task_id, user)

    if success:
        await callback.message.edit_text(
            callback.message.text + "\n\n" + t("callbacks.task_deleted_suffix"),
            reply_markup=None
        )
        await callback.answer(t("callbacks.task_deleted_alert"))
    else:
        await callback.answer(t("callbacks.task_delete_failed"), show_alert=True)


@router.callback_query(CreateTaskStates.waiting_for_assignee_confirm)
async def process_assignee_confirm(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    """Обрабатывает подтверждение или отмену назначения."""
    if callback.data == "assign_cancel":
        await callback.message.edit_text(t("callbacks.assign_cancelled"))
        await callback.message.answer(t("callbacks.assign_cancelled_hint"))
        await state.set_state(CreateTaskStates.waiting_for_assignee_input)
        await callback.answer()
        return

    if callback.data.startswith("assign_confirm_"):
        assignee_id = int(callback.data.split("_")[2])
        data = await state.get_data()

        if data.get("assignee_candidate_id") == assignee_id:
            await state.update_data(assignee_id=assignee_id)
            await callback.message.edit_text(t("callbacks.assign_confirmed"))
            await finalize_task_creation(callback.message, state, db, t)
        else:
            await callback.message.edit_text(t("callbacks.assign_mismatch"))
            await state.set_state(CreateTaskStates.waiting_for_assignee_input)

        await callback.answer()
        return


# --- Новые обработчики ---
@router.callback_query(lambda c: c.data.startswith("assignee_fast_"))
async def assignee_fast_selected(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    """Выбор частого исполнителя."""
    user_id = int(callback.data.split("_")[2])

    user = await db.get(User, user_id)
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    await state.update_data(
        assignee_candidate_id=user.id,
        assignee_candidate_name=user.username or user.first_name or str(user.telegram_chat_id)
    )

    await state.set_state(CreateTaskStates.waiting_for_assignee_confirm)
    await callback.message.edit_text(
        t("tasks.assignee_found",
          name=user.username or user.first_name,
          chat_id=user.telegram_chat_id),
        reply_markup=get_confirm_keyboard(user.id, t)
    )
    await callback.answer()


# --- Принятие задач другим пользователем ---
@router.callback_query(lambda c: c.data.startswith("accept_task_"))
async def accept_task(
        callback: types.CallbackQuery,
        state: FSMContext,
        db: AsyncSession,
        t,
):
    task_id = int(callback.data.split("_")[2])

    task = await get_task_by_id(db, task_id)
    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    user = await get_user_by_chat_id_or_username(db, chat_id=str(callback.from_user.id))
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    task.status = TaskStatusEnum.in_progress
    # Логирование
    await log_task_event(db, task.id, TaskEventTypeEnum.accepted, user_id=user.id)
    await db.commit()

    # Уведомляем создателя - на его языке
    creator = await db.get(User, task.created_by_id)
    if creator:
        from app.bot.i18n import get_text
        await bot.send_message(
            chat_id=creator.telegram_chat_id,
            text=get_text(
                creator.language,
                "callbacks.task_accepted_notification",
                name=user.username or user.first_name or str(user.telegram_chat_id),
                title=task.title,
                task_id=task.id,
            ),
        )

    # Редактируем сообщение + кнопка возврата
    await callback.message.edit_text(
        t("callbacks.task_accepted_by_you", title=task.title),
        reply_markup=get_return_keyboard(t),
    )


@router.callback_query(lambda c: c.data.startswith("decline_task_"))
async def decline_task(
        callback: types.CallbackQuery,
        state: FSMContext,
        db: AsyncSession,
        t,
):
    task_id = int(callback.data.split("_")[2])

    task = await get_task_by_id(db, task_id)
    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    user = await get_user_by_chat_id_or_username(db, chat_id=str(callback.from_user.id))
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    task.status = TaskStatusEnum.cancelled
    task.completed_at = datetime.now()
    await log_task_event(db, task.id, TaskEventTypeEnum.declined, user_id=user.id)
    await db.commit()

    # Уведомляем создателя - на его языке
    creator = await db.get(User, task.created_by_id)
    if creator:
        from app.bot.i18n import get_text
        await bot.send_message(
            chat_id=creator.telegram_chat_id,
            text=get_text(
                creator.language,
                "callbacks.task_declined_notification",
                name=user.username or user.first_name or str(user.telegram_chat_id),
                title=task.title,
                task_id=task.id,
            ),
        )

    # ✅ Редактируем сообщение + кнопка возврата
    await callback.message.edit_text(
        t("callbacks.task_declined_by_you", title=task.title),
        reply_markup=get_return_keyboard(t),
    )


# --- Перевод задачи ---
@router.callback_query(lambda c: c.data.startswith("translate_task_"))
async def translate_task(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    """Переводит задачу на язык указанный в профиле текущего пользователя."""
    task_id = int(callback.data.split("_")[2])

    # TODO: Убрать повторы проверок в каждом хендлере
    task = await get_task_by_id(db, task_id)
    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    user = await get_user_by_chat_id_or_username(db, chat_id=str(callback.from_user.id))
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    from app.services.translation_service import translate_text

    translated_title = await translate_text(task.title, target_lang=user.language)
    translated_desc = await translate_text(task.description or "", target_lang=user.language,)

    sent = await callback.message.answer(
        t(
            "callbacks.translated_task",
            title=translated_title,
            description=translated_desc or t("common.no_description"),
        )
    )
    await MessageManager.add_message(state, sent)
    await callback.answer(t("callbacks.translated_alert"))  # Сброс "часиков в тг"


@router.callback_query(lambda c: c.data.startswith("cancel_task_"))
async def cancel_task(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    """Отмена задачи создателем."""
    task_id = int(callback.data.split("_")[2])

    task = await get_task_by_id(db, task_id)
    if not task:
        await callback.answer(t("tasks.not_found_alert"), show_alert=True)
        return

    user = await get_user_by_chat_id_or_username(db, chat_id=str(callback.from_user.id))
    if not user:
        await callback.answer(t("errors.user_not_found"), show_alert=True)
        return

    # Если исполнитель принял задачу, даем возможность создателю отменить её.
    if task.status in [TaskStatusEnum.in_progress, TaskStatusEnum.pending]:
        task.status = TaskStatusEnum.cancelled
        await log_task_event(db, task.id, TaskEventTypeEnum.cancelled, user_id=user.id, comment="cancelled by creator")
        await db.commit()

        text_for_assignee = get_text(
            task.assignee.language,
            "tasks.task_was_cancelled",
            title=task.title,
            creator=task.created_by.username or task.created_by.telegram_chat_id,
        )

        if task.assignee.is_active:
            await bot.send_message(
                chat_id=task.assignee.telegram_chat_id,
                text=text_for_assignee,
            )

        # TODO: Пока как заглушка с дублем кода из crud_tasks
        # После отмены - обновляем сообщение задачи (статус "Отменена")
        priority_value = task.priority.value if hasattr(task.priority, 'value') else task.priority
        status_value = task.status.value if hasattr(task.status, 'value') else task.status
        due_date_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else "—"

        priority_display = {
            "high": t("priority.high"),
            "medium": t("priority.medium"),
            "low": t("priority.low"),
        }
        status_display = {
            "pending": t("status.pending"),
            "in_progress": t("status.in_progress"),
            "review": t("status.review"),
            "completed": t("status.completed"),
            "cancelled": t("status.cancelled"),
        }

        text = (
            f"📝 {task.title}\n"
            f"{priority_display.get(priority_value, t('priority.medium'))} | {status_display.get(status_value, t('status.cancelled'))}\n"
            f"📅 {t('tasks.due_date_label')}: {due_date_str}\n"
            f"🆔 ID: {task.id}\n"
        )
        if task.description:
            short_desc = task.description[:50] + "..." if len(task.description) > 50 else task.description
            text += f"📄 {short_desc}\n"

        await callback.message.edit_text(text, reply_markup=None)
        await callback.answer(t("callbacks.task_cancelled_alert"))