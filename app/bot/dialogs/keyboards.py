from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, ReplyKeyboardMarkup)

from app.models import User


# Reply-кнопка = отправка текста в чат, message.text
# Inline-кнопка = callback-запрос боту

# --- Кнопки ---
def add_translate_button(task_id: int, t):
    """Возвращает инлайн-кнопку перевода задачи."""
    return [InlineKeyboardButton(text=t("buttons.translate"), callback_data=f"translate_task_{task_id}")]

def add_return_button(t):
    """Возвращает инлайн-кнопку возврата в главное меню."""
    return [InlineKeyboardButton(text=t("buttons.return_to_main_menu"), callback_data="return_to_main_menu")]

def add_return_reply_button(t):
    """Возвращает Reply-кнопку возврата в главное меню."""
    return [KeyboardButton(text=t("buttons.return_to_main_menu"))]


# --- Клавиатуры ---
# TODO: Пока не понятно почему не работает так как описано в инструкции, потом разобраться!
# def get_contact_keyboard():
#     """Клавиатура с кнопкой выбора контакта."""
#     button = KeyboardButton(text="👤 Выбрать из контактов", request_contact=True)
#     return ReplyKeyboardMarkup(keyboard=[[button]], resize_keyboard=True, one_time_keyboard=True)

def get_translate_keyboard(task_id: int, t):
    """Клавиатура с кнопкой перевода."""
    button = [InlineKeyboardButton(text=t("buttons.translate"), callback_data=f"translate_task_{task_id}")]
    return InlineKeyboardMarkup(inline_keyboard=[button])


def get_assignee_confirm_task_keyboard(task_id: int, t, need_translate: bool = False):
    """Клавиатура с кнопками принятия задачи, для исполнителя."""
    buttons = [
        [
            InlineKeyboardButton(text=t("buttons.accept"), callback_data=f"accept_task_{task_id}"),
            InlineKeyboardButton(text=t("buttons.decline"), callback_data=f"decline_task_{task_id}"),
        ],
    ]
    if need_translate:
        buttons.append(add_translate_button(task_id, t))

    buttons.append(add_return_button(t))
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_return_keyboard(t):
    """Клавиатура с кнопкой возврата в меню."""
    return InlineKeyboardMarkup(inline_keyboard=[add_return_button(t)])


def get_confirm_task_keyboard(task_id: int, t):
    buttons = [
        InlineKeyboardButton(text=t("buttons.approve"), callback_data=f"approve_task_{task_id}"),
        InlineKeyboardButton(text=t("buttons.rework"), callback_data=f"rework_task_{task_id}"),
    ]
    return InlineKeyboardMarkup(inline_keyboard=[buttons])


def get_priority_keyboard(t):
    """Клавиатура для выбора приоритета."""
    buttons = [
        [KeyboardButton(text=t("buttons.priority_high"))],
        [KeyboardButton(text=t("buttons.priority_medium"))],
        [KeyboardButton(text=t("buttons.priority_low"))],
    ]
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True, one_time_keyboard=True)


def get_due_date_keyboard(t):
    """Клавиатура для быстрого выбора даты."""
    buttons = [
        [KeyboardButton(text=t("buttons.due_in_hour")), KeyboardButton(text=t("buttons.due_tomorrow"))],
        [KeyboardButton(text=t("buttons.due_in_3_days")), KeyboardButton(text=t("buttons.due_in_week"))],
        [KeyboardButton(text=t("buttons.skip"))],
    ]
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True, one_time_keyboard=True)


def get_confirm_keyboard(user_id: int, t):
    """Клавиатура для подтверждения назначения."""
    buttons = [
        [
            InlineKeyboardButton(text=t("buttons.yes"), callback_data=f"assign_confirm_{user_id}"),
            InlineKeyboardButton(text=t("buttons.no"), callback_data="assign_cancel"),
        ],
        add_return_button(t),
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_copy_or_menu_keyboard(t):
    """Клавиатура: сформировать сообщение или вернуться в меню."""
    buttons = [
        [InlineKeyboardButton(text=t("buttons.form_message"), callback_data="copy_message_start")],
        add_return_button(t),
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_copy_actions_keyboard(user_id: int | None, task_id: int, t, username: str = None):
    """Клавиатура для шага копирования: скопировать, написать, в меню."""
    buttons = [
        [InlineKeyboardButton(text=t("buttons.copy_text"), callback_data=f"copy_message_{task_id}")],
    ]

    if username:
        # Если есть username, используем https-ссылку
        buttons.append([InlineKeyboardButton(
            text=t("buttons.write_to_assignee"),
            url=f"https://t.me/{username}",
        )])
    elif user_id:
        # Если username нет, пробуем tg:// (может сработать, если приватность позволяет)
        # TODO: Проверить почему при одних и тех же вроде настройках то есть ошибки то нет!
        buttons.append([InlineKeyboardButton(
            text=t("buttons.write_to_assignee"),
            url=f"tg://user?id={user_id}",
        )])

    buttons.append(add_return_button(t))
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_assignee_keyboard(users: list[User], t) -> InlineKeyboardMarkup:
    """Создаёт клавиатуру с частыми исполнителями."""
    buttons = []
    for user in users[:3]:
        display_name = user.username or user.first_name or str(user.telegram_chat_id)
        buttons.append([
            InlineKeyboardButton(
                text=f"👤 {display_name}",
                callback_data=f"assignee_fast_{user.id}",
            )
        ])

    buttons.append(add_return_button(t))
    return InlineKeyboardMarkup(inline_keyboard=buttons)
