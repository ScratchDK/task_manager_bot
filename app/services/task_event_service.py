from sqlalchemy.ext.asyncio import AsyncSession
from app.models.task_event import TaskEvent, TaskEventTypeEnum


async def log_task_event(db: AsyncSession, task_id: int, event_type: TaskEventTypeEnum, user_id: int | None = None,
                         comment: str | None = None,) -> TaskEvent:

    event = TaskEvent(
        task_id=task_id,
        event_type=event_type,
        user_id=user_id,
        comment=comment,
    )

    db.add(event)
    # commit - на усмотрение вызывающего (чтобы не делать лишний commit внутри транзакции)
    return event
