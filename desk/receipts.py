from dataclasses import dataclass


@dataclass(frozen=True)
class ChoiceReceipt:
    number: str
    lesson: str
    seat: str
    ref: int


def initialize_choices(db):
    db.execute('''CREATE TABLE IF NOT EXISTS choices (
        serial INTEGER PRIMARY KEY, lesson TEXT NOT NULL, seat TEXT NOT NULL, ref INTEGER NOT NULL,
        UNIQUE(lesson, seat)
    )''')


def insert_choice(db, lesson, seat, ref):
    cursor = db.execute('INSERT INTO choices(lesson,seat,ref) VALUES (?,?,?)', (lesson, seat, ref))
    return ChoiceReceipt(f'{seat}-{cursor.lastrowid}', lesson, seat, ref)


def _receipt(row):
    if row is None:
        return None
    serial, lesson, seat, ref = row
    return ChoiceReceipt(f'{seat}-{serial}', lesson, seat, ref)


def read_receipt(db, lesson, seat, number):
    prefix = seat + '-'
    if not number.startswith(prefix):
        return None
    serial = number[len(prefix):]
    if not serial.isascii() or not serial.isdigit() or len(serial) > 19 or int(serial) > 2**63 - 1:
        return None
    row = db.execute('SELECT * FROM choices WHERE serial=? AND lesson=? AND seat=?',
                     (int(serial), lesson, seat)).fetchone()
    receipt = _receipt(row)
    return receipt if receipt and receipt.number == number else None


def read_seat_choice(db, lesson, seat):
    return _receipt(db.execute('SELECT * FROM choices WHERE lesson=? AND seat=?', (lesson, seat)).fetchone())
