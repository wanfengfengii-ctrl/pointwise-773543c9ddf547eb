import json
from dataclasses import asdict, dataclass
from functools import cached_property

from catalog.compatibility import ReviewedPair
from catalog.revisions import DraftRevision


@dataclass(frozen=True)
class FrozenReview:
    lesson: str
    number: int
    revisions: tuple[DraftRevision, ...]
    pairs: tuple[ReviewedPair, ...]

    @cached_property
    def references(self):
        return {draft.revision: draft for draft in self.revisions}

    @cached_property
    def permitted(self):
        return frozenset((pair.left, pair.right) for pair in self.pairs)

    def allows(self, left, right):
        return (left, right) in self.permitted

    def menu_refs(self, seat, codes):
        by_topic = {draft.topic: draft.revision for draft in self.revisions if draft.seat == seat}
        if not codes or len(codes) != len(set(codes)) or any(code not in by_topic for code in codes):
            raise ValueError('菜单须含本席冻结校对中的非重复题号')
        return tuple(sorted(by_topic[code] for code in codes))

    def cards(self, seat, refs):
        cards = []
        for ref in refs:
            draft = self.references.get(ref)
            if not draft or draft.seat != seat:
                raise ValueError('菜单引用不属于本课冻结校对和指定席别')
            cards.append(draft.card())
        return cards


def snapshot_data(revisions, pairs):
    return json.dumps({'revisions': [asdict(draft) for draft in revisions],
                       'pairs': [asdict(pair) for pair in pairs]}, ensure_ascii=False)


def read_snapshot(payload):
    data = json.loads(payload)
    return (tuple(DraftRevision.load(row) for row in data['revisions']),
            tuple(ReviewedPair(**row) for row in data['pairs']))


class ReviewStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''CREATE TABLE IF NOT EXISTS frozen_reviews (
            number INTEGER PRIMARY KEY, lesson TEXT NOT NULL, payload TEXT NOT NULL
        )''')

    def freeze(self, lesson, number, revisions, pairs):
        payload = snapshot_data(revisions, pairs)
        self.db.execute('''INSERT INTO frozen_reviews VALUES (?,?,?)
            ON CONFLICT(number) DO NOTHING''', (number, lesson, payload))
        frozen = self.get(lesson, number)
        if not frozen or frozen.revisions != revisions or frozen.pairs != pairs:
            raise ValueError('冻结校对与原预览不一致')
        return frozen

    def get(self, lesson, number):
        row = self.db.execute('SELECT payload FROM frozen_reviews WHERE lesson=? AND number=?',
                              (lesson, number)).fetchone()
        return FrozenReview(lesson, number, *read_snapshot(row[0])) if row else None
