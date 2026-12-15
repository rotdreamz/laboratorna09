import math
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, abort
import models

shop_bp = Blueprint('shop', __name__)

PER_PAGE = 10


@shop_bp.route('/shop')
def shop():
    q = request.args.get('q', '').strip()
    sort = request.args.get('sort', 'name')
    category = request.args.get('category', '').strip()
    brand = request.args.get('brand', '').strip().lower()
    if brand and brand not in models.BRANDS:
        abort(404)
    try:
        page = max(int(request.args.get('page', 1)), 1)
    except ValueError:
        page = 1

    products, total = models.search_products(q, sort, page, PER_PAGE, category, brand)
    pages = max(math.ceil(total / PER_PAGE), 1)
    if page > pages:  # сторінка поза межами: показуємо останню
        page = pages
        products, total = models.search_products(q, sort, page, PER_PAGE, category, brand)

    return render_template('shop.html', products=products, q=q, sort=sort,
                           category=category, categories=models.get_categories(),
                           brand_slug=brand, brand_info=models.BRANDS.get(brand),
                           page=page, pages=pages, total=total)

@shop_bp.route('/cart/add/<int:product_id>', methods=['POST'])
def add_to_cart(product_id):
    product = models.get_product(product_id)
    if product is None:
        flash('Товар не знайдено', 'error')
        return redirect(url_for('shop.shop'))
    cart = session.get('cart', {})
    key = str(product_id)
    if cart.get(key, 0) + 1 > product['stock']:
        flash('Більше немає в наявності', 'error')
        return redirect(request.referrer or url_for('shop.shop'))
    cart[key] = cart.get(key, 0) + 1
    session['cart'] = cart
    return redirect(request.referrer or url_for('shop.shop'))


@shop_bp.route('/cart')
def cart():
    items, total = [], 0
    for pid, qty in session.get('cart', {}).items():
        product = models.get_product(int(pid))
        if product:
            price = models.effective_price(product)
            items.append({'product': product, 'qty': qty, 'price': price,
                          'subtotal': round(price * qty, 2)})
            total += price * qty
    return render_template('cart.html', items=items, total=round(total, 2))


@shop_bp.route('/cart/update/<int:product_id>', methods=['POST'])
def update_cart(product_id):
    product = models.get_product(product_id)
    cart = session.get('cart', {})
    key = str(product_id)
    if product is None or key not in cart:
        return redirect(url_for('shop.cart'))
    try:
        qty = int(request.form.get('qty', 1))
    except ValueError:
        flash('Кількість має бути цілим числом', 'error')
        return redirect(url_for('shop.cart'))
    if qty > product['stock']:
        flash(f"В наявності лише {product['stock']} шт." , 'error')
        qty = product['stock']
    if qty <= 0:
        cart.pop(key)
    else:
        cart[key] = qty
    session['cart'] = cart
    return redirect(url_for('shop.cart'))


@shop_bp.route('/cart/delete/<int:product_id>', methods=['POST'])
def remove_from_cart(product_id):
    cart = session.get('cart', {})
    cart.pop(str(product_id), None)
    session['cart'] = cart
    return redirect(url_for('shop.cart'))


@shop_bp.route('/checkout', methods=['POST'])
def checkout():
    cart = session.get('cart', {})
    if not cart:
        flash('Кошик порожній', 'error')
        return redirect(url_for('shop.shop'))

    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()
    phone = request.form.get('phone', '').strip()
    if not name or not email or '@' not in email:
        flash("Вкажіть ім'я та коректний email" , 'error')
        return redirect(url_for('shop.cart'))

    # Інтеграція з таблицею клієнтів: знайти існуючого або створити нового
    client = models.get_client_by_email(email)
    client_id = client['id'] if client else models.add_client(name, email, phone)

    try:
        models.create_order(client_id, {int(k): v for k, v in cart.items()})
    except ValueError as e:
        flash(str(e) , 'error')
        return redirect(url_for('shop.cart'))

    session.pop('cart')
    flash('Замовлення оформлено!', 'success')
    return redirect(url_for('shop.shop'))