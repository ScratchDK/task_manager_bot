from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup,
                           ReplyKeyboardRemove)

from app.bot.dialogs.keyboards import (get_confirm_keyboard,
                                       get_due_date_keyboard,
                                       get_priority_keyboard,
                                       get_return_keyboard,
                                       get_copy_or_menu_keyboard,
                                       get_assignee_keyboard,
                                       get_translate_keyboard,
                                       get_assignee_confirm_task_keyboard)
from app.bot.dispatcher import bot
from app.bot.utils.message_manager import MessageManager
from app.bot.i18n import get_text  # i18n: для перевода на язык исполнителя
from app.services.category_service import get_user_cats
from app.services.task_service import (create_task, delete_task, get_user_tasks, get_frequent_assignees, get_task_by_id)
from app.services.user_service import get_user_by_chat_id_or_username
from app.bot.utils.user_manager import get_user_or_ask_start

from app.services.task_event_service import log_task_event
from app.models.task_event import TaskEventTypeEnum

from .states import CreateTaskStates
from ...models import User
from ...models.task import TaskStatusEnum
import logging

logger = logging.getLogger(__name__)

router = Router()

TASKS_PER_PAGE = 5


# --- Обработчики ---
@router.message(Command("new_task"))
async def start_create_task(message: types.Message, state: FSMContext, t):
    """Начинает процесс создания задачи."""
    await state.set_state(CreateTaskStates.waiting_for_title)  # Устанавливаем состояние, для понимания на каком этапе диалог
    await MessageManager.add_and_send(state, message,
        t("tasks.title_prompt"),
        reply_markup=get_return_keyboard(t))  # Отправляем и сохраняем сообщение
    await MessageManager.add_message(state, message)  # Сохраняем сообщение пользователя


@router.message(CreateTaskStates.waiting_for_title)
async def process_title(message: types.Message, state: FSMContext, t):
    """Обрабатывает ввод заголовка."""
    await state.update_data(title=message.text)
    await state.set_state(CreateTaskStates.waiting_for_description)
    await MessageManager.add_and_send(
        state,
        message,
        t("tasks.description_prompt"),
        reply_markup=get_return_keyboard(t))
    await MessageManager.add_message(state, message)


@router.message(CreateTaskStates.waiting_for_description)
async def process_description(message: types.Message, state: FSMContext, t):
    """Обрабатывает ввод описания."""
    description = None if message.text == "-" or "" else message.text
    await state.update_data(description=description)
    await state.set_state(CreateTaskStates.waiting_for_due_date)
    await MessageManager.add_and_send(state, message,
        t("tasks.due_date_prompt"),
        reply_markup=get_due_date_keyboard(t)
    )
    await MessageManager.add_and_send(
        state, message, t("common.choose_below"), reply_markup=get_return_keyboard(t)
    )
    await MessageManager.add_message(state, message)


@router.message(CreateTaskStates.waiting_for_due_date)
async def process_due_date(message: types.Message, state: FSMContext, t):
    """Обрабатывает выбор даты."""
    today = datetime.now().date()
    due_date_str = None  # Храним как строку!

    # i18n: сравниваем с переводами кнопок для текущего языка
    date_buttons = {
        t("buttons.due_in_hour"): "hour",
        t("buttons.due_tomorrow"): "tomorrow",
        t("buttons.due_in_3_days"): "3days",
        t("buttons.due_in_week"): "week",
        t("buttons.skip"): "skip",
    }
    choice = date_buttons.get(message.text)

    if choice == "hour":
        due_date_str = (datetime.now() + timedelta(hours=1)).isoformat()
    elif choice == "tomorrow":
        due_date_str = (today + timedelta(days=1)).isoformat()
    elif choice == "3days":
        due_date_str = (today + timedelta(days=3)).isoformat()
    elif choice == "week":
        due_date_str = (today + timedelta(days=7)).isoformat()
    elif choice == "skip":
        due_date_str = None
    else:
        # Попытка распознать дату в свободном формате (простой вариант)
        try:
            parsed_date = datetime.strptime(message.text, "%d-%m-%Y").date()
            due_date_str = parsed_date.isoformat()
        except ValueError:
            await message.answer(t("tasks.invalid_date_format"))
            return

    await state.update_data(due_date=due_date_str)
    await state.set_state(CreateTaskStates.waiting_for_priority)
    await MessageManager.add_and_send(
        state,
        message,
        t("tasks.priority_prompt"),
        reply_markup=get_priority_keyboard(t)
    )
    await MessageManager.add_and_send(
        state, message, t("common.choose_below"), reply_markup=get_return_keyboard(t)
    )
    await MessageManager.add_message(state, message)


