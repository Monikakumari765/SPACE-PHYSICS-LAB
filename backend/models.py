from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Integer, String, Text

from database import Base


def utc_now():
    return datetime.now(timezone.utc)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    page = Column(String(120), nullable=False, index=True)
    role = Column(String(32), nullable=False)
    content = Column(Text, nullable=False)
    language = Column(String(12), nullable=False, default="en-US")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


class TelemetryLog(Base):
    __tablename__ = "telemetry_logs"

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String(120), nullable=False, index=True)
    metric_label = Column(String(200), nullable=False)
    metric_value = Column(String, nullable=False)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
