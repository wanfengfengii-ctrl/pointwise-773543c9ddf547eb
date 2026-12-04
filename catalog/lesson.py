import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from catalog.compatibility import ReviewedPair, calculate_pairs
from catalog.review_snapshots import ReviewStore, read_snapshot, snapshot_data
from catalog.revisions import DraftRevision, RevisionStore
from catalog.topics import identifier, make_outline, resolve_topics


@dataclass(frozen=True)
class ReviewPreview:
    lesson: str
    number: int
    revisions: tuple[DraftRevision, ...]
    pairs: tuple[ReviewedPair, ...]


class LessonStore:
    def __init__(self, path):
        self.path = path

    def connect(self):
        return sqlite3.connect(self.path, timeout=8)

    def initialize(self):
        with closing(self.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS lessons (lesson TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('''CREATE TABLE IF NOT EXISTS review_previews (
                number INTEGER PRIMARY KEY, lesson TEXT NOT NULL, payload TEXT NOT NULL
            )''')
            RevisionStore(db).initialize()
            ReviewStore(db).initialize()

    def preview(self, lesson, number):
        with closing(self.connect()) as db:
            return _read_preview(db, lesson, number)

    def review(self, lesson, number):
        with closing(self.connect()) as db:
            return ReviewStore(db).get(lesson, number)

    def revision(self, lesson, number):
        with closing(self.connect()) as db:
            return RevisionStore(db).get(lesson, number)


def _read_preview(db, lesson, number):
    row = db.execute('SELECT payload FROM review_previews WHERE lesson=? AND number=?',
                     (lesson, number)).fetchone()
    return ReviewPreview(lesson, number, *read_snapshot(row[0])) if row else None


def _save_inputs(db, lesson, data):
    if not isinstance(data, dict):
        raise ValueError('课次录入须为 JSON 对象')
    if data.get('lesson', lesson) != lesson:
        raise ValueError('录入数据与表单课次不一致')
    title = data['title']
    if not isinstance(title, str) or not title.strip():
        raise ValueError('课次名称不能为空')
    outline = make_outline(data['topics'], data['required'])
    store = RevisionStore(db)
    drafts = data.get('drafts', [])
    if not isinstance(drafts, list) or any(not isinstance(draft, dict) for draft in drafts):
        raise ValueError('题稿须为对象列表')
    identities = [(draft['seat'], draft['topic']) for draft in drafts
                  if isinstance(draft.get('seat'), str) and isinstance(draft.get('topic'), str)]
    if len(identities) != len(drafts) or len(set(identities)) != len(drafts):
        raise ValueError('一次录入中每席题号只能出现一次')
    for draft in drafts:
        store.add(lesson, draft['seat'], draft['topic'], draft['title'], draft['topics'], draft['cues'], outline)
    payload = {'title': title, 'topics': outline.topics, 'required': outline.required,
               'exclusions': data.get('exclusions', [])}
    db.execute('''INSERT INTO lessons VALUES (?,?)
        ON CONFLICT(lesson) DO UPDATE SET payload=excluded.payload''',
               (lesson, json.dumps(payload, ensure_ascii=False)))


def _calculate(db, lesson):
    row = db.execute('SELECT payload FROM lessons WHERE lesson=?', (lesson,)).fetchone()
    if not row:
        raise LookupError('未知课次')
    data = json.loads(row[0])
    outline = make_outline(data['topics'], data['required'])
    revisions = RevisionStore(db).list_current(lesson)
    for draft in revisions:
        resolve_topics(draft.topics, outline.topics)
    return revisions, calculate_pairs(outline, revisions, data['exclusions'])


def prepare_review(store, lesson, data=None):
    identifier(lesson)
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if data is not None:
            _save_inputs(db, lesson, data)
        revisions, pairs = _calculate(db, lesson)
        cursor = db.execute('INSERT INTO review_previews(lesson,payload) VALUES (?,?)',
                            (lesson, snapshot_data(revisions, pairs)))
        return ReviewPreview(lesson, cursor.lastrowid, revisions, pairs)


def freeze_review(store, lesson, number):
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        preview = _read_preview(db, lesson, number)
        if preview is None:
            raise LookupError('无此课次的校对预览')
        revisions = RevisionStore(db)
        if any(revisions.get(lesson, draft.revision) != draft for draft in preview.revisions):
            raise ValueError('校对所据的原稿修订不符')
        return ReviewStore(db).freeze(lesson, number, preview.revisions, preview.pairs)


def seed_lesson(store, data):
    lesson = identifier(data['lesson'])
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM lessons WHERE lesson=?', (lesson,)).fetchone():
            return False
        _save_inputs(db, lesson, data)
        _calculate(db, lesson)
        return True
