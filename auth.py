"""Захист адмін-панелі: вхід за паролем із змінної середовища ADMIN_PASSWORD."""
import hmac

from flask import current_app, session


def is_admin():
    """True, якщо поточний користувач увійшов як адміністратор."""
    return bool(session.get('is_admin'))


def password_configured():
    return bool(current_app.config.get('ADMIN_PASSWORD'))


def check_password(candidate):
    """Порівнює пароль зі збереженим (у сталий час) і не пускає, якщо пароль не налаштовано."""
    expected = current_app.config.get('ADMIN_PASSWORD') or ''
    if not expected:
        return False
    return hmac.compare_digest((candidate or '').encode('utf-8'), expected.encode('utf-8'))