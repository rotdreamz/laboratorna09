"""Тести магазину: пошук, сортування, пагінація, кошик, замовлення,
форма товару в адмінці та експорт у CSV.

Запит проходить увесь шлях: маршрут, валідація, SQLite (тимчасова БД), відповідь.
"""
import csv
import io

import pytest

from models import (add_client, add_product, create_order, effective_price,
                    get_all_clients, get_all_orders, get_all_products, get_db,
                    get_order_items, get_product, search_products)
from routes.shop import PER_PAGE


# ---------- допоміжні функції ----------

def seed(app, name, price=100, stock=10, description='', sale_price=None):
    """Створює товар у тестовій БД і повертає його id."""
    with app.app_context():
        return add_product(name, description, price, stock, sale_price=sale_price)


def html_of(client, url='/shop', **params):
    response = client.get(url, query_string=params)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def cart_of(client):
    with client.session_transaction() as sess:
        return dict(sess.get('cart', {}))


def add_to_cart(client, product_id, times=1):
    for _ in range(times):
        client.post(f'/cart/add/{product_id}')


def checkout(client, name='Іван', email='ivan@example.com', follow=False):
    return client.post('/checkout', data={'name': name, 'email': email, 'phone': ''},
                       follow_redirects=follow)


def assert_in_order(html, *names):
    positions = [html.index(n) for n in names]
    assert positions == sorted(positions), f'Неправильний порядок: {names}'


# ---------- пошук ----------

@pytest.mark.parametrize('query', ['свічка', 'СВІЧКА', 'Свічка'])
def test_search_ignores_case_for_cyrillic(app, client, query):
    seed(app, 'Свічка ароматична')
    seed(app, 'Мило')

    html = html_of(client, q=query)

    assert 'Свічка ароматична' in html
    assert 'Мило' not in html


def test_search_looks_in_description(app, client):
    seed(app, 'Мило', description='Аромат лимона')
    seed(app, 'Щітка', description='Для посуду')

    html = html_of(client, q='ЛИМОНА')

    assert 'Мило' in html
    assert 'Щітка' not in html


def test_search_without_results_shows_message(app, client):
    seed(app, 'Мило')

    html = html_of(client, q='zzz')

    assert 'Нічого не знайдено' in html
    assert 'Мило' not in html


@pytest.mark.parametrize('query,found,hidden', [
    ('%', 'Знижка 50%', 'Мило'),     # '%' шукається як звичайний символ
    ('_', 'Набір_А', 'Мило'),        # '_' теж
])
def test_search_escapes_like_wildcards(app, client, query, found, hidden):
    seed(app, found)
    seed(app, hidden)

    html = html_of(client, q=query)

    assert found in html
    assert hidden not in html


# ---------- сортування ----------

def test_sort_by_price_ascending_and_descending(app, client):
    seed(app, 'Alpha', price=300)
    seed(app, 'Beta', price=10)
    seed(app, 'Gamma', price=100)

    assert_in_order(html_of(client, sort='price_asc'), 'Beta', 'Gamma', 'Alpha')
    assert_in_order(html_of(client, sort='price_desc'), 'Alpha', 'Gamma', 'Beta')


def test_sort_by_price_uses_sale_price(app, client):
    seed(app, 'Звичайний', price=100)
    seed(app, 'Акційний', price=500, sale_price=20)   # реальна ціна 20

    assert_in_order(html_of(client, sort='price_asc'), 'Акційний', 'Звичайний')
    assert_in_order(html_of(client, sort='price_desc'), 'Звичайний', 'Акційний')


def test_default_sort_by_name_ignores_case(app, client):
    seed(app, 'яблуко')
    seed(app, 'Банан')
    seed(app, 'арбуз')

    assert_in_order(html_of(client), 'арбуз', 'Банан', 'яблуко')


def test_unknown_sort_falls_back_and_is_safe(app, client):
    seed(app, 'Мило')

    html = html_of(client, sort='price_asc; DROP TABLE products')

    assert 'Мило' in html
    with app.app_context():
        assert len(get_all_products()) == 1


# ---------- пагінація ----------

def make_many_products(app):
    names = [f'Item{i:02d}' for i in range(1, PER_PAGE + 3)]
    for name in names:
        seed(app, name)
    return names


def test_pagination_splits_catalog(app, client):
    names = make_many_products(app)

    first = html_of(client)
    second = html_of(client, page=2)

    assert names[0] in first and names[PER_PAGE] not in first
    assert names[PER_PAGE] in second and names[0] not in second


