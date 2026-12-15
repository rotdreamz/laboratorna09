"""Тести банера бренду NIVEA на головній, фільтра за брендом та заготовок категорій."""
import pytest

from models import (BRANDS, CATEGORY_PRESETS, add_product, category_suggestions,
                    get_home_brands, search_products)
from routes.shop import PER_PAGE


def seed(app, name, price=100, stock=5, sale_price=None, image=None, category=''):
    with app.app_context():
        return add_product(name, '', price, stock, image=image, sale_price=sale_price,
                           category=category)


def home(client):
    response = client.get('/')
    assert response.status_code == 200
    return response.get_data(as_text=True)


def banner(html):
    """Розмітка слайда бренду (від початку посилання до його закриття)."""
    return html.split('class="slide brand-slide')[1].split('</a>')[0]


# ---------- банер на головній ----------

def test_brand_banner_is_hidden_without_brand_products(app, anon_client):
    seed(app, 'Мило Dove')

    assert 'brand-slide' not in home(anon_client)


def test_brand_banner_links_to_brand_page(app, anon_client):
    seed(app, 'Крем NIVEA Soft', sale_price=80)

    html = home(anon_client)

    assert 'class="slide brand-slide brand-nivea"' in html
    assert 'href="/shop?brand=nivea"' in html
    assert 'NIVEA' in banner(html)


def test_banner_shows_product_images_and_max_discount(app, anon_client):
    seed(app, 'Крем NIVEA А', price=100, sale_price=70, image='https://example.com/a.jpg')
    seed(app, 'Крем NIVEA Б', price=100, sale_price=90, image='https://example.com/b.jpg')

    content = banner(home(anon_client))

    assert 'https://example.com/a.jpg' in content
    assert 'https://example.com/b.jpg' in content
    assert 'до -30%' in content


def test_banner_counts_all_brand_products(app, anon_client):
    for i in range(6):
        seed(app, f'Гель NIVEA {i}')

    assert 'Усі товари NIVEA (6)' in banner(home(anon_client))


def test_banner_limited_to_four_products_best_discounts_first(app, anon_client):
    for i in range(6):
        seed(app, f'Крем NIVEA {i}', price=100, sale_price=90 - i * 5,
             image=f'https://example.com/{i}.jpg')

    content = banner(home(anon_client))

    assert content.count('<img') == 4
    assert 'https://example.com/5.jpg' in content      # найбільша знижка
    assert 'https://example.com/0.jpg' not in content  # найменша не потрапила


def test_banner_ignores_out_of_stock_products(app, anon_client):
    seed(app, 'Крем NIVEA', stock=0, sale_price=10, image='https://example.com/x.jpg')

    html = home(anon_client)

    assert 'https://example.com/x.jpg' not in banner(html)


def test_get_home_brands_only_non_empty(app):
    with app.app_context():
        assert get_home_brands() == []
    seed(app, 'Крем NIVEA')
    with app.app_context():
        assert [b['slug'] for b in get_home_brands()] == ['nivea']

# ---------- слайдер на головній ----------

def test_slider_has_hero_first_and_brand_slide_second(app, anon_client):
    seed(app, 'Крем NIVEA', sale_price=80)

    html = home(anon_client)

    assert html.index('class="slide hero"') < html.index('class="slide brand-slide')
    assert html.count('class="slide ') == 2


def test_slider_controls_only_with_brand_slides(app, anon_client):
    assert 'slider-btn' not in home(anon_client)
    assert 'has-nav' not in home(anon_client)

    seed(app, 'Крем NIVEA')
    html = home(anon_client)

    assert 'slider-prev' in html and 'slider-next' in html
    assert html.count('<button type="button" class="slider-dot') == 2
    assert 'has-nav' in html


def test_brand_slide_is_hidden_from_focus_until_shown(app, anon_client):
    seed(app, 'Крем NIVEA')

    slide = banner(home(anon_client))

    assert 'inert' in slide
    assert 'aria-hidden="true"' in slide


def test_brand_slide_content_like_promo_banner(app, anon_client):
    seed(app, 'Крем NIVEA', price=100, sale_price=75, image='https://example.com/n.jpg')

    slide = banner(home(anon_client))

    assert '>NIVEA</span>' in slide                 # назва бренду зліва вгорі
    assert 'Лінійка NIVEA' in slide                 # заголовок слайда
    assert 'до -25%' in slide                       # чорна позначка зі знижкою
    assert 'https://example.com/n.jpg' in slide


def test_old_fullwidth_banner_is_gone(app, anon_client):
    seed(app, 'Крем NIVEA')

    assert 'brand-banner' not in home(anon_client)


def test_slider_script_is_included(app, anon_client):
    seed(app, 'Крем NIVEA')

    assert "getElementById('home-slider')" in home(anon_client)

