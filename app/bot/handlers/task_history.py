from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models import User

from app.models.task_event import TaskEvent
from app.models.task import Task
from app.services.user_service import get_user_by_chat_id_or_username
from app.bot.utils.message_manager import MessageManager
from app.bot.dialogs.keyboards import get_return_keyboard

router = Router()


@router.callback_query(lambda c: c.data.startswith("task_history_"))
async def task_history_callback(callback: types.CallbackQuery, state: FSMContext, db: AsyncSession, t):
    task_id = int(callback.data.split("_")[2])

    user = await get_user_by_chat_id_or_username(db, chat_id=str(callback.message.chat.id))
    if not user:
        await callback.message.answer(t("errors.user_not_found_start"))
        return

    task = await db.get(Task, task_id)
    if not task:
        await callback.message.answer(t("tasks.not_found"))
        return

    if task.created_by_id != user.id and task.assignee_id != user.id:
        await callback.message.answer(t("history.no_permission"))
        return

    result = await db.execute(
        select(TaskEvent).where(TaskEvent.task_id == task_id).order_by(TaskEvent.created_at)
    )
    events = result.scalars().all()

    if not events:
        await callback.message.answer(t("history.empty"))
        return

    lines = [t("history.header", task_id=task_id, title=task.title)]
    for ev in events:
        # имя пользователя (если есть)
        actor = ""
        if ev.user_id:
            actor_user = await db.get(User, ev.user_id)
            if actor_user:
                actor = actor_user.username or actor_user.first_name or str(actor_user.telegram_chat_id)
        event_text = t(f"history.event.{ev.event_type.value}", actor=actor) if actor else t(f"history.event.{ev.event_type.value}_system")
        date = ev.created_at.strftime('%d.%m.%Y %H:%M')
        line = f"📅 {date} - {event_text}"
        if ev.comment:
            line += f"\n   💬 {ev.comment}"
        lines.append(line)

    await MessageManager.add_and_send(state, callback.message, "\n".join(lines), reply_markup=get_return_keyboard(t))
    await callback.answer()
