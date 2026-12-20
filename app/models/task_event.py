import enum
from datetime import datetime
from sqlalchemy import Column, DateTime, Enum as SQLEnum, ForeignKey, Integer, Text
from sqlalchemy.orm import relationship
from app.core.database import Base


class TaskEventTypeEnum(enum.Enum):
    created = "created"                    # задача создана
    assigned = "assigned"                  # назначен исполнитель
    accepted = "accepted"                  # исполнитель принял
    declined = "declined"                  # исполнитель отказался
    completed = "completed"                # исполнитель/создатель выполнил
    review_requested = "review_requested"  # отправлена на проверку
    approved = "approved"                  # создатель утвердил
    rework = "rework"                      # возвращена на доработку
    cancelled = "cancelled"                # отменена (так же и по неактивности)
    deleted = "deleted"                    # удалена
    archived = "archived"                  # архивирована


class TaskEvent(Base):
    __tablename__ = "task_events"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(SQLEnum(TaskEventTypeEnum), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # кто совершил действие (None за системой/Celery)
    comment = Column(Text, nullable=True)                             # комментарий (например, причина доработки)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    task = relationship("Task", back_populates="events")
    user = relationship("User", foreign_keys=[user_id])