# ---------- сторінка бренду ----------

@pytest.mark.parametrize('name', ['Крем NIVEA', 'Крем Nivea', 'крем nivea', 'Крем Нівея'])
def test_brand_match_ignores_case_and_alphabet(app, anon_client, name):
    seed(app, name)

    html = anon_client.get('/shop?brand=nivea').get_data(as_text=True)

    assert name in html.split('class="catalog"')[1]


def test_brand_page_shows_only_brand_products(app, anon_client):
    seed(app, 'Крем NIVEA Soft')
    seed(app, 'Мило Dove')

    html = anon_client.get('/shop?brand=nivea').get_data(as_text=True)
    cards = html.split('class="catalog"')[1]

    assert 'NIVEA Soft' in cards
    assert 'Dove' not in cards


def test_brand_page_has_title_and_back_link(app, anon_client):
    seed(app, 'Крем NIVEA')

    html = anon_client.get('/shop?brand=nivea').get_data(as_text=True)

    assert '<h1>Бренд NIVEA</h1>' in html
    assert 'Увесь каталог' in html


def test_brand_page_hides_category_chips(app, anon_client):
    seed(app, 'Крем NIVEA', category='Крем')

    html = anon_client.get('/shop?brand=nivea').get_data(as_text=True)

    assert 'aria-label="Категорії товарів"' not in html


def test_brand_with_search_and_sort(app, anon_client):
    seed(app, 'Крем NIVEA дешевий', price=50)
    seed(app, 'Крем NIVEA дорогий', price=500)
    seed(app, 'Крем Dove дорогий', price=900)

    html = anon_client.get('/shop?brand=nivea&q=крем&sort=price_desc').get_data(as_text=True)
    cards = html.split('class="catalog"')[1]

    assert cards.index('NIVEA дорогий') < cards.index('NIVEA дешевий')
    assert 'Dove' not in cards


def test_brand_pagination_keeps_brand(app, anon_client):
    for i in range(PER_PAGE + 2):
        seed(app, f'Гель NIVEA {i:02d}')

    html = anon_client.get('/shop?brand=nivea').get_data(as_text=True)
    pagination = html.split('class="pagination"')[1]

    assert 'page=2' in pagination
    assert 'brand=nivea' in pagination


def test_brand_page_without_products_shows_message(anon_client):
    html = anon_client.get('/shop?brand=nivea').get_data(as_text=True)

    assert 'Товарів бренду NIVEA поки немає' in html


def test_unknown_brand_returns_404(anon_client):
    assert anon_client.get('/shop?brand=unknown').status_code == 404


def test_brand_parameter_is_safe_from_sql_injection(anon_client):
    assert anon_client.get("/shop?brand=' OR 1=1 --").status_code == 404


def test_search_products_accepts_brand(app):
    seed(app, 'Крем NIVEA')
    seed(app, 'Мило Dove')

    with app.app_context():
        rows, total = search_products('', 'name', 1, 10, '', 'nivea')

    assert total == 1
    assert rows[0]['name'] == 'Крем NIVEA'


def test_brand_catalog_is_configured_for_nivea():
    assert BRANDS['nivea']['name'] == 'NIVEA'


# ---------- заготовки категорій і швидкі запити ----------

def test_form_has_ready_made_categories_even_for_empty_database(client):
    html = client.get('/admin/products/new').get_data(as_text=True)

    for name in CATEGORY_PRESETS:
        assert f'<option value="{name}">' in html


def test_form_merges_presets_with_existing_categories(app, client):
    seed(app, 'Щось', category='Для дому')

    html = client.get('/admin/products/new').get_data(as_text=True)

    assert '<option value="Прання">' in html
    assert '<option value="Для дому">' in html


def test_suggestions_have_no_case_duplicates(app):
    seed(app, 'Щось', category='прання')           # такої самої назви вже є в заготовках

    with app.app_context():
        names = category_suggestions()

    assert [n.lower() for n in names].count('прання') == 1
    assert names[:len(CATEGORY_PRESETS)] == CATEGORY_PRESETS


def test_home_quick_search_chips_are_back(anon_client):
    html = home(anon_client)

    assert 'Популярне:' in html
    for name in CATEGORY_PRESETS:
        assert name in html
    assert 'href="/shop?q=' in html


def test_selecting_preset_saves_category(app, client):
    client.post('/admin/products/new', data={
        'name': 'Порошок', 'description': '', 'price': '100', 'stock': '5', 'delivery': '0',
        'sale_price': '', 'sale_color': 'red', 'image': '', 'category': 'Прання'})

    with app.app_context():
        rows, _ = search_products('', 'name', 1, 10, 'Прання')
    assert [r['name'] for r in rows] == ['Порошок']