def test_page_out_of_range_shows_last_page(app, client):
    names = make_many_products(app)

    assert names[-1] in html_of(client, page=999)


@pytest.mark.parametrize('page', ['abc', '0', '-5', ''])
def test_invalid_page_shows_first_page(app, client, page):
    names = make_many_products(app)

    assert names[0] in html_of(client, page=page)


def test_pagination_links_keep_search_and_sort(app, client):
    make_many_products(app)

    html = html_of(client, q='Item', sort='price_asc')

    assert 'page=2' in html
    assert 'sort=price_asc' in html


def test_no_pagination_for_single_page(app, client):
    seed(app, 'Мило')
    seed(app, 'Щітка')

    assert 'class="pagination"' not in html_of(client)


def test_search_products_returns_page_and_total(app):
    for i in range(5):
        seed(app, f'Товар {i}')

    with app.app_context():
        rows, total = search_products('', 'name', 1, 2)
        assert (len(rows), total) == (2, 5)
        rows, total = search_products('', 'name', 3, 2)
        assert (len(rows), total) == (1, 5)
        rows, total = search_products('', 'name', 4, 2)
        assert (len(rows), total) == (0, 5)


# ---------- кошик ----------

def test_add_to_cart_counts_quantity(app, client):
    pid = seed(app, 'Мило')

    add_to_cart(client, pid, times=2)

    assert cart_of(client) == {str(pid): 2}


def test_cannot_add_more_than_stock(app, client):
    pid = seed(app, 'Мило', stock=2)

    for _ in range(3):
        response = client.post(f'/cart/add/{pid}', follow_redirects=True)

    assert cart_of(client) == {str(pid): 2}
    assert 'Більше немає в наявності' in response.get_data(as_text=True)


def test_cannot_add_out_of_stock_product(app, client):
    pid = seed(app, 'Мило', stock=0)

    add_to_cart(client, pid)

    assert cart_of(client) == {}


def test_add_unknown_product_shows_error(client):
    response = client.post('/cart/add/999', follow_redirects=True)

    assert 'Товар не знайдено' in response.get_data(as_text=True)
    assert cart_of(client) == {}


def test_cart_counter_in_menu(app, client):
    pid = seed(app, 'Мило')
    add_to_cart(client, pid, times=3)

    assert '<span class="cart-count">3</span>' in html_of(client)


def test_cart_shows_sale_price_and_correct_total(app, client):
    pid = seed(app, 'Мило', price=100, sale_price=80)
    add_to_cart(client, pid, times=2)

    html = html_of(client, '/cart')

    assert '80.00 грн' in html
    assert '100.00 грн' in html           # стара ціна перекреслена
    assert 'Разом: 160.00 грн' in html


def test_update_cart_quantity(app, client):
    pid = seed(app, 'Мило', stock=5)
    add_to_cart(client, pid)

    client.post(f'/cart/update/{pid}', data={'qty': '3'})

    assert cart_of(client) == {str(pid): 3}


def test_update_cart_limits_to_stock(app, client):
    pid = seed(app, 'Мило', stock=5)
    add_to_cart(client, pid)

    client.post(f'/cart/update/{pid}', data={'qty': '99'})

    assert cart_of(client) == {str(pid): 5}


@pytest.mark.parametrize('qty', ['0', '-2'])
def test_update_cart_with_zero_or_negative_removes_item(app, client, qty):
    pid = seed(app, 'Мило')
    add_to_cart(client, pid)

    client.post(f'/cart/update/{pid}', data={'qty': qty})

    assert cart_of(client) == {}


def test_update_cart_with_text_keeps_cart(app, client):
    pid = seed(app, 'Мило')
    add_to_cart(client, pid, times=2)

    response = client.post(f'/cart/update/{pid}', data={'qty': 'abc'})

    assert response.status_code == 302
    assert cart_of(client) == {str(pid): 2}


def test_update_item_not_in_cart_does_nothing(app, client):
    pid = seed(app, 'Мило')

    response = client.post(f'/cart/update/{pid}', data={'qty': '3'})

    assert response.status_code == 302
    assert cart_of(client) == {}


def test_remove_from_cart(app, client):
    first = seed(app, 'Мило')
    second = seed(app, 'Щітка')
    add_to_cart(client, first)
    add_to_cart(client, second)

    client.post(f'/cart/delete/{first}')

    assert cart_of(client) == {str(second): 1}


