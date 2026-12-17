import sqlite3
from flask import g, current_app


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(current_app.config['DATABASE'])
        g.db.row_factory = sqlite3.Row
        g.db.create_function('py_lower', 1, lambda s: s.lower() if isinstance(s, str) else s)
        g.db.execute('PRAGMA foreign_keys = ON')
    return g.db


def close_db(exception=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    price REAL NOT NULL CHECK (price >= 0),
    stock INTEGER NOT NULL DEFAULT 0,
    image TEXT,
    delivery REAL NOT NULL DEFAULT 0,
    sale_price REAL,
    sale_color TEXT NOT NULL DEFAULT 'red',
    tags TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (client_id) REFERENCES clients(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    price REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT
);
"""

ORDER_STATUSES = ['новий', 'в обробці', 'відправлено', 'завершено', 'скасовано']

# Мітки на картках товарів: назва та колір (клас у style.css: tag-<колір>)
TAG_STYLES = {
    'Ексклюзив': 'blue',
    'Бестселер': 'orange',
    'Додаткові знижки': 'yellow',
    'Новинка': 'green',
    'Хіт продажів': 'pink',
    'Обмежена пропозиція': 'red',
}
PRODUCT_TAGS = list(TAG_STYLES)

# Бренди для вітрини на головній і сторінки /shop?brand=<ключ>:
# товар належить бренду, якщо в його назві є одне з ключових слів (регістр не важливий)
BRANDS = {
    'nivea': {'name': 'NIVEA', 'words': ['nivea', 'нівея']},
}
HOME_BRANDS = ['nivea']   # бренди, для яких на головній є банер

# Готові заготовки категорій для поля «Категорія» у формі товару й швидкі запити на головній
CATEGORY_PRESETS = ['Шампунь', 'Прання', 'Гоління', 'Серветки', 'Для волосся', 'Крем',
                    'Дезодорант', 'Посуд']


def split_tags(value):
    """'Бестселер,Новинка' -> ['Бестселер', 'Новинка'] (невідомі назви відкидаються)."""
    return [tag for tag in (value or '').split(',') if tag in TAG_STYLES]


def join_tags(selected):
    """Зберігає лише дозволені мітки в одному порядку."""
    return ','.join(tag for tag in PRODUCT_TAGS if tag in selected)


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    # міграція: у старій базі ще немає колонок tags і category
    columns = {row['name'] for row in db.execute('PRAGMA table_info(products)')}
    if 'tags' not in columns:
        db.execute("ALTER TABLE products ADD COLUMN tags TEXT NOT NULL DEFAULT ''")
        # раніше мітка, наприклад «Ексклюзив», писалась в опис: переносимо її в мітки
        for tag in PRODUCT_TAGS:
            db.execute("UPDATE products SET tags = ?, description = '' WHERE description = ?",
                       (tag, tag))
    if 'category' not in columns:
        db.execute("ALTER TABLE products ADD COLUMN category TEXT NOT NULL DEFAULT ''")
    db.commit()


# ---------- фідбек ----------


def add_feedback(name, email, message):
    db = get_db()
    db.execute('INSERT INTO feedback (name, email, message) VALUES (?, ?, ?)',
               (name, email, message))
    db.commit()


def get_all_feedback():
    return get_db().execute('SELECT * FROM feedback ORDER BY created_at DESC').fetchall()


def delete_feedback(feedback_id):
    db = get_db()
    db.execute('DELETE FROM feedback WHERE id = ?', (feedback_id,))
    db.commit()


# ---------- клієнти (рівень 2) ----------


def get_all_clients():
    return get_db().execute('SELECT * FROM clients ORDER BY name').fetchall()


def get_client(client_id):
    return get_db().execute('SELECT * FROM clients WHERE id = ?', (client_id,)).fetchone()


def get_client_by_email(email):
    return get_db().execute('SELECT * FROM clients WHERE email = ?', (email,)).fetchone()


def add_client(name, email, phone):
    db = get_db()
    cur = db.execute('INSERT INTO clients (name, email, phone) VALUES (?, ?, ?)',
                     (name, email, phone))
    db.commit()
    return cur.lastrowid


def update_client(client_id, name, email, phone):
    db = get_db()
    db.execute('UPDATE clients SET name = ?, email = ?, phone = ? WHERE id = ?',
               (name, email, phone, client_id))
    db.commit()


def delete_client(client_id):
    db = get_db()
    db.execute('DELETE FROM clients WHERE id = ?', (client_id,))
    db.commit()


# ---------- продкуст ----------


def get_all_products():
    return get_db().execute('SELECT * FROM products ORDER BY name').fetchall()


PRODUCT_SORTS = {
    'name': 'py_lower(name) ASC',
    'price_asc': 'CASE WHEN sale_price IS NOT NULL AND sale_price < price '
                 'THEN sale_price ELSE price END ASC',
    'price_desc': 'CASE WHEN sale_price IS NOT NULL AND sale_price < price '
                  'THEN sale_price ELSE price END DESC',
    'discount': 'CASE WHEN sale_price IS NOT NULL AND sale_price < price '
                'THEN (price - sale_price) / price ELSE 0 END DESC, py_lower(name) ASC',
}


def _brand_condition(slug):
    """SQL-умова «у назві є ключове слово бренду» та її параметри."""
    words = BRANDS[slug]['words']
    sql = '(' + ' OR '.join('py_lower(name) LIKE ?' for _ in words) + ')'
    return sql, [f'%{word.lower()}%' for word in words]


def search_products(q='', sort='name', page=1, per_page=8, category='', brand=''):
    """Повертає (товари поточної сторінки, загальна кількість знайдених)."""
    db = get_db()
    conditions, params = [], []
    if q:
        # екрануємо спецсимволи LIKE, щоб '%' і '_' шукались як звичайні символи
        like = '%' + (q.lower().replace('\\', '\\\\')
                      .replace('%', '\\%').replace('_', '\\_')) + '%'
        conditions.append("(py_lower(name) LIKE ? ESCAPE '\\' "
                          "OR py_lower(COALESCE(description, '')) LIKE ? ESCAPE '\\')")
        params += [like, like]
    if category:
        conditions.append('category = ?')
        params.append(category)
    if brand in BRANDS:
        brand_sql, brand_params = _brand_condition(brand)
        conditions.append(brand_sql)
        params += brand_params
    where = 'WHERE ' + ' AND '.join(conditions) if conditions else ''
    total = db.execute(f'SELECT COUNT(*) FROM products {where}', params).fetchone()[0]
    order = PRODUCT_SORTS.get(sort, PRODUCT_SORTS['name'])  # лише зі списку дозволених
    rows = db.execute(
        f'SELECT * FROM products {where} ORDER BY {order} LIMIT ? OFFSET ?',
        params + [per_page, (page - 1) * per_page]).fetchall()
    return rows, total


MAX_CATEGORY_LENGTH = 40


def get_categories():
    """Категорії з кількістю товарів, за алфавітом."""
    return get_db().execute(
        "SELECT category AS name, COUNT(*) AS count FROM products "
        "WHERE category != '' GROUP BY category ORDER BY py_lower(category)").fetchall()


def normalize_category(value):
    """Прибирає зайві пробіли; якщо така категорія вже є (навіть з іншим регістром),
    повертає наявну назву, щоб не з'являлись дублікати на кшталт «Волосся» і «волосся»."""
    name = ' '.join((value or '').split())
    if not name:
        return ''
    row = get_db().execute('SELECT category FROM products WHERE py_lower(category) = ? LIMIT 1',
                           (name.lower(),)).fetchone()
    return row['category'] if row else name


def category_suggestions():
    """Підказки для поля «Категорія»: готові заготовки та категорії, які вже є в базі."""
    result, seen = [], set()
    for name in CATEGORY_PRESETS + [row['name'] for row in get_categories()]:
        if name.lower() not in seen:
            seen.add(name.lower())
            result.append(name)
    return result


def get_brand_showcase(slug, limit=4):
    """Дані для банера бренду на головній: найвигідніші товари в наявності та загальна кількість."""
    db = get_db()
    condition, params = _brand_condition(slug)
    products = db.execute(
        f'SELECT * FROM products WHERE {condition} AND stock > 0 '
        'ORDER BY CASE WHEN sale_price IS NOT NULL AND sale_price < price '
        'THEN (price - sale_price) / price ELSE 0 END DESC, id LIMIT ?',
        params + [limit]).fetchall()
    count = db.execute(f'SELECT COUNT(*) FROM products WHERE {condition}', params).fetchone()[0]
    return {'slug': slug, 'name': BRANDS[slug]['name'], 'products': products, 'count': count,
            'max_discount': max((discount_percent(p) for p in products), default=0)}


def get_home_brands():
    """Бренди для головної, у яких є хоча б один товар."""
    showcases = [get_brand_showcase(slug) for slug in HOME_BRANDS]
    return [item for item in showcases if item['count'] > 0]


def get_top_discounts(limit=5):
    """Товари в наявності з найбільшою знижкою (у відсотках)."""
    return get_db().execute(
        'SELECT * FROM products '
        'WHERE sale_price IS NOT NULL AND sale_price < price AND stock > 0 '
        'ORDER BY (price - sale_price) / price DESC, id LIMIT ?', (limit,)).fetchall()


def get_latest_products(limit=5):
    """Останні додані товари, які є в наявності."""
    return get_db().execute(
        'SELECT * FROM products WHERE stock > 0 ORDER BY id DESC LIMIT ?', (limit,)).fetchall()


def count_products():
    return get_db().execute('SELECT COUNT(*) FROM products').fetchone()[0]


def discount_percent(product):
    """Знижка у відсотках (0, якщо знижки немає)."""
    price, sale = product['price'], product['sale_price']
    if sale is not None and price and sale < price:
        return round((1 - sale / price) * 100)
    return 0


def get_product(product_id):
    return get_db().execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()


def add_product(name, description, price, stock, image=None, delivery=0,
                sale_price=None, sale_color='red', tags='', category=''):
    db = get_db()
    cur = db.execute('INSERT INTO products (name, description, price, stock, image, '
                     'delivery, sale_price, sale_color, tags, category) '
                     'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                     (name, description, price, stock, image, delivery, sale_price,
                      sale_color, tags, category))
    db.commit()
    return cur.lastrowid


