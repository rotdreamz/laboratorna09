"""Тести категорій: вибір у формі товару, фільтр у каталозі, головна сторінка, скрипт розкладання."""
import csv
import io
import sqlite3

import pytest

from categorize import guess_category
from models import (add_product, get_all_products, get_categories, get_product, init_db,
                    search_products)
from routes.shop import PER_PAGE

VALID_FORM = {
    'name': 'Мило', 'description': '', 'price': '25', 'stock': '4',
    'delivery': '0', 'sale_price': '', 'sale_color': 'red', 'image': '', 'category': '',
}


def seed(app, name, category='', **kwargs):
    with app.app_context():
        return add_product(name, '', 100, 5, category=category, **kwargs)


def post_product(client, **overrides):
    return client.post('/admin/products/new', data={**VALID_FORM, **overrides},
                       follow_redirects=True)


# ---------- форма товару ----------

def test_admin_saves_new_category(app, client):
    post_product(client, category='Волосся')

    with app.app_context():
        assert get_all_products()[0]['category'] == 'Волосся'


def test_admin_reuses_existing_category_ignoring_case(app, client):
    seed(app, 'Шампунь', category='Волосся')

    post_product(client, name='Бальзам', category='волосся')

    with app.app_context():
        assert {p['category'] for p in get_all_products()} == {'Волосся'}


def test_admin_trims_extra_spaces_in_category(app, client):
    post_product(client, category='   Для    дому  ')

    with app.app_context():
        assert get_all_products()[0]['category'] == 'Для дому'


def test_admin_rejects_too_long_category(app, client):
    response = post_product(client, category='а' * 41)

    assert 'class="flash error"' in response.get_data(as_text=True)
    with app.app_context():
        assert get_all_products() == []


def test_category_is_optional(app, client):
    post_product(client)

    with app.app_context():
        assert get_all_products()[0]['category'] == ''


def test_edit_changes_and_clears_category(app, client):
    pid = seed(app, 'Мило', category='Гігієна')
    form = {**VALID_FORM}

    client.post(f'/admin/products/{pid}/edit', data={**form, 'category': 'Побутова хімія'})
    with app.app_context():
        assert get_product(pid)['category'] == 'Побутова хімія'

    client.post(f'/admin/products/{pid}/edit', data=form)
    with app.app_context():
        assert get_product(pid)['category'] == ''


def test_form_offers_existing_categories(app, client):
    seed(app, 'Шампунь', category='Волосся')
    seed(app, 'Мило', category='Гігієна')

    html = client.get('/admin/products/new').get_data(as_text=True)

    assert '<option value="Волосся">' in html
    assert '<option value="Гігієна">' in html
    assert 'list="category-list"' in html


def test_form_prefills_current_category(app, client):
    pid = seed(app, 'Шампунь', category='Волосся')

    html = client.get(f'/admin/products/{pid}/edit').get_data(as_text=True)

    assert 'value="Волосся"' in html


def test_categories_are_sorted_and_counted(app):
    seed(app, 'А', category='Гігієна')
    seed(app, 'Б', category='Волосся')
    seed(app, 'В', category='Волосся')
    seed(app, 'Г')                                   # без категорії не рахується

    with app.app_context():
        result = [(c['name'], c['count']) for c in get_categories()]

    assert result == [('Волосся', 2), ('Гігієна', 1)]


# ---------- каталог ----------

def test_shop_filters_by_category(app, anon_client):
    seed(app, 'Шампунь', category='Волосся')
    seed(app, 'Мило', category='Гігієна')

    html = anon_client.get('/shop?category=Волосся').get_data(as_text=True)
    cards = html.split('class="catalog"')[1]

    assert 'Шампунь' in cards
    assert 'Мило' not in cards


def test_shop_category_with_search(app, anon_client):
    seed(app, 'Шампунь ромашка', category='Волосся')
    seed(app, 'Шампунь м’ятний', category='Гігієна')

    html = anon_client.get('/shop?category=Волосся&q=шампунь').get_data(as_text=True)
    cards = html.split('class="catalog"')[1]

    assert 'ромашка' in cards
    assert 'м’ятний' not in cards


def test_shop_pagination_keeps_category(app, anon_client):
    for i in range(PER_PAGE + 2):
        seed(app, f'Товар {i:02d}', category='Волосся')

    html = anon_client.get('/shop?category=Волосся').get_data(as_text=True)
    pagination = html.split('class="pagination"')[1]

    assert 'page=2' in pagination
    assert 'category=' in pagination


