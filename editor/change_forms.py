from html import escape

from editor.publish_forms import read_menus
from editor.status_page import render_change_status
from publication.change import find_change, resume_change, submit_change
from publication.issue import find_issue


def render_change_form(lesson=''):
    return ('<h1>改版与查单</h1><form method="post" action="/change">'
            f'<label>课次 <input name="lesson" required value="{escape(lesson)}"></label>'
            '<label>甲目标菜单 <input name="left" required></label>'
            '<label>乙目标菜单 <input name="right" required></label><p>用逗号分隔题号。</p>'
            '<button>核定并办理</button></form><form action="/change/status">'
            f'<label>课次 <input name="lesson" required value="{escape(lesson)}"></label>'
            '<label>改版号 <input name="number" type="number" min="1" required></label><button>查原单</button></form>')


def submit_change_form(store, issues, lessons, link, form):
    lesson = form['lesson']
    issue = find_issue(issues, lesson)
    if issue is None or not issue.effective:
        raise ValueError('本课尚无已生效初发')
    review = lessons.review(lesson, issue.review)
    if review is None:
        raise LookupError('无此初发所据的冻结校对')
    number = int(form['number']) if form.get('number') else None
    order = submit_change(store, link, issue, review, read_menus(review, form), number)
    return render_change_status(order, review)


def submit_resume_form(store, lessons, link, form):
    lesson, number = form['lesson'], int(form['number'])
    order = find_change(store, lesson, number)
    if order is None:
        return render_change_status(None, None)
    review = lessons.review(lesson, order.review)
    if review is None:
        raise LookupError('无此改版单所据的冻结校对')
    return render_change_status(resume_change(store, link, review, lesson, number), review)
