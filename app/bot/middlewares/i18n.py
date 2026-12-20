from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.i18n import get_text
from app.services.user_service import get_user_by_chat_id_or_username


class I18nMiddleware(BaseMiddleware):
    """
    Кладёт lang и t() в data.
    """

    async def __call__(self, handler, event, data):
        from_user = None
        if isinstance(event, (Message, CallbackQuery)):
            from_user = event.from_user
        lang = "ru"
        if from_user:
            db = data.get("db")
            if db:
                user = await get_user_by_chat_id_or_username(db, chat_id=str(from_user.id))
                if user and user.language:
                    lang = user.language
        data["lang"] = lang
        data["t"] = lambda key, **kw: get_text(lang, key, **kw)
        return await handler(event, data)