def test_shop_shows_category_chips_with_counts(app, anon_client):
    seed(app, 'Шампунь', category='Волосся')
    seed(app, 'Бальзам', category='Волосся')

    html = anon_client.get('/shop?category=Волосся').get_data(as_text=True)
    chips = html.split('aria-label="Категорії товарів"')[1].split('</nav>')[0]

    assert 'class="active"' in chips
    assert '<small>2</small>' in chips


def test_shop_empty_category_message(anon_client):
    html = anon_client.get('/shop?category=Неіснуюча').get_data(as_text=True)

    assert 'У категорії «Неіснуюча» поки немає товарів' in html


def test_category_filter_is_safe_from_sql_injection(app, anon_client):
    seed(app, 'Мило', category='Гігієна')

    response = anon_client.get("/shop?category=' OR 1=1 --")

    assert response.status_code == 200
    assert 'Мило' not in response.get_data(as_text=True).split('class="catalog"')[-1]


def test_search_products_accepts_category(app):
    seed(app, 'Шампунь', category='Волосся')
    seed(app, 'Мило', category='Гігієна')

    with app.app_context():
        rows, total = search_products('', 'name', 1, 10, 'Гігієна')

    assert total == 1
    assert rows[0]['name'] == 'Мило'


# ---------- головна сторінка ----------

def test_home_shows_categories_with_links(app, anon_client):
    seed(app, 'Шампунь', category='Волосся')

    html = anon_client.get('/').get_data(as_text=True)

    assert 'Категорії:' in html
    assert 'Волосся' in html
    assert 'href="/shop?category=' in html


def test_home_without_categories_has_no_category_block(app, anon_client):
    seed(app, 'Шампунь')

    html = anon_client.get('/').get_data(as_text=True)

    assert 'Категорії:' not in html
    assert 'Популярне' in html


# ---------- API, експорт, міграція ----------

def test_api_returns_category_and_keeps_it_on_put_and_patch(app, client):
    pid = seed(app, 'Мило', category='Гігієна')
    assert client.get(f'/api/products/{pid}').json['category'] == 'Гігієна'

    client.put(f'/api/products/{pid}', json={'name': 'Нове мило', 'price': 30})
    client.patch(f'/api/products/{pid}', json={'price': 35})

    with app.app_context():
        assert get_product(pid)['category'] == 'Гігієна'


def test_csv_has_category_column(app, client):
    seed(app, 'Мило', category='Гігієна')

    text = client.get('/admin/products/export.csv').data.decode('utf-8')
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))

    assert 'категорія' in rows[0]
    assert rows[1][rows[0].index('категорія')] == 'Гігієна'


def test_old_database_gets_category_column(app, tmp_path):
    old_db = tmp_path / 'old.db'
    connection = sqlite3.connect(old_db)
    connection.executescript(
        "CREATE TABLE products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
        "description TEXT, price REAL NOT NULL, stock INTEGER NOT NULL DEFAULT 0, image TEXT, "
        "delivery REAL NOT NULL DEFAULT 0, sale_price REAL, sale_color TEXT NOT NULL DEFAULT 'red');"
        "INSERT INTO products (name, price) VALUES ('Старий', 10);")
    connection.close()
    app.config['DATABASE'] = str(old_db)

    with app.app_context():
        init_db()
        product = get_all_products()[0]

    assert product['category'] == ''
    assert product['tags'] == ''


# ---------- автоматичне розкладання (categorize.py) ----------

@pytest.mark.parametrize('name,expected', [
    ("Шампунь L'Oreal Elseve, 200 мл", 'Волосся'),
    ('Пудра для укладки темного волосся', 'Волосся'),
    ('Безаміачна фарба для волосся', 'Волосся'),
    ('Бальзам після гоління NIVEA MEN', 'Гоління'),
    ('Антиперспірант спрей Rexona', 'Гігієна'),
    ('Антибактеріальні вологі серветки Superfresh', 'Гігієна'),
    ('Капсули для прання Persil', 'Побутова хімія'),
    ('Блок для туалету Bref', 'Побутова хімія'),
    ('Фольга алюмінієва для харчових продуктів', 'Для дому'),
    ('Батарейки Duracell Basic AA', 'Для дому'),
    ('Туш для вій Eveline', 'Макіяж'),
    ('Крем для рук', 'Догляд за тілом'),
    ("Губка лазнева Moxa'm", 'Догляд за тілом'),
    ('Міцелярна вода', 'Догляд за обличчям'),
])
def test_guess_category(name, expected):
    assert guess_category(name) == expected


def test_guess_category_unknown_or_empty():
    assert guess_category('Невідомий предмет') == ''
    assert guess_category('') == ''
    assert guess_category(None) == ''