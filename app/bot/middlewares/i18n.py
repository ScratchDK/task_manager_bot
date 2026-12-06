from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.i18n import get_text
from app.services.user_service import get_user_by_chat_id_or_username


class I18nMiddleware(BaseMiddleware):
    """
    В хендлере просто t("menu.help") без возни с user.
    В фильтрах lang уже есть в data.
    Единая точка, где решается 'какой язык'.
    """
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],  # Callable[[A, B], R] - «вызываемое, принимает A и B, возвращает С».
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        from_user = None
        if isinstance(event, (Message, CallbackQuery)):
            from_user = event.from_user

        lang = "ru"
        if from_user:
            db: AsyncSession = data.get("db")
            if db:
                try:
                    user = await get_user_by_chat_id_or_username(db, chat_id=str(from_user.id))
                    if user and user.language:
                        lang = user.language
                except Exception:
                    pass  # fallback на "ru"

        data["lang"] = lang
        data["t"] = lambda key, **kw: get_text(lang, key, **kw)  # Кладем функцию в data чтобы потом подставить значения в хендлере
        return await handler(event, data)
