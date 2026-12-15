"""Тести головної сторінки та сортування каталогу за знижкою."""
import pytest

from models import add_product


def seed(app, name, price=100, stock=5, sale_price=None, image=None):
    with app.app_context():
        return add_product(name, '', price, stock, image=image, sale_price=sale_price)


def section(html, start, end=None):
    """Частина сторінки між двома заголовками (щоб перевіряти порядок товарів у розділі)."""
    part = html.split(start, 1)[1]
    return part.split(end, 1)[0] if end else part


def home(client):
    response = client.get('/')
    assert response.status_code == 200
    return response.get_data(as_text=True)


# ---------- загальне ----------

def test_home_is_public_and_has_main_blocks(anon_client):
    html = home(anon_client)

    assert 'Чистота без зайвих витрат' in html
    assert 'href="/shop"' in html
    assert 'Усі акції' in html


def test_home_with_empty_catalog(anon_client):
    html = home(anon_client)

    assert 'Товарів поки немає' in html
    assert 'Найбільші знижки' not in html
    assert 'Нові надходження' not in html
    assert 'Товар дня' not in html


def test_hero_search_form_goes_to_catalog(anon_client):
    html = home(anon_client)

    assert 'action="/shop"' in html
    assert 'name="q"' in html


# ---------- знижки ----------

def test_top_discounts_are_sorted_by_percent(app, anon_client):
    seed(app, 'Товар А', price=100, sale_price=80)    # 20 %
    seed(app, 'Товар Б', price=200, sale_price=100)   # 50 %
    seed(app, 'Товар В', price=100, sale_price=90)    # 10 %

    deals = section(home(anon_client), 'Найбільші знижки', 'Нові надходження')

    assert deals.index('Товар Б') < deals.index('Товар А') < deals.index('Товар В')


def test_product_of_the_day_is_the_biggest_discount(app, anon_client):
    seed(app, 'Звичайна знижка', price=100, sale_price=80)
    seed(app, 'Рекордна знижка', price=200, sale_price=100)

    day = section(home(anon_client), 'Товар дня', 'Найбільші знижки')

    assert 'Рекордна знижка' in day
    assert 'Звичайна знижка' not in day


def test_max_discount_is_shown_in_text(app, anon_client):
    seed(app, 'Товар Б', price=200, sale_price=100)

    assert 'знижки до 50%' in home(anon_client)


def test_top_discounts_limited_to_five(app, anon_client):
    for i in range(8):
        seed(app, f'Акційний {i}', price=100, sale_price=90 - i)

    deals = section(home(anon_client), 'Найбільші знижки', 'Нові надходження')

    assert deals.count('<div class="item">') == 5


def test_out_of_stock_and_fake_discounts_are_not_promoted(app, anon_client):
    seed(app, 'Немає на складі', price=100, stock=0, sale_price=10)
    seed(app, 'Знижка більша за ціну', price=100, sale_price=150)
    seed(app, 'Без знижки', price=100)

    html = home(anon_client)

    assert 'Найбільші знижки' not in html
    assert 'Товар дня' not in html
    assert 'Немає на складі' not in html
    assert 'Без знижки' in section(html, 'Нові надходження')


# ---------- нові надходження ----------

def test_latest_products_newest_first(app, anon_client):
    for name in ('Перший', 'Другий', 'Третій'):
        seed(app, name)

    latest = section(home(anon_client), 'Нові надходження')

    assert latest.index('Третій') < latest.index('Другий') < latest.index('Перший')


def test_latest_products_limited_to_five(app, anon_client):
    for i in range(8):
        seed(app, f'Новинка {i}')

    latest = section(home(anon_client), 'Нові надходження')

    assert latest.count('<div class="item">') == 5


def test_catalog_counter(app, anon_client):
    for i in range(3):
        seed(app, f'Товар {i}')

    assert '📦 3' in home(anon_client)


# ---------- картинки та кошик ----------

def test_hero_pictures_only_when_products_have_images(app, anon_client):
    seed(app, 'Без картинки', sale_price=80)
    assert 'class="hero-pics"' not in home(anon_client)

    seed(app, 'З картинкою', sale_price=70, image='https://example.com/a.jpg')
    assert 'class="hero-pics"' in home(anon_client)


def test_add_to_cart_from_home_returns_to_home(app, anon_client):
    pid = seed(app, 'Мило', sale_price=80)

    response = anon_client.post(f'/cart/add/{pid}', headers={'Referer': '/'})

    assert response.status_code == 302
    assert response.headers['Location'].endswith('/')
    with anon_client.session_transaction() as sess:
        assert sess['cart'] == {str(pid): 1}


# ---------- сортування каталогу за знижкою ----------

def test_catalog_sort_by_discount(app, anon_client):
    seed(app, 'Без знижки', price=100)
    seed(app, 'Мала знижка', price=100, sale_price=90)
    seed(app, 'Велика знижка', price=100, sale_price=50)

    html = anon_client.get('/shop?sort=discount').get_data(as_text=True)

    assert html.index('Велика знижка') < html.index('Мала знижка') < html.index('Без знижки')


def test_discount_sort_is_selected_in_menu(anon_client):
    html = anon_client.get('/shop?sort=discount').get_data(as_text=True)

    assert 'value="discount" selected' in html