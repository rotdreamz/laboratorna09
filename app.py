import os
import sqlite3
from flask import Flask, render_template, session
from flasgger import Swagger
from models import (close_db, init_db, get_db, get_top_discounts,
                    get_latest_products, count_products, discount_percent,
                    split_tags, TAG_STYLES, PRODUCT_TAGS, get_categories,
                    get_home_brands, CATEGORY_PRESETS)
from routes.feedback import feedback_bp
from routes.shop import shop_bp
from routes.admin import admin_bp
from routes.api import api_bp
from auth import is_admin

app = Flask(__name__)
app.config['DATABASE'] = os.environ.get('DATABASE_PATH', 'data/database.db')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key')   # потрібен для session і flash
app.config['ADMIN_PASSWORD'] = os.environ.get('ADMIN_PASSWORD', '')   # пароль адмін-панелі
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

app.json.ensure_ascii = False   # щоб українська в JSON не перетворювалась на \u04...
app.jinja_env.filters['product_tags'] = split_tags
app.jinja_env.globals['TAG_STYLES'] = TAG_STYLES
app.jinja_env.globals['PRODUCT_TAGS'] = PRODUCT_TAGS
app.jinja_env.globals['CATEGORY_PRESETS'] = CATEGORY_PRESETS

@app.context_processor
def inject_cart_count():
    return {'cart_count': sum(session.get('cart', {}).values()),
            'is_admin': is_admin()}

swagger = Swagger(app, template={
    'info': {
        'title': 'Shop API',
        'description': 'REST API інтернет-магазину',
        'version': '1.0.0',
    },
    'definitions': {
        'Product': {
            'type': 'object',
            'properties': {
                'id': {'type': 'integer', 'example': 1},
                'name': {'type': 'string', 'example': 'Смартфон XYZ'},
                'description': {'type': 'string', 'example': 'Смартфон з потужною камерою'},
                'price': {'type': 'number', 'example': 15999},
                'stock': {'type': 'integer', 'example': 50},
                'image': {'type': 'string', 'example': 'phone.jpg'},
                'delivery': {'type': 'number', 'example': 100},
                'sale_price': {'type': 'number', 'example': 13999},
                'sale_color': {'type': 'string', 'example': 'red'},
            },
        },
        'ProductInput': {
            'type': 'object',
            'required': ['name', 'price'],
            'properties': {
                'name': {'type': 'string', 'example': 'Смартфон XYZ'},
                'description': {'type': 'string', 'example': 'Смартфон з потужною камерою'},
                'price': {'type': 'number', 'example': 15999},
                'stock': {'type': 'integer', 'example': 50},
                'delivery': {'type': 'number', 'example': 100},
                'sale_price': {'type': 'number', 'example': 13999},
                'sale_color': {'type': 'string', 'example': 'red'},
            },
        },
        'Error': {
            'type': 'object',
            'properties': {
                'error': {'type': 'string', 'example': 'Товар не знайдено'},
                'details': {'type': 'array', 'items': {'type': 'string'}},
            },
        },
    },
})

app.teardown_appcontext(close_db)
app.register_blueprint(feedback_bp)
app.register_blueprint(shop_bp)
app.register_blueprint(admin_bp, url_prefix='/admin')
app.register_blueprint(api_bp)

os.makedirs(os.path.dirname(app.config['DATABASE']) or '.', exist_ok=True)

with app.app_context():
    init_db()

@app.route('/')
def index():
    deals = get_top_discounts(5)
    return render_template('home.html',
                           deals=deals,
                           featured=deals[0] if deals else None,
                           max_discount=discount_percent(deals[0]) if deals else 0,
                           latest=get_latest_products(5),
                           categories=get_categories(),
                           brands=get_home_brands(),
                           total=count_products())

@app.route('/api-demo')
def api_demo():
    return render_template('api-demo.html')

@app.route('/health')
def health():
    try:
        get_db().execute('SELECT 1')
        return {'status': 'healthy', 'database': 'connected'}, 200
    except sqlite3.Error as e:
        return {'status': 'unhealthy', 'error': str(e)}, 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000,
            debug=os.environ.get('FLASK_DEBUG') == '1')