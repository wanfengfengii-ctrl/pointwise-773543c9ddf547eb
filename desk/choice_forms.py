import json
from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode


@dataclass(frozen=True)
class ChoiceForm:
    number: int
    lesson: str
    seat: str
    grants: dict[int, int]


class ChoiceFormStore:
    def __init__(self, db):
        self.db = db

    def initialize(self):
        self.db.execute('''CREATE TABLE IF NOT EXISTS choice_forms (
            number INTEGER PRIMARY KEY, lesson TEXT NOT NULL, seat TEXT NOT NULL, grants TEXT NOT NULL
        )''')

    def create(self, menu):
        grants = {card['ref']: card['grant'] for card in menu.cards}
        cursor = self.db.execute('INSERT INTO choice_forms(lesson,seat,grants) VALUES (?,?,?)',
                                 (menu.lesson, menu.seat, json.dumps(grants)))
        return ChoiceForm(cursor.lastrowid, menu.lesson, menu.seat, grants)

    def get(self, lesson, seat, number):
        row = self.db.execute('SELECT grants FROM choice_forms WHERE lesson=? AND seat=? AND number=?',
                              (lesson, seat, number)).fetchone()
        if row is None:
            return None
        return ChoiceForm(number, lesson, seat, {int(ref): grant for ref, grant in json.loads(row[0]).items()})


def parse_choice_form(form):
    lesson = form.get('lesson', '')
    number, ref = form.get('form', ''), form.get('ref', '')
    if not lesson or not all(value.isascii() and value.isdigit() and 0 < int(value) <= 2**63 - 1
                             for value in (number, ref) if len(value) <= 19) or not (
                                 1 <= len(number) <= 19 and 1 <= len(ref) <= 19):
        raise ValueError('原页表单或题号无效')
    return lesson, int(number), int(ref)


def render_receipt(receipt, title=None):
    label = f'〈{escape(title)}〉' if title else ''
    query = escape(urlencode({'lesson': receipt.lesson, 'number': receipt.number}))
    if receipt.retired:
        return (f'<section data-choice="{escape(receipt.number)}" data-ref="{receipt.ref}" data-status="retired">'
                f'<p>原选题号 {escape(receipt.number)} 已退，原稿修订 {receipt.ref}。</p>'
                f'<a href="/receipt?{query}">查看已退选题号</a></section>')
    return (f'<section data-choice="{escape(receipt.number)}" data-ref="{receipt.ref}">'
            f'<p>已选定{label}，原稿修订 {receipt.ref}。</p>'
            f'<a href="/receipt?{query}">选题号 {escape(receipt.number)}</a></section>')


def render_menu(menu, form=None):
    label = '甲席' if menu.seat == 'L' else '乙席'
    heading = f'<h1>{label}选题 · {escape(menu.lesson)}</h1>'
    if menu.choice:
        chosen = next((card for card in menu.cards if card['ref'] == menu.choice.ref), None)
        return heading + render_receipt(menu.choice, chosen['title'] if chosen else None)
    if form is None:
        return heading + '<p data-status="unissued">本课尚未发题。</p>'
    cards = []
    for card in menu.cards:
        cues = ''.join(f'<li>{escape(cue)}</li>' for cue in card['cues'])
        cards.append(f'<article><h2>{escape(card["topic"])} · {escape(card["title"])}</h2><ol>{cues}</ol>'
                     f'<button name="ref" value="{card["ref"]}" data-topic="{escape(card["topic"])}">'
                     f'选 {escape(card["topic"])}</button></article>')
    return (heading + f'<form method="post" action="/choose" data-form="{form.number}">'
            f'<input type="hidden" name="lesson" value="{escape(menu.lesson)}">'
            f'<input type="hidden" name="form" value="{form.number}">'
            + ''.join(cards) + '</form>')
