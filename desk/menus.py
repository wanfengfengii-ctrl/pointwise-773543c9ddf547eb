import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from desk.effect_receipts import MenuEffect, find_effect, initialize_effects, record_effect
from desk.receipts import ChoiceReceipt, initialize_choices, read_seat_choice


@dataclass(frozen=True)
class DeskMenu:
    lesson: str
    seat: str
    revision: int
    cards: tuple[dict, ...]
    choice: ChoiceReceipt | None

    @property
    def options(self):
        return tuple(card['ref'] for card in self.cards)


class DeskMenuStore:
    def __init__(self, path, seat):
        if seat not in ('L', 'R'):
            raise ValueError('未知席别')
        self.path = path
        self.seat = seat

    def connect(self):
        return sqlite3.connect(self.path, timeout=8)

    def initialize(self):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS desk_identity (id INTEGER PRIMARY KEY CHECK(id=1), seat TEXT NOT NULL)')
            db.execute('INSERT OR IGNORE INTO desk_identity VALUES (1,?)', (self.seat,))
            if db.execute('SELECT seat FROM desk_identity WHERE id=1').fetchone()[0] != self.seat:
                raise ValueError('席端数据库属于另一席')
            db.execute('''CREATE TABLE IF NOT EXISTS active_menus (
                lesson TEXT PRIMARY KEY, revision INTEGER NOT NULL, cards TEXT NOT NULL
            )''')
            initialize_effects(db)
            initialize_choices(db)

    def read_in(self, db, lesson):
        row = db.execute('SELECT revision,cards FROM active_menus WHERE lesson=?', (lesson,)).fetchone()
        choice = read_seat_choice(db, lesson, self.seat)
        return DeskMenu(lesson, self.seat, row[0] if row else 0, tuple(json.loads(row[1])) if row else (), choice)


def read_desk_state(store, lesson):
    with closing(store.connect()) as db, db:
        db.execute('BEGIN')
        return store.read_in(db, lesson)


def _validate_cards(cards):
    if not isinstance(cards, list) or not cards:
        raise ValueError('席端菜单须非空')
    normalized = []
    for card in cards:
        if not isinstance(card, dict) or type(card.get('ref')) is not int or card['ref'] < 1:
            raise ValueError('无效的原稿修订')
        if any(not isinstance(card.get(field), str) or not card[field] for field in ('topic', 'title')):
            raise ValueError('席端题目缺题号或题名')
        cues = card.get('cues')
        if not isinstance(cues, list) or any(not isinstance(cue, str) for cue in cues):
            raise ValueError('无效的原稿提示')
        normalized.append({field: card[field] for field in ('ref', 'topic', 'title', 'cues')})
    if len({card['ref'] for card in normalized}) != len(normalized):
        raise ValueError('席端菜单含重复修订')
    return sorted(normalized, key=lambda card: card['ref'])


def _receipt_serial(seat, number):
    prefix = seat + '-'
    if not isinstance(number, str) or not number.startswith(prefix):
        raise ValueError('原选题号无效')
    serial = number[len(prefix):]
    if not serial.isascii() or not serial.isdigit() or len(serial) > 19 or not 0 < int(serial) <= 2**63 - 1:
        raise ValueError('原选题号无效')
    return int(serial)


def retire_choice(store, lesson, order, step, expected, cards, number):
    """Replace the current menu with a freshly granted one and mark the old
    choice retired, in a single transaction. The fresh grants invalidate every
    earlier page; the retired receipt stays readable under its original number."""
    if type(step) is not int or step < 1 or type(expected) is not int or expected < 0:
        raise ValueError('退号步骤或所据版本无效')
    serial = _receipt_serial(store.seat, number)
    cards = _validate_cards(cards)
    requested = tuple(card['ref'] for card in cards)
    request = json.dumps({'expected': expected, 'cards': cards, 'number': number},
                         sort_keys=True, ensure_ascii=False)
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        existing = find_effect(db, lesson, store.seat, order, step, request)
        if existing is not None:
            return existing
        current = store.read_in(db, lesson)
        revision, options = current.revision, current.options
        reason = ''
        if revision != expected:
            reason = '本席实际菜单已变化'
        elif current.choice is None:
            reason = '本席没有可退的原选题'
        elif current.choice.number != number:
            reason = '原选题号已非本席现行实选'
        if not reason:
            revision += 1
            updated = [dict(card, grant=revision) for card in cards]
            db.execute('''INSERT INTO active_menus VALUES (?,?,?) ON CONFLICT(lesson)
                DO UPDATE SET revision=excluded.revision,cards=excluded.cards''',
                       (lesson, revision, json.dumps(updated, ensure_ascii=False)))
            db.execute('UPDATE choices SET retired=1 WHERE lesson=? AND seat=? AND serial=? AND retired=0',
                       (lesson, store.seat, serial))
            options = requested
        return record_effect(db, MenuEffect(lesson, store.seat, order, step, expected, requested,
                                            not reason, revision, options, reason), request)


def apply_menu(store, lesson, order, step, expected, cards):
    if type(step) is not int or step < 1 or type(expected) is not int or expected < 0:
        raise ValueError('菜单步骤或所据版本无效')
    cards = _validate_cards(cards)
    requested = tuple(card['ref'] for card in cards)
    request = json.dumps({'expected': expected, 'cards': cards}, sort_keys=True, ensure_ascii=False)
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        existing = find_effect(db, lesson, store.seat, order, step, request)
        if existing is not None:
            return existing
        current = store.read_in(db, lesson)
        revision, options = current.revision, current.options
        reason = ''
        if revision != expected:
            reason = '本席实际菜单已变化'
        elif current.choice and current.choice.ref not in requested:
            reason = '本席已选原题须保留'
        if not reason:
            revision += 1
            current_grants = {card['ref']: card['grant'] for card in current.cards}
            updated = [dict(card, grant=current_grants.get(card['ref'], revision)) for card in cards]
            db.execute('''INSERT INTO active_menus VALUES (?,?,?) ON CONFLICT(lesson)
                DO UPDATE SET revision=excluded.revision,cards=excluded.cards''',
                       (lesson, revision, json.dumps(updated, ensure_ascii=False)))
            options = requested
        return record_effect(db, MenuEffect(lesson, store.seat, order, step, expected, requested,
                                            not reason, revision, options, reason), request)
