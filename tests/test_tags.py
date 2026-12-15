"""Тести міток на картках товарів, міграції бази та швидких кнопок у формі товару."""
import csv
import io
import sqlite3

import pytest

from models import (PRODUCT_TAGS, add_product, get_all_products, get_product, init_db,
                    join_tags, split_tags)

VALID_FORM = {
    'name': 'Мило', 'description': '', 'price': '25', 'stock': '4',
    'delivery': '0', 'sale_price': '', 'sale_color': 'red', 'image': '',
}


def seed(app, name, tags='', description=''):
    with app.app_context():
        return add_product(name, description, 100, 5, tags=tags)


def post_product(client, **overrides):
    data = {**VALID_FORM, **overrides}
    return client.post('/admin/products/new', data=data, follow_redirects=True)


# ---------- допоміжні функції ----------

def test_split_tags_ignores_unknown_and_empty():
    assert split_tags('Бестселер,Невідома,Новинка') == ['Бестселер', 'Новинка']
    assert split_tags('') == []
    assert split_tags(None) == []


def test_join_tags_keeps_only_allowed_in_fixed_order():
    assert join_tags(['Новинка', 'Хакер', 'Бестселер']) == 'Бестселер,Новинка'
    assert join_tags([]) == ''


# ---------- форма товару ----------

def test_admin_saves_selected_tags(app, client):
    post_product(client, tags=['Ексклюзив', 'Бестселер'])

    with app.app_context():
        assert get_all_products()[0]['tags'] == 'Ексклюзив,Бестселер'


def test_admin_ignores_unknown_tags(app, client):
    post_product(client, tags=['Бестселер', '<script>alert(1)</script>'])

    with app.app_context():
        assert get_all_products()[0]['tags'] == 'Бестселер'


def test_admin_product_without_tags(app, client):
    post_product(client)

    with app.app_context():
        assert get_all_products()[0]['tags'] == ''


def test_admin_edit_changes_and_clears_tags(app, client):
    pid = seed(app, 'Мило', tags='Новинка')

    client.post(f'/admin/products/{pid}/edit', data={**VALID_FORM, 'tags': ['Хіт продажів']})
    with app.app_context():
        assert get_product(pid)['tags'] == 'Хіт продажів'

    client.post(f'/admin/products/{pid}/edit', data=VALID_FORM)   # жодної галочки
    with app.app_context():
        assert get_product(pid)['tags'] == ''


def test_form_shows_all_tags_and_marks_current(app, client):
    pid = seed(app, 'Мило', tags='Бестселер')

    html = client.get(f'/admin/products/{pid}/edit').get_data(as_text=True)

    for tag in PRODUCT_TAGS:
        assert f'value="{tag}"' in html
    assert 'value="Бестселер" checked' in html
    assert 'value="Новинка" checked' not in html


def test_form_has_quick_fill_buttons(client):
    html = client.get('/admin/products/new').get_data(as_text=True)

    assert 'data-fill="delivery" data-value="99"' in html
    assert 'data-fill="delivery" data-value="0"' in html
    assert 'data-fill="stock" data-value="99"' in html
    # кнопки швидких значень не відправляють форму
    assert 'type="button" data-fill="stock"' in html


def test_submit_script_ignores_quick_fill_buttons(client):
    html = client.get('/shop').get_data(as_text=True)

    assert 'e.submitter' in html


# ---------- картка товару ----------

def test_shop_card_shows_tags_instead_of_description(app, anon_client):
    seed(app, 'Мило', tags='Ексклюзив,Бестселер', description='Дуже довгий опис товару')

    html = anon_client.get('/shop').get_data(as_text=True)

    assert '<span class="tag tag-blue">Ексклюзив</span>' in html
    assert '<span class="tag tag-orange">Бестселер</span>' in html
    assert 'Дуже довгий опис товару' not in html


def test_home_cards_show_tags(app, anon_client):
    with app.app_context():
        add_product('Мило', '', 100, 5, sale_price=50, tags='Новинка')

    html = anon_client.get('/').get_data(as_text=True)

    assert 'tag tag-green">Новинка' in html


def test_description_is_still_searchable(app, anon_client):
    seed(app, 'Мило', description='аромат лимона')

    assert 'Мило' in anon_client.get('/shop?q=лимона').get_data(as_text=True)


