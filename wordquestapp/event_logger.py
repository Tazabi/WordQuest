import uuid
from datetime import datetime, timezone
from data_models import db, Event

def _new_event_id() -> str:
    return 'evt_' + uuid.uuid4().hex[:12]


def log_event(event_type: str, email: str, **meta) -> Event:
    """Единая точка записи. Не коммитит — коммит на вызывающей стороне."""
    ev = Event(
        event_id=_new_event_id(),
        type=event_type,
        ts=datetime.now(timezone.utc),
        email=email.lower().strip(),
        meta=meta,
    )
    db.session.add(ev)
    return ev


# --- типизированные обёртки: контракт по meta виден прямо в сигнатуре ---

def log_register(email, source='unknown', locale='ru-RU'):
    return log_event('register', email, source=source, locale=locale)


def log_login(email, streak: int):
    return log_event('login', email, streak=streak, streak_extended=True)


def log_lesson(email, *, lesson_id, lesson_title,
               new_words, reviewed_words, correct, total, duration_sec):
    return log_event('lesson', email,
        lesson_id=lesson_id,
        lesson_title=lesson_title,
        new_words=new_words,
        reviewed_words=reviewed_words,
        correct=correct,
        total=total,
        duration_sec=duration_sec,
    )


def log_review(email, *, session_id,
               new_words, reviewed_words, correct, total, duration_sec):
    return log_event('review', email,
        session_id=session_id,
        new_words=new_words,
        reviewed_words=reviewed_words,
        correct=correct,
        total=total,
        duration_sec=duration_sec,
    )