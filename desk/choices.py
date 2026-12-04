from contextlib import closing

from desk.choice_forms import ChoiceFormStore
from desk.receipts import insert_choice


class ChoiceRejected(ValueError):
    pass


def submit_choice(store, lesson, form_number, ref):
    with closing(store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        form = ChoiceFormStore(db).get(lesson, store.seat, form_number)
        if form is None or ref not in form.grants:
            raise ChoiceRejected('此题不在本课本席的原页上')
        current = store.read_in(db, lesson)
        if current.choice:
            if current.choice.ref == ref:
                return current.choice
            raise ChoiceRejected('本席已经选定另一题')
        grants = {card['ref']: card['grant'] for card in current.cards}
        if grants.get(ref) != form.grants[ref]:
            raise ChoiceRejected('此题已从这张原页撤下，请刷新菜单')
        return insert_choice(db, lesson, store.seat, ref)