def test_card_without_tags_keeps_empty_badge_row(app, anon_client):
    seed(app, 'Мило')

    html = anon_client.get('/shop').get_data(as_text=True)

    assert 'class="item-badges"' in html
    assert 'class="tag ' not in html


def test_tags_are_in_badge_row_not_in_description(app, anon_client):
    seed(app, 'Мило', tags='Новинка')

    html = anon_client.get('/shop').get_data(as_text=True)
    badges = html.split('class="item-badges"')[1].split('class="item-img"')[0]

    assert 'Новинка' in badges
    assert 'item-desc' not in html


def test_card_shows_at_most_three_tags(app, anon_client):
    seed(app, 'Мило', tags=','.join(PRODUCT_TAGS))

    html = anon_client.get('/shop').get_data(as_text=True)

    assert html.count('<span class="tag tag-') == 3


def test_delivery_badge_is_next_to_tags(app, anon_client):
    with app.app_context():
        add_product('Мило', '', 100, 5, delivery=0, tags='Новинка')

    badges = anon_client.get('/shop').get_data(as_text=True).split('class="item-badges"')[1].split('class="item-img"')[0]

    assert 'Новинка' in badges
    assert 'Доставка 0₴' in badges


# ---------- API та експорт ----------

def test_api_returns_tags_field(client):
    created = client.post('/api/products', json={'name': 'Чай', 'price': 50}).json

    assert created['tags'] == ''


def test_api_put_and_patch_keep_tags(app, client):
    pid = seed(app, 'Мило', tags='Бестселер')

    client.put(f'/api/products/{pid}', json={'name': 'Нове мило', 'price': 30})
    with app.app_context():
        assert get_product(pid)['tags'] == 'Бестселер'

    client.patch(f'/api/products/{pid}', json={'price': 35})
    with app.app_context():
        assert get_product(pid)['tags'] == 'Бестселер'


def test_csv_export_contains_tags(app, client):
    seed(app, 'Мило', tags='Бестселер,Новинка')

    text = client.get('/admin/products/export.csv').data.decode('utf-8')
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))

    assert rows[0][-1] == 'мітки'
    assert rows[1][-1] == 'Бестселер,Новинка'


# ---------- міграція старої бази ----------

OLD_SCHEMA = """
CREATE TABLE products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    price REAL NOT NULL CHECK (price >= 0),
    stock INTEGER NOT NULL DEFAULT 0,
    image TEXT,
    delivery REAL NOT NULL DEFAULT 0,
    sale_price REAL,
    sale_color TEXT NOT NULL DEFAULT 'red'
);
INSERT INTO products (name, description, price) VALUES ('Старий А', 'Ексклюзив', 10);
INSERT INTO products (name, description, price) VALUES ('Старий Б', 'Звичайний опис', 20);
"""


def test_old_database_gets_tags_column(app, tmp_path):
    old_db = tmp_path / 'old.db'
    connection = sqlite3.connect(old_db)
    connection.executescript(OLD_SCHEMA)
    connection.close()
    app.config['DATABASE'] = str(old_db)

    with app.app_context():
        init_db()
        products = {p['name']: p for p in get_all_products()}

    assert products['Старий А']['tags'] == 'Ексклюзив'      # перенесено з опису
    assert products['Старий А']['description'] == ''
    assert products['Старий Б']['tags'] == ''
    assert products['Старий Б']['description'] == 'Звичайний опис'


def test_migration_runs_only_once(app, tmp_path):
    old_db = tmp_path / 'old.db'
    connection = sqlite3.connect(old_db)
    connection.executescript(OLD_SCHEMA)
    connection.close()
    app.config['DATABASE'] = str(old_db)

    with app.app_context():
        init_db()
        pid = [p['id'] for p in get_all_products() if p['name'] == 'Старий Б'][0]
        connection = sqlite3.connect(old_db)
        connection.execute("UPDATE products SET description = 'Бестселер', tags = '' WHERE id = ?", (pid,))
        connection.commit()
        connection.close()
        init_db()                                            # повторний запуск
        assert get_product(pid)['description'] == 'Бестселер'   # нічого не перенесено вдруге
        assert get_product(pid)['tags'] == ''


def test_new_database_has_tags_column(app):
    with app.app_context():
        pid = add_product('Мило', '', 10, 1, tags='Новинка')
        assert get_product(pid)['tags'] == 'Новинка'