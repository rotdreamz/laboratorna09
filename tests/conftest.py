import pytest

from app import app as flask_app
from models import init_db

TEST_ADMIN_PASSWORD = 'test-password'   # той самий пароль використовує tests/test_auth.py


@pytest.fixture
def app(tmp_path):
    """Flask-застосунок з окремою тимчасовою базою даних.

    tmp_path створює нову порожню директорію для кожного тесту,
    тому робоча база db.sqlite ніколи не змінюється.
    """
    old_database = flask_app.config['DATABASE']
    old_password = flask_app.config['ADMIN_PASSWORD']
    flask_app.config['TESTING'] = True
    flask_app.config['DATABASE'] = str(tmp_path / 'test.db')
    flask_app.config['ADMIN_PASSWORD'] = TEST_ADMIN_PASSWORD
    with flask_app.app_context():
        init_db()
    yield flask_app
    flask_app.config['DATABASE'] = old_database
    flask_app.config['ADMIN_PASSWORD'] = old_password


@pytest.fixture
def anon_client(app):
    """Тестовий клієнт без входу: так сайт бачить звичайний відвідувач."""
    return app.test_client()


@pytest.fixture
def client(app):
    """Тестовий клієнт, який уже увійшов як адміністратор.

    Більшість тестів перевіряють роботу адмін-панелі та API, а не вхід,
    тому вхід виконано заздалегідь. Перевірки входу є в test_auth.py.
    """
    test_client = app.test_client()
    with test_client.session_transaction() as sess:
        sess['is_admin'] = True
    return test_client


@pytest.fixture
def product(client):
    """Готовий товар у тестовій БД (створений через API)."""
    response = client.post('/api/products', json={
        'name': 'Чай', 'price': 50, 'stock': 10,
    })
    return response.json