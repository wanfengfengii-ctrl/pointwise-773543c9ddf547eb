import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from publication.desk_link import DeskUnavailable
from publication.eligibility import SEATS, menus_are_compatible


@dataclass(frozen=True)
class IssueRecord:
    number: int
    lesson: str
    review: int
    menus: tuple[tuple[int, ...], tuple[int, ...]]
    effective: bool


class IssueStore:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with closing(sqlite3.connect(self.path, timeout=8)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS issues (
                number INTEGER PRIMARY KEY, lesson TEXT NOT NULL UNIQUE,
                review INTEGER NOT NULL, menus TEXT NOT NULL, effective INTEGER NOT NULL DEFAULT 0
            )''')

    @staticmethod
    def _get(db, lesson):
        row = db.execute('SELECT number,review,menus,effective FROM issues WHERE lesson=?', (lesson,)).fetchone()
        if not row:
            return None
        number, review, menus, effective = row
        return IssueRecord(number, lesson, review, tuple(tuple(menu) for menu in json.loads(menus)), bool(effective))

    def register(self, review, menus):
        with closing(sqlite3.connect(self.path, timeout=8)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            existing = self._get(db, review.lesson)
            if existing:
                if existing.review != review.number or existing.menus != menus:
                    raise ValueError('本课已有一笔不同的初发，请查原单或办理改版')
                return existing
            db.execute('INSERT INTO issues(lesson,review,menus) VALUES (?,?,?)',
                       (review.lesson, review.number, json.dumps(menus)))
            return self._get(db, review.lesson)

    def confirm(self, lesson):
        with closing(sqlite3.connect(self.path, timeout=8)) as db, db:
            db.execute('UPDATE issues SET effective=1 WHERE lesson=?', (lesson,))
            return self._get(db, lesson)


def find_issue(store, lesson):
    with closing(sqlite3.connect(store.path, timeout=8)) as db:
        return store._get(db, lesson)


def issue_menus(store, link, review, menus):
    menus = tuple(tuple(sorted(menu)) for menu in menus)
    if len(menus) != 2 or any(len(menu) != len(set(menu)) for menu in menus):
        raise ValueError('须提供两张不含重复题目的菜单')
    cards = tuple(review.cards(seat, menu) for seat, menu in zip(SEATS, menus))
    if not menus_are_compatible(review, menus):
        raise ValueError('两席初发菜单含未校对的交叉题对或空菜单')
    issue = store.register(review, menus)
    if issue.effective:
        return issue
    for i, seat in enumerate(SEATS):
        try:
            effect = link.apply_menu(seat, issue.lesson, f'issue-{issue.number}', 1, 0, cards[i])
        except DeskUnavailable:
            return find_issue(store, issue.lesson)
        if not effect['applied'] or tuple(effect['options']) != menus[i]:
            raise ValueError('席端初发状态与原单冲突')
    return store.confirm(issue.lesson)
