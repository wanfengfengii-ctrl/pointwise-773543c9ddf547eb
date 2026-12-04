from dataclasses import dataclass


@dataclass(frozen=True)
class ChoiceReceipt:
    number: str
    lesson: str
    seat: str
    ref: int
    retired: bool = False


def initialize_choices(db):
    db.execute('''CREATE TABLE IF NOT EXISTS choices (
        serial INTEGER PRIMARY KEY, lesson TEXT NOT NULL, seat TEXT NOT NULL, ref INTEGER NOT NULL,
        retired INTEGER NOT NULL DEFAULT 0
    )''')
    columns = [row[1] for row in db.execute('PRAGMA table_info(choices)')]
    if 'retired' not in columns:
        db.execute('ALTER TABLE choices RENAME TO choices_legacy')
        db.execute('''CREATE TABLE choices (
            serial INTEGER PRIMARY KEY, lesson TEXT NOT NULL, seat TEXT NOT NULL, ref INTEGER NOT NULL,
            retired INTEGER NOT NULL DEFAULT 0
        )''')
        db.execute('INSERT INTO choices(serial,lesson,seat,ref) SELECT serial,lesson,seat,ref FROM choices_legacy')
        db.execute('DROP TABLE choices_legacy')
    db.execute('CREATE UNIQUE INDEX IF NOT EXISTS choices_active '
               'ON choices(lesson,seat) WHERE retired=0')
    db.execute("UPDATE choices SET retired=0 WHERE retired IS NULL")


def insert_choice(db, lesson, seat, ref):
    cursor = db.execute('INSERT INTO choices(lesson,seat,ref,retired) VALUES (?,?,?,0)',
                        (lesson, seat, ref))
    return ChoiceReceipt(f'{seat}-{cursor.lastrowid}', lesson, seat, ref)


def _receipt(row):
    if row is None:
        return None
    serial, lesson, seat, ref, retired = row
    return ChoiceReceipt(f'{seat}-{serial}', lesson, seat, ref, bool(retired))


def read_receipt(db, lesson, seat, number):
    prefix = seat + '-'
    if not number.startswith(prefix):
        return None
    serial = number[len(prefix):]
    if not serial.isascii() or not serial.isdigit() or len(serial) > 19 or int(serial) > 2**63 - 1:
        return None
    row = db.execute('SELECT serial,lesson,seat,ref,retired FROM choices WHERE serial=? AND lesson=? AND seat=?',
                     (int(serial), lesson, seat)).fetchone()
    receipt = _receipt(row)
    return receipt if receipt and receipt.number == number else None


def read_seat_choice(db, lesson, seat):
    row = db.execute('SELECT serial,lesson,seat,ref,retired FROM choices '
                     'WHERE lesson=? AND seat=? AND retired=0', (lesson, seat)).fetchone()
    return _receipt(row)