def test_remove_missing_item_is_safe(client):
    response = client.post('/cart/delete/999')

    assert response.status_code == 302


# ---------- оформлення замовлення ----------

def test_checkout_creates_order_with_sale_price_and_reduces_stock(app, client):
    pid = seed(app, 'Мило', price=100, stock=5, sale_price=80)
    add_to_cart(client, pid, times=2)

    response = checkout(client, follow=True)

    assert 'Замовлення оформлено' in response.get_data(as_text=True)
    assert cart_of(client) == {}
    with app.app_context():
        assert get_product(pid)['stock'] == 3
        orders = get_all_orders()
        assert len(orders) == 1
        assert orders[0]['total'] == 160
        items = get_order_items(orders[0]['id'])
        assert [(i['quantity'], i['price']) for i in items] == [(2, 80)]


def test_checkout_with_empty_cart(client):
    response = checkout(client, follow=True)

    assert 'Кошик порожній' in response.get_data(as_text=True)


@pytest.mark.parametrize('name,email', [
    ('', 'a@b.c'),
    ('   ', 'a@b.c'),
    ('Іван', ''),
    ('Іван', 'no-at-sign'),
])
def test_checkout_invalid_form_creates_nothing(app, client, name, email):
    pid = seed(app, 'Мило')
    add_to_cart(client, pid)

    response = checkout(client, name=name, email=email)

    assert response.status_code == 302
    assert cart_of(client) == {str(pid): 1}
    with app.app_context():
        assert get_all_orders() == []
        assert get_all_clients() == []


def test_checkout_without_form_fields_does_not_crash(app, client):
    pid = seed(app, 'Мило')
    add_to_cart(client, pid)

    response = client.post('/checkout', data={})

    assert response.status_code == 302
    assert cart_of(client) == {str(pid): 1}


def test_checkout_rejects_when_stock_dropped(app, client):
    pid = seed(app, 'Чай', stock=3)
    add_to_cart(client, pid, times=3)
    with app.app_context():                      # хтось інший купив товар
        db = get_db()
        db.execute('UPDATE products SET stock = 1 WHERE id = ?', (pid,))
        db.commit()

    response = checkout(client, follow=True)

    assert 'Недостатньо товару' in response.get_data(as_text=True)
    assert cart_of(client) == {str(pid): 3}
    with app.app_context():
        assert get_all_orders() == []
        assert get_product(pid)['stock'] == 1


def test_checkout_reuses_client_with_same_email(app, client):
    pid = seed(app, 'Мило', stock=5)

    for _ in range(2):
        add_to_cart(client, pid)
        checkout(client)

    with app.app_context():
        assert len(get_all_clients()) == 1
        assert len(get_all_orders()) == 2
        assert get_product(pid)['stock'] == 3


# ---------- моделі: ціна та транзакція замовлення ----------

@pytest.mark.parametrize('price,sale,expected', [
    (100, None, 100),    # немає знижки
    (100, 80, 80),       # звичайна знижка
    (100, 100, 100),     # знижка дорівнює ціні: не знижка
    (100, 150, 100),     # "знижка" більша за ціну: ігнорується
    (100, 0, 0),         # межа: безкоштовно
])
def test_effective_price(price, sale, expected):
    assert effective_price({'price': price, 'sale_price': sale}) == expected


def test_create_order_rejects_insufficient_stock(app):
    pid = seed(app, 'Чай', stock=2)
    with app.app_context():
        client_id = add_client('Іван', 'ivan@example.com', None)

        with pytest.raises(ValueError):
            create_order(client_id, {pid: 5})

        assert get_all_orders() == []
        assert get_product(pid)['stock'] == 2


def test_create_order_unknown_product_raises(app):
    with app.app_context():
        client_id = add_client('Іван', 'ivan@example.com', None)

        with pytest.raises(ValueError):
            create_order(client_id, {999: 1})

        assert get_all_orders() == []


def test_create_order_is_atomic(app):
    # перший товар є, другого не вистачає: не повинно лишитись нічого
    first = seed(app, 'Чай', stock=5)
    second = seed(app, 'Кава', stock=1)
    with app.app_context():
        client_id = add_client('Іван', 'ivan@example.com', None)

        with pytest.raises(ValueError):
            create_order(client_id, {first: 2, second: 3})

        assert get_all_orders() == []
        assert get_product(first)['stock'] == 5
        assert get_product(second)['stock'] == 1


