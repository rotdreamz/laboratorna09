"""Тести захисту адмін-панелі: вхід за паролем, вихід, закриті сторінки та API."""
import pytest

from models import add_product, get_all_products

TEST_ADMIN_PASSWORD = 'test-password'   # має збігатися з паролем у tests/conftest.py

ADMIN_URLS = [
    '/admin/',
    '/admin/products',
    '/admin/products/new',
    '/admin/products/export.csv',
    '/admin/orders',
    '/admin/clients',
    '/admin/clients/new',
    '/admin/feedback',
]


def login(client, password=TEST_ADMIN_PASSWORD, **query):
    return client.post('/admin/login', data={'password': password}, query_string=query)


# ---------- сторінки адмін-панелі закриті ----------

@pytest.mark.parametrize('url', ADMIN_URLS)
def test_admin_pages_redirect_to_login(anon_client, url):
    response = anon_client.get(url)

    assert response.status_code == 302
    assert '/admin/login' in response.headers['Location']


def test_redirect_remembers_requested_page(anon_client):
    response = anon_client.get('/admin/products')

    location = response.headers['Location']
    assert location.startswith('/admin/login?next=')
    assert location.endswith('/admin/products') or location.endswith('%2Fadmin%2Fproducts')


def test_anonymous_cannot_change_products(app, anon_client):
    data = {'name': 'Мило', 'price': '25', 'stock': '4'}

    response = anon_client.post('/admin/products/new', data=data)

    assert response.status_code == 302
    with app.app_context():
        assert get_all_products() == []


def test_anonymous_cannot_delete_product(app, anon_client):
    with app.app_context():
        pid = add_product('Мило', None, 25, 4)

    anon_client.post(f'/admin/products/{pid}/delete')

    with app.app_context():
        assert len(get_all_products()) == 1


def test_csv_export_is_not_exposed_to_anonymous(app, anon_client):
    with app.app_context():
        add_product('Секретний товар', None, 25, 4)

    response = anon_client.get('/admin/products/export.csv')

    assert response.status_code == 302
    assert 'Секретний товар' not in response.get_data(as_text=True)


# ---------- вхід ----------

def test_login_page_is_open(anon_client):
    response = anon_client.get('/admin/login')

    assert response.status_code == 200
    assert 'type="password"' in response.get_data(as_text=True)


def test_login_with_correct_password(anon_client):
    response = login(anon_client)

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/admin/')
    assert anon_client.get('/admin/').status_code == 200


def test_login_with_wrong_password(anon_client):
    response = login(anon_client, password='wrong')

    assert response.status_code == 401
    assert 'Невірний пароль' in response.get_data(as_text=True)
    assert anon_client.get('/admin/').status_code == 302


@pytest.mark.parametrize('password', ['', ' ', TEST_ADMIN_PASSWORD + 'x', TEST_ADMIN_PASSWORD.upper()])
def test_login_rejects_similar_passwords(anon_client, password):
    assert login(anon_client, password=password).status_code == 401


def test_login_without_password_field(anon_client):
    response = anon_client.post('/admin/login', data={})

    assert response.status_code == 401


def test_login_redirects_to_requested_page(anon_client):
    response = login(anon_client, next='/admin/products')

    assert response.headers['Location'].endswith('/admin/products')


@pytest.mark.parametrize('target', ['https://evil.example/', '//evil.example/', '/shop', 'admin'])
def test_login_ignores_foreign_redirect_target(anon_client, target):
    response = login(anon_client, next=target)

    assert response.headers['Location'].endswith('/admin/')


def test_cyrillic_password_works(app, anon_client):
    app.config['ADMIN_PASSWORD'] = 'пароль-Лимон-123'

    assert login(anon_client, password='пароль-Лимон-123').status_code == 302


def test_login_impossible_when_password_not_configured(app, anon_client):
    app.config['ADMIN_PASSWORD'] = ''

    for password in ('', 'anything'):
        response = login(anon_client, password=password)

        assert response.status_code == 401
        assert 'не налаштовано' in response.get_data(as_text=True)
    assert anon_client.get('/admin/').status_code == 302


def test_logged_in_user_is_sent_away_from_login_page(client):
    response = client.get('/admin/login')

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/admin/')


# ---------- вихід ----------

def test_logout_closes_admin_panel(anon_client):
    login(anon_client)
    assert anon_client.get('/admin/').status_code == 200

    response = anon_client.get('/admin/logout')

    assert response.status_code == 302
    assert anon_client.get('/admin/').status_code == 302


def test_logout_keeps_cart(app, anon_client):
    with app.app_context():
        pid = add_product('Мило', None, 25, 4)
    anon_client.post(f'/cart/add/{pid}')
    login(anon_client)

    anon_client.get('/admin/logout')

    with anon_client.session_transaction() as sess:
        assert sess['cart'] == {str(pid): 1}


def test_logout_link_only_for_admin(anon_client):
    assert 'Вийти' not in anon_client.get('/shop').get_data(as_text=True)

    login(anon_client)

    assert 'Вийти' in anon_client.get('/shop').get_data(as_text=True)


# ---------- публічна частина лишається відкритою ----------

@pytest.mark.parametrize('url', ['/', '/shop', '/cart', '/feedback', '/health', '/api/products'])
def test_public_pages_stay_open(anon_client, url):
    assert anon_client.get(url).status_code == 200


# ---------- API: читати можна всім, змінювати лише адміністратору ----------

def test_api_read_is_public(app, anon_client):
    with app.app_context():
        pid = add_product('Мило', None, 25, 4)

    assert anon_client.get('/api/products').status_code == 200
    assert anon_client.get(f'/api/products/{pid}').status_code == 200


@pytest.mark.parametrize('method', ['post', 'put', 'patch', 'delete'])
def test_api_changes_require_admin(app, anon_client, method):
    with app.app_context():
        pid = add_product('Мило', None, 25, 4)
    url = '/api/products' if method == 'post' else f'/api/products/{pid}'

    response = getattr(anon_client, method)(url, json={'name': 'Хак', 'price': 1})

    assert response.status_code == 401
    assert response.json['error'] == 'Потрібна авторизація адміністратора'
    with app.app_context():
        products = get_all_products()
        assert [(p['name'], p['price']) for p in products] == [('Мило', 25)]


def test_api_changes_work_after_login(anon_client):
    login(anon_client)

    response = anon_client.post('/api/products', json={'name': 'Чай', 'price': 50})

    assert response.status_code == 201


def test_session_cookie_is_samesite_lax(anon_client):
    response = login(anon_client)

    assert 'SameSite=Lax' in response.headers.get('Set-Cookie', '')