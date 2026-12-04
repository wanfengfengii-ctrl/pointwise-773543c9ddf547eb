import json
from dataclasses import asdict, dataclass

from catalog.topics import identifier, resolve_topics


@dataclass(frozen=True)
class DraftRevision:
    revision: int
    lesson: str
    seat: str
    topic: str
    title: str
    topics: tuple[str, ...]
    cues: tuple[str, ...]

    @classmethod
    def load(cls, data):
        return cls(data['revision'], data['lesson'], data['seat'], data['topic'], data['title'],
                   tuple(data['topics']), tuple(data['cues']))

    def card(self):
        return {'ref': self.revision, 'topic': self.topic, 'title': self.title, 'cues': list(self.cues)}


class RevisionStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''CREATE TABLE IF NOT EXISTS revisions (
            revision INTEGER PRIMARY KEY, lesson TEXT NOT NULL, seat TEXT NOT NULL,
            topic TEXT NOT NULL, title TEXT NOT NULL, topics TEXT NOT NULL, cues TEXT NOT NULL
        )''')
        self.db.execute('CREATE INDEX IF NOT EXISTS revision_topic ON revisions(lesson, seat, topic, revision)')

    def add(self, lesson, seat, topic, title, topics, cues, outline):
        if seat not in ('L', 'R'):
            raise ValueError('未知席别')
        identifier(topic)
        if not isinstance(title, str) or not title.strip():
            raise ValueError('题名不能为空')
        if not isinstance(cues, list) or any(not isinstance(cue, str) or not cue.strip() for cue in cues):
            raise ValueError('原稿提示须为有序文本列表')
        resolved = resolve_topics(topics, outline.topics)
        cursor = self.db.execute('''INSERT INTO revisions(lesson,seat,topic,title,topics,cues)
            VALUES (?,?,?,?,?,?)''', (lesson, seat, topic, title.strip(), json.dumps(resolved), json.dumps(cues)))
        return DraftRevision(cursor.lastrowid, lesson, seat, topic, title.strip(), resolved, tuple(cues))

    @staticmethod
    def _decode(row):
        revision, lesson, seat, topic, title, topics, cues = row
        return DraftRevision(revision, lesson, seat, topic, title, tuple(json.loads(topics)), tuple(json.loads(cues)))

    def get(self, lesson, revision):
        row = self.db.execute('SELECT * FROM revisions WHERE lesson=? AND revision=?', (lesson, revision)).fetchone()
        return self._decode(row) if row else None

    def list_current(self, lesson):
        rows = self.db.execute('''SELECT * FROM revisions WHERE revision IN (
            SELECT max(revision) FROM revisions WHERE lesson=? GROUP BY seat, topic
        ) ORDER BY seat, topic''', (lesson,))
        return tuple(self._decode(row) for row in rows)
