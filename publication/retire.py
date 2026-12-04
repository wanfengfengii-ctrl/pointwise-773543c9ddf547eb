import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace

from publication.conflicts import BusinessConflict
from publication.desk_link import DeskUnavailable

TERMINAL = ('retired', 'conflict')


@dataclass(frozen=True)
class RetireRecord:
    lesson: str
    request: str
    choice: str
    status: str
    review: int | None = None
    opened: tuple[int, ...] | None = None
    reason: str = ''
    pending: dict | None = None
    version: int = 0

    @property
    def wire_order(self):
        return f'retire-{self.request}'


class RetireStore:
    def __init__(self, path):
        self.path = path

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def initialize(self):
        with closing(self.connect()) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS retires (
                lesson TEXT NOT NULL, request TEXT NOT NULL, choice TEXT NOT NULL,
                status TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(lesson, request)
            )''')

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        lesson, request, choice, status, version, payload = row
        data = json.loads(payload)
        opened = data.get('opened')
        return RetireRecord(lesson, request, choice, status, data.get('review'),
                            None if opened is None else tuple(opened), data.get('reason', ''),
                            data.get('pending'), version)

    @staticmethod
    def _payload(record):
        return json.dumps({'review': record.review,
                           'opened': record.opened,
                           'reason': record.reason,
                           'pending': record.pending}, ensure_ascii=False)

    def get(self, lesson, request):
        with closing(self.connect()) as db:
            return self._decode(db.execute('SELECT * FROM retires WHERE lesson=? AND request=?',
                                           (lesson, request)).fetchone())

    def retired_once(self, lesson):
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM retires WHERE lesson=? AND status='retired'",
                              (lesson,)).fetchone() is not None

    def save(self, record, **updates):
        updated = replace(record, version=record.version + 1, **updates)
        with closing(self.connect()) as db, db:
            cursor = db.execute('''UPDATE retires SET status=?,version=?,payload=?
                WHERE lesson=? AND request=? AND version=?''',
                                (updated.status, updated.version, self._payload(updated),
                                 record.lesson, record.request, record.version))
            return updated if cursor.rowcount else None


def _brief_uses_choice(db, lesson, choice):
    row = db.execute('SELECT payload FROM briefs WHERE lesson=?', (lesson,)).fetchone()
    if not row:
        return False
    document = json.loads(row[0])
    return any(entry['seat'] == 'L' and entry['choice'] == choice for entry in document['entries'])


def register(store, issue, review, request, choice):
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        existing = store._decode(db.execute('SELECT * FROM retires WHERE lesson=? AND request=?',
                                            (issue.lesson, request)).fetchone())
        if existing is not None:
            if existing.choice != choice:
                raise BusinessConflict('同一请求号不可改换原选题号')
            return existing
        if db.execute("SELECT 1 FROM retires WHERE lesson=? AND status='retired'",
                      (issue.lesson,)).fetchone():
            raise BusinessConflict('本课已经成功退号一次')
        pending = db.execute("SELECT request FROM retires WHERE lesson=? AND status='pending'",
                             (issue.lesson,)).fetchone()
        if pending:
            raise BusinessConflict('本课另有退号请求待核，请先按原请求号续办')
        if db.execute("SELECT 1 FROM changes WHERE lesson=? AND status IN ('pending','working')",
                      (issue.lesson,)).fetchone():
            raise BusinessConflict('本课改版正在办理，暂不能退号')
        if _brief_uses_choice(db, issue.lesson, choice):
            raise BusinessConflict('原选题号已经签存，退号不能胜出')
        record = RetireRecord(issue.lesson, request, choice, 'pending', review.number)
        db.execute('INSERT INTO retires(lesson,request,choice,status,version,payload) VALUES (?,?,?,?,?,?)',
                   (record.lesson, record.request, record.choice, record.status, record.version,
                    store._payload(record)))
        return record


def effective_right(right):
    """When the right seat has chosen, only its real receipt number participates."""
    if right.choice is not None:
        return (right.choice['ref'],)
    return tuple(right.options)


def opened_left(review, current, right):
    effective = effective_right(right)
    if not effective:
        return ()
    return tuple(sorted(ref for ref in current
                        if all(review.allows(ref, other) for other in effective)))


def _resolve_step(store, link, record, publish):
    step = record.pending
    expected = step['expected']
    wanted = tuple(step['options'])
    try:
        effect = link.read_effect('L', record.lesson, record.wire_order, step['step'])
        if effect is None and publish:
            effect = link.retire_choice('L', record.lesson, record.wire_order, step['step'],
                                        expected, step['cards'], record.choice)
    except DeskUnavailable as error:
        return store.save(record, status='pending', reason=str(error))
    if effect is None:
        return record
    if (effect.get('expected') != expected or tuple(effect.get('requested') or ()) != wanted
            or type(effect.get('applied')) is not bool):
        raise DeskUnavailable('席端退号生效记录与原请求不符')
    if effect['applied']:
        if effect.get('revision') != expected + 1 or tuple(effect.get('options') or ()) != wanted:
            raise DeskUnavailable('席端未证实退号后的菜单已生效')
        return store.save(record, status='retired', opened=tuple(effect['options']),
                          reason='', pending=None)
    return store.save(record, status='conflict', pending=None,
                      reason=effect.get('reason') or '席端未受理退号')


def _prepare(store, link, review, record, publish):
    try:
        left = link.read_state('L', record.lesson)
        right = link.read_state('R', record.lesson)
        receipt = link.read_receipt('L', record.lesson, record.choice)
    except DeskUnavailable as error:
        return store.save(record, status='pending', reason=str(error))
    if receipt is None:
        raise LookupError('无此甲席原选题号')
    if receipt.get('retired'):
        if record.pending is not None:
            # Our own earlier step may already have retired this receipt; reconcile it.
            return _resolve_step(store, link, record, publish)
        # A different request already won the lesson's one successful retirement.
        return store.save(record, status='conflict', pending=None,
                          reason='本课已经成功退号一次')
    if left.choice is None or left.choice['number'] != record.choice:
        return store.save(record, status='conflict', pending=None,
                          reason='原选题号已非本席现行实选')
    with closing(store.connect()) as db:
        if _brief_uses_choice(db, record.lesson, record.choice):
            return store.save(record, status='conflict', pending=None,
                              reason='原选题号已经签存，退号不能胜出')
    candidates = opened_left(review, left.options, right)
    if not any(ref != left.choice['ref'] for ref in candidates):
        return store.save(record, status='conflict', pending=None,
                          reason='甲席没有可改选的其他题')
    cards = review.cards('L', candidates)
    planned = {'step': 1, 'expected': left.revision, 'options': list(candidates),
               'cards': cards, 'number': record.choice}
    record = store.save(record, status='pending', opened=candidates, pending=planned, reason='')
    if record is None or not publish:
        return record
    return _resolve_step(store, link, record, publish)


def drive(store, link, review, record, publish):
    for _ in range(8):
        if record is None or record.status in TERMINAL:
            return record
        updated = (_resolve_step(store, link, record, publish) if record.pending is not None
                   else _prepare(store, link, review, record, publish))
        if updated is not None:
            return updated
        record = store.get(record.lesson, record.request)
    return record