def update_product(product_id, name, description, price, stock, image=None,
                   delivery=0, sale_price=None, sale_color='red', tags=None, category=None):
    """Порожнє посилання на картинку = лишити стару. Порожня sale_price = прибрати акцію.
    tags=None або category=None = лишити старе значення (так працює API),
    порожній рядок = очистити."""
    db = get_db()
    fields = {'name': name, 'description': description, 'price': price, 'stock': stock,
              'delivery': delivery, 'sale_price': sale_price, 'sale_color': sale_color}
    if image:
        fields['image'] = image
    if tags is not None:
        fields['tags'] = tags
    if category is not None:
        fields['category'] = category
    # назви колонок беруться з цього коду, а не від користувача, значення передаються параметрами
    assignments = ', '.join(f'{column} = ?' for column in fields)
    db.execute(f'UPDATE products SET {assignments} WHERE id = ?',
               (*fields.values(), product_id))
    db.commit()


def delete_product(product_id):
    db = get_db()
    db.execute('DELETE FROM products WHERE id = ?', (product_id,))
    db.commit()


# ---------- замовлення ----------


def effective_price(product):
    sale = product['sale_price']
    if sale is not None and sale < product['price']:
        return sale
    return product['price']


def create_order(client_id, cart):
    """cart = {product_id: quantity}. Усе в одній транзакції."""
    db = get_db()
    try:
        cur = db.execute('INSERT INTO orders (client_id) VALUES (?)', (client_id,))
        order_id = cur.lastrowid
        for product_id, qty in cart.items():
            product = get_product(product_id)
            if product is None or product['stock'] < qty:
                name = product['name'] if product else 'Товар'
                raise ValueError(f'Недостатньо товару в наявності: {name}')
            db.execute(
                'INSERT INTO order_items (order_id, product_id, quantity, price) '
                'VALUES (?, ?, ?, ?)',
                (order_id, product_id, qty, effective_price(product)))
            db.execute('UPDATE products SET stock = stock - ? WHERE id = ?',
                       (qty, product_id))
        db.commit()
        return order_id
    except Exception:
        db.rollback()
        raise


def get_all_orders():
    return get_db().execute("""
        SELECT o.id, o.status, o.created_at, c.name AS client_name, c.email,
               COALESCE(SUM(oi.quantity * oi.price), 0) AS total
        FROM orders o
        JOIN clients c ON c.id = o.client_id
        LEFT JOIN order_items oi ON oi.order_id = o.id
        GROUP BY o.id
        ORDER BY o.created_at DESC
    """).fetchall()


def get_order_items(order_id):
    return get_db().execute("""
        SELECT p.name, oi.quantity, oi.price
        FROM order_items oi JOIN products p ON p.id = oi.product_id
        WHERE oi.order_id = ?
    """, (order_id,)).fetchall()


def update_order_status(order_id, status):
    db = get_db()
    db.execute('UPDATE orders SET status = ? WHERE id = ?', (status, order_id))
    db.commit()


def delete_order(order_id):
    db = get_db()
    db.execute('DELETE FROM orders WHERE id = ?', (order_id,))
    db.commit()