@router.message(CreateTaskStates.waiting_for_priority)
async def process_priority(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Обрабатывает выбор приоритета."""
    await MessageManager.add_message(state, message)  # Сообщение пользователя

    # i18n: маппинг переведённых кнопок на значения
    priority_map = {
        t("buttons.priority_high"): "high",
        t("buttons.priority_medium"): "medium",
        t("buttons.priority_low"): "low",
    }
    priority = priority_map.get(message.text)
    if not priority and priority != t("buttons.return_to_main_menu"):  # TODO: Проверить!
        await MessageManager.add_and_send(state, message, t("tasks.use_buttons"))
        return

    await state.update_data(priority=priority)

    # Проверяем, есть ли категории у пользователя
    user = await get_user_by_chat_id_or_username(db, chat_id=str(message.chat.id))
    categories = await get_user_cats(db, user.id) if user else []

    if categories:
        await state.set_state(CreateTaskStates.waiting_for_category)
        # Простой вывод категорий (можно заменить на кнопки)
        cat_list = "\n".join([f"{cat.id} - {cat.name}" for cat in categories])
        await MessageManager.add_and_send(state, message,
            t("tasks.category_prompt", cat_list=cat_list),
            reply_markup=ReplyKeyboardRemove()
        )
        await MessageManager.add_message(state, message)
    else:
        # Если категорий нет - сразу создаём задачу
        await ask_for_assignee(message, state, db, t)


@router.message(CreateTaskStates.waiting_for_category)
async def process_category(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Обрабатывает выбор категории."""
    category_id = None
    if message.text != "-":
        try:
            category_id = int(message.text)
        except ValueError:
            await MessageManager.add_and_send(state, message, t("tasks.invalid_category_id"))
            await MessageManager.add_message(state, message)
            return

    await state.update_data(category_id=category_id)
    await ask_for_assignee(message, state, db, t)


# TODO: Реализовать выбор и контактов
async def ask_for_assignee(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Спрашивает пользователя, кому назначить задачу."""
    await state.set_state(CreateTaskStates.waiting_for_assignee_input)

    # Получаем частых исполнителей
    user = await get_user_by_chat_id_or_username(db, chat_id=str(message.chat.id))
    frequent = await get_frequent_assignees(db, user.id)
    if frequent:
        keyboard = get_assignee_keyboard(frequent, t)
    else:
        keyboard = None

    text = t("tasks.assignee_prompt")

    extra = t("tasks.assignee_frequent_hint")

    if keyboard:
        # Отправляем с клавиатурой
        await MessageManager.add_and_send(state, message, text + extra, reply_markup=keyboard)
    else:
        # Без клавиатуры (только текст)
        await MessageManager.add_and_send(state, message, text)


@router.message(CreateTaskStates.waiting_for_assignee_input)
async def process_assignee_input(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Обрабатывает ввод исполнителя."""
    text = message.text.strip()

    await MessageManager.add_message(state, message)

    if text == "-":
        # Пропуск — назначаем на себя
        await state.update_data(assignee_id=None)
        await finalize_task_creation(message, state, db, t)
        return

    # Ищем пользователя
    if text.isdigit():
        user = await get_user_by_chat_id_or_username(db, chat_id=text)
        if not user:
            # Создаем не активного пользователя автоматически
            user = User(
                telegram_chat_id=text,  # ID
                username=None,
                first_name=None,
                is_active=False,  # Не активен
            )
            db.add(user)
            await db.commit()
            await db.refresh(user)
    else:
        user = await get_user_by_chat_id_or_username(db, username=text)
        if not user:
            await MessageManager.add_and_send(state, message, t("tasks.assignee_not_found"))
            return

        logger.info(f"Создан новый пользователь с ID {text} (не активен)")

    # Сохраняем найденного/созданного пользователя в состояние
    await state.update_data(
        assignee_candidate_id=user.id,
        assignee_candidate_name=user.username or user.first_name or str(user.telegram_chat_id)
    )

    # Показываем подтверждение
    await state.set_state(CreateTaskStates.waiting_for_assignee_confirm)
    await MessageManager.add_and_send(state, message,
        t("tasks.assignee_found",
          name=user.username or user.first_name,
          chat_id=user.telegram_chat_id),
        reply_markup=get_confirm_keyboard(user.id, t)
    )
    await MessageManager.add_message(state, message)


# --- Функция финализации создания задачи ---
async def finalize_task_creation(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Создает задачу и завершает диалог."""
    data = await state.get_data()

    user = await get_user_by_chat_id_or_username(db, str(message.chat.id))
    if not user:
        await MessageManager.add_and_send(state, message, t("errors.user_not_found_start"))
        return

    # Преобразуем дату из date в datetime (если она есть)
    due_date = None
    due_date_str = data.get("due_date")
    if due_date_str:
        due_date = datetime.fromisoformat(due_date_str)

    task = await create_task(
        db=db,
        user=user,
        title=data["title"],
        description=data.get("description"),
        due_date=due_date,
        priority=data.get("priority", "medium"),
        category_id=data.get("category_id"),
        assignee_id=data.get("assignee_id"),
    )

    # Логируем событие создания
    await log_task_event(db, task.id, TaskEventTypeEnum.created, user_id=user.id)
    if task.assignee_id and task.assignee_id != task.created_by_id:
        await log_task_event(db, task.id, TaskEventTypeEnum.assigned, user_id=user.id)
    await db.commit()

    # Формируем ответ
    priority_value = task.priority.value if hasattr(task.priority, 'value') else task.priority
    priority_display = t(f"priority.{priority_value}")  # "🔴 Высокий" / "🔴 High"
    due_date_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else t("common.not_set")

    assignee_display = t("tasks.assignee_self")

    if task.assignee_id != task.created_by_id:
        if not task.assignee.is_active:
            await state.update_data(task_id=task.id)
            await state.set_state(CreateTaskStates.waiting_for_copy_message)
            await MessageManager.add_and_send(
                state,
                message,
                t("tasks.assignee_inactive",
                  username=task.assignee.username,
                  chat_id=task.assignee.telegram_chat_id),
                reply_markup=get_copy_or_menu_keyboard(t)
            )
            return

        # await db.refresh(task, attribute_names=['assignee'])  # Обновляем модель и подгружаем связанную
        # перенес логику в create_task чтобы не повторять код в дальнейшем
        assignee_display = task.assignee.username or task.assignee.first_name or str(task.assignee.telegram_chat_id)

        # i18n: пока уведомление исполнителю на языке создателя (t), без assignee_t
        text_for_assignee = t(
            "tasks.assigned_notification",
            title=task.title,
            description=task.description or t("common.no_description"),
            priority=priority_display,
            due_date=task.due_date.strftime('%d.%m.%Y'),
            creator=task.created_by.username or task.created_by.telegram_chat_id,
        )

        try:
            if task.language != task.assignee.language:
                await bot.send_message(
                    chat_id=task.assignee.telegram_chat_id,
                    text=text_for_assignee,
                    reply_markup=get_assignee_confirm_task_keyboard(task.id, t, need_translate=True),
                )
            else:
                await bot.send_message(
                    chat_id=task.assignee.telegram_chat_id,
                    text=text_for_assignee,
                    reply_markup=get_assignee_confirm_task_keyboard(task.id, t)
                )
        except Exception as e:
            print(f"❌ Не удалось отправить уведомление исполнителю {task.assignee.telegram_chat_id}: {e}")

            await message.answer(
                t("tasks.notify_failed"),
                reply_markup=ReplyKeyboardRemove()
            )

    await MessageManager.clear_all_and_state(message, state)

    await MessageManager.add_and_send(state, message,
      t("tasks.created",
        title=task.title,
        description=task.description or t("common.no_description"),
        priority=priority_display,
        due_date=due_date_str,
        assignee=assignee_display,
        task_id=task.id),
        reply_markup=get_return_keyboard(t)
    )


# --- Удаление задачи /delete_task ---
@router.message(Command("delete_task"))
async def delete_task_command(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Удаляет задачу по ID."""
    # TODO: Потом доработать чтобы было более интуитивно
    await message.delete()
    await state.clear()

    args = message.text.split()
    if len(args) != 2:
        await message.answer(t("tasks.delete_usage"))
        return

    try:
        task_id = int(args[1])
    except ValueError:
        await message.answer(t("tasks.delete_id_not_number"))
        return

    user = await get_user_by_chat_id_or_username(db, chat_id=str(message.chat.id))
    if not user:
        await message.answer(t("errors.user_not_found"))
        return

    success = await delete_task(db, task_id, user)
    if success:
        await message.answer(t("tasks.deleted", task_id=task_id))
    else:
        await message.answer(t("tasks.delete_failed", task_id=task_id))


# TODO: Разделить как то свои задачи, задачи исполнителям и привычки (на будущее). Внутри my_tasks или разные разделы?!
# --- Просмотр задач /my_tasks ---
@router.message(Command("my_tasks"))
async def list_tasks(message: types.Message, state: FSMContext, db: AsyncSession, t):
    """Показывает задачи пользователя с пагинацией."""
    await MessageManager.delete_before_new_dialog(message, state)

    user = await get_user_or_ask_start(message, state)
    if not user:
        await state.clear()
        return

    tasks = await get_user_tasks(db, user)

    if not tasks:
        sent = await message.answer(t("tasks.list_empty"))
        await MessageManager.add_message(state, sent)

        # Отправляем кнопку возврата
        menu_btn = await message.answer("🏠", reply_markup=get_return_keyboard(t))
        await MessageManager.add_message(state, menu_btn)
        return

    # Сохраняем ID всех задач в состояние (для навигации)
    task_ids = [task.id for task in tasks]
    await state.update_data(all_task_ids=task_ids)

    # Показываем первую страницу
    await show_tasks_page(message, state, db, user, t, page=0)


async def show_tasks_page(message: types.Message, state: FSMContext, db: AsyncSession, user, t, page: int = 0,):
    """Показывает страницу с задачами."""
    data = await state.get_data()
    task_ids = data.get("all_task_ids", [])

    if not task_ids:
        await message.answer(t("tasks.list_error"))
        return

    total = len(task_ids)
    total_pages = (total + TASKS_PER_PAGE - 1) // TASKS_PER_PAGE
    page = max(0, min(page, total_pages - 1))

    start = page * TASKS_PER_PAGE
    end = start + TASKS_PER_PAGE
    page_task_ids = task_ids[start:end]

    # --- Шапка с пагинацией ---
    nav_buttons = []
    if page > 0:
        nav_buttons.append(
            InlineKeyboardButton(text=t("buttons.page_prev"), callback_data=f"tasks_page_{page - 1}")
        )
    if page < total_pages - 1:
        nav_buttons.append(
            InlineKeyboardButton(text=t("buttons.page_next"), callback_data=f"tasks_page_{page + 1}")
        )

    keyboard_rows = []
    if nav_buttons:
        keyboard_rows.append(nav_buttons)
    keyboard_rows.append([
        InlineKeyboardButton(text=t("buttons.return_to_main_menu"), callback_data="return_to_main_menu")
    ])
    nav_keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_rows)

    header = t("tasks.list_header", start=start + 1, end=min(end, total), total=total)
    if total > 5:
        header_msg = await message.answer(header, reply_markup=nav_keyboard)
        await MessageManager.add_message(state, header_msg)

    # i18n: словари заменены на переводы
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

    # --- Задачи отдельно с кнопками выполнения, удаления ---
    for task_id in page_task_ids:
        task = await get_task_by_id(db, task_id)
        if not task:
            continue

        priority_value = task.priority.value if hasattr(task.priority, 'value') else task.priority
        status_value = task.status.value if hasattr(task.status, 'value') else task.status
        due_date_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else "-"

        assignee = task.assignee.username or task.assignee.telegram_chat_id

        text = (
            f"📝 {task.title}\n"
            f"{priority_display.get(priority_value, t('priority.medium'))} | {status_display.get(status_value, t('status.pending'))}\n"
            f"📅 {t('tasks.due_date_label')}: {due_date_str}\n"
            f"🆔 ID: {task.id}\n"
        )

        if task.assignee_id != task.created_by_id:
            text = f"👤 Исполнитель: {assignee}\n" + text

        if task.description:
            short_desc = task.description[:50] + "..." if len(task.description) > 50 else task.description
            text += f"📄 {short_desc}\n"

        # Кнопки для задачи
        buttons = []

        # Кнопка перевода (если язык задачи не совпадает с профилем)
        if task.language != user.language:
            buttons.append(
                InlineKeyboardButton(
                    text=t("buttons.translate"),
                    callback_data=f"translate_task_{task.id}",
                )
            )

        if task.status not in (TaskStatusEnum.completed, TaskStatusEnum.cancelled, TaskStatusEnum.review):
            if task.assignee_id == user.id:
                buttons.append(
                    InlineKeyboardButton(
                        text=t("buttons.complete"),
                        callback_data=f"complete_task_{task.id}"
                    )
                )
            else:
                buttons.append(
                    InlineKeyboardButton(
                        text=t("buttons.cancel"),
                        callback_data=f"cancel_task_{task.id}"
                    )
                )

        if task.created_by_id == user.id:
            buttons.append(
                InlineKeyboardButton(
                    text=t("buttons.delete"),
                    callback_data=f"delete_task_{task.id}"
                )
            )

        buttons.append(
            InlineKeyboardButton(
                text=t("buttons.history"),
                callback_data=f"task_history_{task.id}"
            )
        )

        if buttons:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[buttons])
            sent = await message.answer(text, reply_markup=keyboard)
        else:
            sent = await message.answer(text)

        await MessageManager.add_message(state, sent)

    if total > 5:
        header_msg = await message.answer(header, reply_markup=nav_keyboard)
        await MessageManager.add_message(state, header_msg)


# TODO: Пока не понятно почему не работает так как описано в инструкции, потом разобраться!
#@router.message(StateFilter(CreateTaskStates.waiting_for_assignee_input), F.contact)
# StateFilter для комбинации с другими фильтрами, по типу F
# F.contact срабатывает только на сообщения которые содержат выбранный контакт
# async def process_assignee_contact(message: types.Message, state: FSMContext):
#     """Обрабатывает выбор исполнителя из контактов."""
#     contact = message.contact
#     assignee_id = contact.user_id  # ← ID выбранного пользователя
#
#     if not assignee_id:
#         await message.answer("❌ Не удалось получить ID контакта. Попробуйте ещё раз.")
#         return
#
#     # Проверяем, что пользователь с таким ID существует в нашей БД
#     async with AsyncSessionLocal() as db:
#         user = await get_user_by_chat_id_or_username(db, chat_id=assignee_id)
#         if not user:
#             await MessageManager.add_and_send(
#                 state, message,
#                 "⚠️ Пользователь не найден в базе данных. Возможно, он ещё не запускал бота.\n"
#                 "Попросите его нажать /start, чтобы зарегистрироваться."
#             )
#             return
#
#         # ✅ Пользователь найден! Сохраняем его ID в состояние
#         await state.update_data(assignee_id=user.id)
#         # Можно также сохранить кандидата для подтверждения
#         await state.update_data(
#             assignee_candidate_id=user.id,
#             assignee_candidate_name=user.username or user.first_name or str(user.telegram_chat_id)
#         )
#
#     # Отправляем подтверждение, как при обычном вводе
#     await state.set_state(CreateTaskStates.waiting_for_assignee_confirm)
#     await message.answer(
#         f"👤 Найден пользователь: {user.username or user.first_name} (ID: {user.telegram_chat_id})\n"
#         "Назначить его исполнителем?",
#         reply_markup=get_confirm_keyboard(user.id)
#     )