# ---------- адмінка: форма товару ----------

VALID_FORM = {
    'name': 'Мило', 'description': '', 'price': '25', 'stock': '4',
    'delivery': '0', 'sale_price': '', 'sale_color': 'red', 'image': '',
}


def post_new_product(client, **overrides):
    return client.post('/admin/products/new', data={**VALID_FORM, **overrides},
                       follow_redirects=True)


def test_admin_creates_product(app, client):
    response = post_new_product(client)

    assert 'Товар додано' in response.get_data(as_text=True)
    with app.app_context():
        products = get_all_products()
        assert len(products) == 1
        assert products[0]['price'] == 25


def test_admin_accepts_comma_as_decimal_separator(app, client):
    post_new_product(client, price='12,5')

    with app.app_context():
        assert get_all_products()[0]['price'] == 12.5


@pytest.mark.parametrize('field,value', [
    ('price', 'abc'),
    ('price', '-1'),
    ('price', ''),
    ('price', 'nan'),
    ('price', 'inf'),
    ('stock', '-5'),
    ('stock', '3.5'),
    ('stock', ''),
    ('name', '   '),
    ('delivery', '-10'),
    ('sale_price', 'abc'),
    ('sale_price', '150'),    # знижкова ціна більша за звичайну (100)
])
def test_admin_rejects_invalid_product_data(app, client, field, value):
    response = post_new_product(client, **{'price': '100', field: value})

    assert 'class="flash error"' in response.get_data(as_text=True)
    with app.app_context():
        assert get_all_products() == []


def test_admin_replaces_unknown_sale_color(app, client):
    post_new_product(client, sale_price='10', sale_color='<script>')

    with app.app_context():
        assert get_all_products()[0]['sale_color'] == 'red'


def test_admin_edit_saves_changes(app, client):
    pid = seed(app, 'Мило', price=25)

    response = client.post(f'/admin/products/{pid}/edit',
                           data={**VALID_FORM, 'name': 'Нове мило', 'price': '30'},
                           follow_redirects=True)

    assert 'Зміни збережено' in response.get_data(as_text=True)
    with app.app_context():
        product = get_product(pid)
        assert product['name'] == 'Нове мило'
        assert product['price'] == 30


def test_admin_edit_with_invalid_data_keeps_old_values(app, client):
    pid = seed(app, 'Мило', price=25)

    response = client.post(f'/admin/products/{pid}/edit',
                           data={**VALID_FORM, 'price': '-1'}, follow_redirects=True)

    assert 'class="flash error"' in response.get_data(as_text=True)
    with app.app_context():
        assert get_product(pid)['price'] == 25


def test_admin_edit_unknown_product_returns_404(client):
    assert client.get('/admin/products/999/edit').status_code == 404
    assert client.post('/admin/products/999/edit', data=VALID_FORM).status_code == 404


def test_admin_deletes_product(app, client):
    pid = seed(app, 'Мило')

    response = client.post(f'/admin/products/{pid}/delete', follow_redirects=True)

    assert 'Товар видалено' in response.get_data(as_text=True)
    with app.app_context():
        assert get_product(pid) is None


def test_admin_cannot_delete_product_from_order(app, client):
    pid = seed(app, 'Мило')
    with app.app_context():
        client_id = add_client('Іван', 'ivan@example.com', None)
        create_order(client_id, {pid: 1})

    response = client.post(f'/admin/products/{pid}/delete', follow_redirects=True)

    assert 'Не можна видалити товар' in response.get_data(as_text=True)
    with app.app_context():
        assert get_product(pid) is not None


# ---------- експорт у CSV ----------

def test_csv_export_contains_products(app, client):
    seed(app, 'Мило, "Лимон"', price=25.5, stock=3)

    response = client.get('/admin/products/export.csv')

    assert response.status_code == 200
    assert response.content_type.startswith('text/csv')
    assert 'products.csv' in response.headers['Content-Disposition']
    text = response.data.decode('utf-8')
    assert text.startswith('\ufeff')                     # BOM для Excel
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    assert rows[0][:2] == ['id', 'назва']
    assert rows[1][1] == 'Мило, "Лимон"'                  # коми й лапки екрануються
    assert rows[1][3] == '25.5'


def test_csv_export_without_products_has_only_header(client):
    text = client.get('/admin/products/export.csv').data.decode('utf-8')

    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    assert len(rows) == 1