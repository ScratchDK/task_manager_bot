from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.user_service import get_user_by_chat_id_or_username


# TODO: Пока что в мусор, идея себя не оправдала
class UserMiddleware(BaseMiddleware):
    """
    Достаёт пользователя из БД по telegram_id и кладёт в data["user"].

    В хендлере пользователь доступен как аргумент `user`:
        async def handler(message: Message, user: User | None):
            ...
    """

    async def __call__(
            self,
            handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
            event: TelegramObject,
            data: Dict[str, Any],
    ) -> Any:

        from_user = None
        if isinstance(event, (Message, CallbackQuery)):  # Проверяем что event экземпляр Message, CallbackQuery, не Update потому что нужно потом будет достать данные тг
            from_user = event.from_user

        user = None
        if from_user:
            db: AsyncSession = data.get("db")
            if db:
                user = await get_user_by_chat_id_or_username(db, chat_id=str(from_user.id))

        data["user"] = user
        return await handler(event, data)
