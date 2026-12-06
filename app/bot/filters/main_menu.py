from aiogram.filters import BaseFilter
from aiogram.types import Message

from app.bot.i18n import get_text


class IsMainMenuButton(BaseFilter):
    """
    Фильтр для Reply-кнопки «В главное меню».

    Срабатывает, если текст сообщения совпадает с переводом
    кнопки возврата в меню для языка пользователя.

    Язык (`lang`) приходит из I18nMiddleware через `data`,
    поэтому запрос в БД здесь не нужен.
    """

    async def __call__(self, message: Message, lang: str = "ru") -> bool:  # TODO: = "ru", временно чтобы не падало с ошибкой
        if not message.text:
            return False
        return message.text == get_text(lang, "buttons.return_to_main_menu")
