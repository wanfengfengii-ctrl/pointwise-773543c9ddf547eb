import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class MenuEffect:
    lesson: str
    seat: str
    order: str
    step: int
    expected: int
    requested: tuple[int, ...]
    applied: bool
    revision: int
    options: tuple[int, ...]
    reason: str


def initialize_effects(db):
    db.execute('''CREATE TABLE IF NOT EXISTS menu_effects (
        lesson TEXT NOT NULL, seat TEXT NOT NULL, order_id TEXT NOT NULL, step INTEGER NOT NULL,
        request TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(lesson, seat, order_id, step)
    )''')


def record_effect(db, effect, request):
    db.execute('INSERT INTO menu_effects VALUES (?,?,?,?,?,?)',
               (effect.lesson, effect.seat, effect.order, effect.step, request, json.dumps(asdict(effect))))
    return effect


def find_effect(db, lesson, seat, order, step, request=None):
    row = db.execute('''SELECT request,result FROM menu_effects
        WHERE lesson=? AND seat=? AND order_id=? AND step=?''', (lesson, seat, order, step)).fetchone()
    if not row:
        return None
    if request is not None and row[0] != request:
        raise ValueError('同一生效步骤不可换参')
    data = json.loads(row[1])
    data['requested'] = tuple(data['requested'])
    data['options'] = tuple(data['options'])
    return MenuEffect(**data)
