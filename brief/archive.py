import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass

from brief.assembly import BriefDocument, assemble_brief
from brief.evidence import EvidenceRejected, collect_evidence


@dataclass(frozen=True)
class ArchivedBrief:
    number: int
    document: BriefDocument


class BriefArchive:
    def __init__(self, path):
        self.path = path

    def connect(self):
        return sqlite3.connect(self.path, timeout=8)

    def initialize(self):
        with closing(self.connect()) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS briefs (
                number INTEGER PRIMARY KEY, lesson TEXT NOT NULL UNIQUE, payload TEXT NOT NULL
            )''')


def seal_brief(archive, lesson, review, link, fetch_revision, numbers, guard=None):
    evidence = collect_evidence(lesson, review, link, fetch_revision, numbers)
    doc = assemble_brief(evidence)
    payload = json.dumps(asdict(doc), ensure_ascii=False, sort_keys=True)
    with closing(archive.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if guard is not None and guard(db, evidence):
            raise EvidenceRejected('该原选题号正在办理退号或已经退号，不能签存')
        db.execute('INSERT INTO briefs(lesson,payload) VALUES (?,?) ON CONFLICT(lesson) DO NOTHING',
                   (lesson, payload))
        number, saved = db.execute('SELECT number,payload FROM briefs WHERE lesson=?', (lesson,)).fetchone()
        if saved != payload:
            raise EvidenceRejected('已有封存件与本次证据不同')
        return ArchivedBrief(number, doc)


def read_brief(archive, number):
    with closing(archive.connect()) as db:
        row = db.execute('SELECT payload FROM briefs WHERE number=?', (number,)).fetchone()
    if not row:
        return None
    data = json.loads(row[0])
    return ArchivedBrief(number, BriefDocument(data['lesson'], data['review'], tuple(data['entries'])))
