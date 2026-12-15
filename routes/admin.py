import math
import csv
import io
import sqlite3
from flask import Blueprint, render_template, request, redirect, url_for, flash, Response, abort, session
import models
from auth import is_admin, check_password, password_configured

admin_bp = Blueprint('admin', __name__)

@admin_bp.before_request
def require_admin():
    """Усі сторінки адмін-панелі, крім входу й виходу, потребують авторизації."""
    if request.endpoint in ('admin.login', 'admin.logout'):
        return None
    if not is_admin():
        return redirect(url_for('admin.login', next=request.path))
    return None


def safe_next(target):
    """Повертає лише на сторінки адмін-панелі (захист від перенаправлення на чужі сайти)."""
    if target and target.startswith('/admin') and not target.startswith('//'):
        return target
    return url_for('admin.index')


@admin_bp.route('/login', methods=['GET', 'POST'])
def login():
    if is_admin():
        return redirect(url_for('admin.index'))
    if request.method == 'POST':
        if not password_configured():
            flash('Пароль адміністратора не налаштовано (змінна ADMIN_PASSWORD)', 'error')
        elif check_password(request.form.get('password', '')):
            session['is_admin'] = True
            flash('Ви увійшли в адмін-панель', 'success')
            return redirect(safe_next(request.args.get('next')))
        else:
            flash('Невірний пароль', 'error')
        return render_template('admin/login.html'), 401
    return render_template('admin/login.html')


@admin_bp.route('/logout')
def logout():
    session.pop('is_admin', None)
    flash('Ви вийшли з адмін-панелі', 'success')
    return redirect(url_for('shop.shop'))


def parse_number(value, label, kind=float, required=True):
    """Перетворює текст на число й перевіряє, що воно не від'ємне."""
    value = (value or '').strip().replace(',', '.')
    if not value:
        if required:
            raise ValueError(f'Поле «{label}» обов’язкове')
        return None
    try:
        number = kind(value)
    except ValueError:
        kind_name = 'цілим числом' if kind is int else 'числом'
        raise ValueError(f'Поле «{label}» має бути {kind_name}')
    if not math.isfinite(number) or number < 0:
        raise ValueError(f'Поле «{label}» має бути не менше нуля')
    return number


def read_product_form():
    """Читає й перевіряє поля товару з форми. При помилці кидає ValueError."""
    f = request.form
    name = f.get('name', '').strip()
    if not name:
        raise ValueError('Вкажіть назву товару')
    price = parse_number(f.get('price'), 'Ціна')
    stock = parse_number(f.get('stock'), 'Залишок', kind=int)
    delivery = parse_number(f.get('delivery'), 'Доставка', required=False) or 0
    sale_price = parse_number(f.get('sale_price'), 'Ціна зі знижкою', required=False)
    if sale_price is not None and sale_price >= price:
        raise ValueError('Ціна зі знижкою має бути меншою за звичайну')
    category = ' '.join(f.get('category', '').split())
    if len(category) > models.MAX_CATEGORY_LENGTH:
        raise ValueError(f'Назва категорії задовга (до {models.MAX_CATEGORY_LENGTH} символів)')
    color = f.get('sale_color', 'red')
    return dict(
        name=name,
        description=f.get('description', ''),
        price=price,
        stock=stock,
        image=f.get('image', '').strip() or None,
        delivery=delivery,
        sale_price=sale_price,
        # у базу має потрапити лише дозволене значення
        sale_color=color if color in ('red', 'black') else 'red',
        tags=models.join_tags(f.getlist('tags')),
        category=models.normalize_category(category),
    )


@admin_bp.route('/')
def index():
    return render_template('admin/index.html')


# ---- Відгуки ----
@admin_bp.route('/feedback')
def feedback_list():
    return render_template('admin/feedback.html', items=models.get_all_feedback())


@admin_bp.route('/feedback/<int:id>/delete', methods=['POST'])
def feedback_delete(id):
    models.delete_feedback(id)
    return redirect(url_for('admin.feedback_list'))


# ---- Товари ----
@admin_bp.route('/products')
def products():
    return render_template('admin/products.html', products=models.get_all_products())


