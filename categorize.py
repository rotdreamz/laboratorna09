"""Одноразово розкладає товари без категорії за ключовими словами в назві.

Запуск:  python categorize.py            (записує категорії)
         python categorize.py --dry-run  (лише показує, що буде зроблено)

Чіпає тільки товари, у яких категорія порожня. Результат наближений: усе
можна виправити в адмін-панелі, а товари, яким категорію не знайдено, скрипт виводить списком.
"""
import sys

# Порядок важливий: перше правило, що спрацювало, визначає категорію.
RULES = [
    ('Гоління', ['гоління', 'станок', 'бритв']),
    ('Волосся', ['шампунь', 'для волосся', 'волосся', 'бальзам-ополіскувач', 'укладки']),
    ('Макіяж', ['туш для', 'помада', 'тональ', 'пудра', 'тіні', 'блиск для губ',
                'підводка', 'консилер', 'лак для нігтів']),
    ('Догляд за тілом', ['для рук', 'для тіла', 'для ніг', 'лосьйон', 'лазнев', 'мочалк']),
    ('Догляд за обличчям', ['для обличчя', 'міцелярна', 'крем для', 'бальзам для губ',
                            'для вій', 'маска для', 'сироватка', 'тонік']),
    ('Гігієна', ['дезодорант', 'антиперспірант', 'мило', 'гель для душу', 'зуб', 'ватні',
                 'прокладки', 'тампони', 'вологі серветки', 'серветки вологі', 'гігієнічн']),
    ('Побутова хімія', ['прання', 'порошок', 'для миття', 'для чищення', 'унітаз', 'для туалету',
                        'відбілювач', 'плямовивід', 'посуд', 'освіжувач', 'засіб для']),
    ('Для дому', ['фольга', 'пергамент', 'пакети', 'губк', 'батарейк', 'контейнер',
                  'рукавичк', 'свічк', 'паперов']),
]


def guess_category(name):
    """Повертає категорію за назвою товару або порожній рядок, якщо нічого не підійшло."""
    text = (name or '').lower()
    for category, words in RULES:
        if any(word in text for word in words):
            return category
    return ''


def main(dry_run=False):
    from app import app
    from models import get_db

    with app.app_context():
        db = get_db()
        rows = db.execute("SELECT id, name FROM products WHERE category = ''").fetchall()
        counts, unknown = {}, []
        for row in rows:
            category = guess_category(row['name'])
            if not category:
                unknown.append(row['name'])
                continue
            counts[category] = counts.get(category, 0) + 1
            if not dry_run:
                db.execute('UPDATE products SET category = ? WHERE id = ?', (category, row['id']))
        db.commit()

    print(('Лише перегляд, нічого не записано.' if dry_run else 'Категорії записано.'))
    for category, count in sorted(counts.items()):
        print(f'  {category}: {count}')
    print(f'Без категорії лишилось: {len(unknown)}')
    for name in unknown:
        print('  -', name)


if __name__ == '__main__':
    main(dry_run='--dry-run' in sys.argv)