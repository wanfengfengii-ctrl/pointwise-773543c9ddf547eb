import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass, replace

from publication.conflicts import BusinessConflict
from publication.desk_link import DeskUnavailable
from publication.eligibility import SEATS, target_conflicts_with_choice
from publication.reconcile import read_confirmed_seats, reconcile_step, targets_are_effective
from publication.transition_plan import plan_transition


TERMINAL = ('effective', 'conflict')


@dataclass(frozen=True)
class ChangeOrder:
    number: int
    lesson: str
    review: int
    targets: tuple[tuple[int, ...], tuple[int, ...]]
    status: str = 'pending'
    confirmed: tuple[dict, ...] = ()
    retained: tuple[tuple[int, ...], ...] | None = None
    pending: dict | None = None
    next_step: int = 1
    reason: str = ''
    version: int = 0

    @property
    def wire_number(self):
        return f'change-{self.number}'


class ChangeStore:
    def __init__(self, path):
        self.path = path

    def _connect(self):
        return sqlite3.connect(self.path, timeout=8)

    def initialize(self):
        with closing(self._connect()) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS changes (
                number INTEGER PRIMARY KEY, lesson TEXT NOT NULL,
                status TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL
            )''')
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS changes_active ON changes(lesson)
                WHERE status IN ('pending','working')""")

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        number, lesson, status, version, payload = row
        data = json.loads(payload)
        retained = data['retained']
        return ChangeOrder(number, lesson, data['review'], tuple(tuple(menu) for menu in data['targets']),
                           status, tuple(data['confirmed']),
                           None if retained is None else tuple(tuple(menu) for menu in retained),
                           data['pending'], data['next_step'], data['reason'], version)

    @staticmethod
    def _payload(order):
        return json.dumps({'review': order.review, 'targets': order.targets, 'confirmed': order.confirmed,
                           'retained': order.retained, 'pending': order.pending, 'next_step': order.next_step,
                           'reason': order.reason}, ensure_ascii=False)

    def register(self, issue, targets):
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if self._retire_pending(db, issue.lesson):
                raise BusinessConflict('本课退号待核，暂不能办理改版')
            order = self._decode(db.execute("SELECT * FROM changes WHERE lesson=? AND status IN ('pending','working')",
                                            (issue.lesson,)).fetchone())
            if order:
                if order.review != issue.review or order.targets != targets:
                    raise ValueError('本课另有在办改版，请先按原号续办')
                return order
            order = ChangeOrder(0, issue.lesson, issue.review, targets)
            cursor = db.execute('INSERT INTO changes(lesson,status,version,payload) VALUES (?,?,?,?)',
                                (order.lesson, order.status, order.version, self._payload(order)))
            return replace(order, number=cursor.lastrowid)

    @staticmethod
    def _retire_pending(db, lesson):
        try:
            row = db.execute("SELECT 1 FROM retires WHERE lesson=? AND status='pending'",
                             (lesson,)).fetchone()
        except sqlite3.OperationalError:
            return False
        return row is not None

    def save(self, order, **updates):
        updated = replace(order, version=order.version + 1, **updates)
        with closing(self._connect()) as db, db:
            cursor = db.execute('''UPDATE changes SET status=?,version=?,payload=?
                WHERE lesson=? AND number=? AND version=?''',
                                (updated.status, updated.version, self._payload(updated),
                                 order.lesson, order.number, order.version))
            return updated if cursor.rowcount else None


def find_change(store, lesson, number):
    with closing(store._connect()) as db:
        row = db.execute('SELECT * FROM changes WHERE lesson=? AND number=?', (lesson, number)).fetchone()
        return store._decode(row)


def _inspect(store, link, review, order, publish):
    if order.pending is not None:
        pending = order.pending
        if reconcile_step(link, order.lesson, order.wire_number, pending) is None:
            if not publish:
                return order, False
            link.apply_menu(pending['seat'], order.lesson, order.wire_number, pending['number'],
                            pending['expected'], review.cards(pending['seat'], pending['options']))
            return None, True
    seats = read_confirmed_seats(link, order.lesson)
    current = tuple(seat.options for seat in seats)
    choices = tuple(seat.selected for seat in seats)
    retained = order.retained
    if retained is None:
        retained = tuple(tuple(sorted(set(current[i]).intersection(order.targets[i]))) for i in range(2))
    observations = {'confirmed': tuple(asdict(seat) for seat in seats), 'retained': retained, 'pending': None}
    if target_conflicts_with_choice(order.targets, choices):
        return store.save(order, **observations, status='conflict', reason='目标菜单排除本席已选原题'), False
    if targets_are_effective(seats, order.targets):
        return store.save(order, **observations, status='effective', reason=''), False
    path = plan_transition(review, current, order.targets, choices, retained)
    if path is None:
        return store.save(order, **observations, status='conflict', reason='没有安全的逐席换法'), False
    if not publish:
        return store.save(order, **observations, status='working', reason=''), False
    action = path[0]
    seat = seats[SEATS.index(action.seat)]
    observations['pending'] = {'seat': action.seat, 'number': order.next_step,
                               'expected': seat.revision, 'options': action.options}
    return store.save(order, **observations, next_step=order.next_step + 1, status='working', reason=''), True


def _drive(store, link, review, lesson, number, publish):
    while True:
        order = find_change(store, lesson, number)
        if order is None or order.status in TERMINAL:
            return order
        if order.review != review.number or order.lesson != review.lesson:
            raise ValueError('改版单与冻结校对不符')
        try:
            updated, continue_work = _inspect(store, link, review, order, publish)
        except DeskUnavailable as error:
            updated = store.save(order, status='pending', reason=str(error))
            continue_work = False
        if updated is not None and not continue_work:
            return updated


def submit_change(store, link, issue, review, targets, number=None):
    if (not issue.effective or issue.lesson != review.lesson or issue.review != review.number):
        raise ValueError('初发尚未生效或冻结校对不符')
    targets = tuple(tuple(sorted(menu)) for menu in targets)
    if len(targets) != 2 or any(not menu or len(menu) != len(set(menu)) for menu in targets):
        raise ValueError('两席目标菜单须非空且无重复')
    for seat, menu in zip(SEATS, targets):
        review.cards(seat, menu)
    if number is not None:
        order = find_change(store, issue.lesson, number)
        if order is None:
            return None
        if order.targets != targets:
            raise ValueError('原改版号不可变更目标')
    else:
        order = store.register(issue, targets)
    return resume_change(store, link, review, issue.lesson, order.number)


def resume_change(store, link, review, lesson, number):
    return _drive(store, link, review, lesson, number, publish=True)


def refresh_change_status(store, link, review, lesson, number):
    return _drive(store, link, review, lesson, number, publish=False)