@admin_bp.route('/products/new', methods=['GET', 'POST'])
def product_new():
    if request.method == 'POST':
        try:
            models.add_product(**read_product_form())
        except ValueError as e:
            flash(str(e), 'error')
            return redirect(url_for('admin.product_new'))
        flash('Товар додано', 'success')
        return redirect(url_for('admin.products'))
    return render_template('admin/product_form.html', product=None,
                           suggestions=models.category_suggestions())


@admin_bp.route('/products/<int:id>/edit', methods=['GET', 'POST'])
def product_edit(id):
    product = models.get_product(id)
    if product is None:
        abort(404)
    if request.method == 'POST':
        try:
            models.update_product(id, **read_product_form())
        except ValueError as e:
            flash(str(e), 'error')
            return redirect(url_for('admin.product_edit', id=id))
        flash('Зміни збережено', 'success')
        return redirect(url_for('admin.products'))
    return render_template('admin/product_form.html', product=product,
                           suggestions=models.category_suggestions())


@admin_bp.route('/products/<int:id>/delete', methods=['POST'])
def product_delete(id):
    try:
        models.delete_product(id)
        flash('Товар видалено', 'success')
    except sqlite3.IntegrityError:
        flash('Не можна видалити товар, який є в замовленнях', 'error')
    return redirect(url_for('admin.products'))


@admin_bp.route('/products/export.csv')
def products_export():
    buf = io.StringIO()
    writer = csv.writer(buf)

    writer.writerow([
        'id', 'назва', 'опис', 'ціна', 'ціна зі знижкою',
        'залишок', 'доставка', 'категорія', 'мітки'
    ])

    for p in models.get_all_products():
        writer.writerow([
            p['id'], p['name'], p['description'], p['price'],
            p['sale_price'], p['stock'], p['delivery'],
            p['category'], p['tags']
        ])

    # BOM на початку, щоб Excel правильно відкрив кирилицю
    data = '\ufeff' + buf.getvalue()

    return Response(
        data,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=products.csv'}
    )

# ---- Замовлення ----
@admin_bp.route('/orders')
def orders():
    orders = models.get_all_orders()
    items = {o['id']: models.get_order_items(o['id']) for o in orders}
    return render_template('admin/orders.html', orders=orders, items=items,
                           statuses=models.ORDER_STATUSES)


@admin_bp.route('/orders/<int:id>/status', methods=['POST'])
def order_status(id):
    status = request.form['status']
    if status in models.ORDER_STATUSES:
        models.update_order_status(id, status)
    return redirect(url_for('admin.orders'))


@admin_bp.route('/orders/<int:id>/delete', methods=['POST'])
def order_delete(id):
    models.delete_order(id)
    return redirect(url_for('admin.orders'))


# ---- Клієнти (рівень 2) ----
@admin_bp.route('/clients')
def clients():
    return render_template('admin/clients.html', clients=models.get_all_clients())


@admin_bp.route('/clients/new', methods=['GET', 'POST'])
def client_new():
    if request.method == 'POST':
        try:
            models.add_client(request.form['name'], request.form['email'],
                              request.form['phone'])
            return redirect(url_for('admin.clients'))
        except sqlite3.IntegrityError:
            flash('Клієнт з таким email вже існує', 'error')
    return render_template('admin/client_form.html', client=None)


@admin_bp.route('/clients/<int:id>/edit', methods=['GET', 'POST'])
def client_edit(id):
    if request.method == 'POST':
        try:
            models.update_client(id, request.form['name'], request.form['email'],
                                 request.form['phone'])
            return redirect(url_for('admin.clients'))
        except sqlite3.IntegrityError:
            flash('Цей email вже використовується', 'error')
    return render_template('admin/client_form.html', client=models.get_client(id))


@admin_bp.route('/clients/<int:id>/delete', methods=['POST'])
def client_delete(id):
    try:
        models.delete_client(id)
    except sqlite3.IntegrityError:
        flash('Не можна видалити клієнта, у якого є замовлення', 'error')
    return redirect(url_for('admin.clients'))