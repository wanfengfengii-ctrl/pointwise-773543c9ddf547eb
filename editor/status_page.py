from html import escape
from urllib.parse import urlencode

from publication.change import find_change, refresh_change_status


STATUS_LABELS = {'pending': '待核', 'working': '办理中', 'effective': '已生效', 'conflict': '冲突'}


def render_change_status(order, review):
    if order is None:
        return 404, '<p>无此改版单。</p>'
    status = order.status
    code = 409 if status == 'conflict' else 200 if status == 'effective' else 202
    confirmed = []
    for view in order.confirmed:
        label = '甲席' if view['seat'] == 'L' else '乙席'
        topics = '、'.join(review.references[ref].topic for ref in view['options'])
        choice = view['choice']
        selected = f'，原选题号 {escape(choice["number"])}' if choice else ''
        confirmed.append(f'<li>{label} · 实际菜单 {escape(topics)}{selected}</li>')
    reason = f'<p>{escape(order.reason)}</p>' if order.reason else ''
    query = escape(urlencode({'lesson': order.lesson, 'number': order.number}))
    resume = ''
    if status in ('pending', 'working'):
        resume = ('<form method="post" action="/change/resume">'
                  f'<input type="hidden" name="lesson" value="{escape(order.lesson)}">'
                  f'<input type="hidden" name="number" value="{order.number}"><button>按原号续办</button></form>')
    return (code, f'<section data-order="{order.number}" data-status="{status}">'
            f'<h1>改版 {order.number} · {STATUS_LABELS[status]}</h1>{reason}'
            f'<ul>{"".join(confirmed)}</ul><a href="/change/status?{query}">重查原单</a>{resume}</section>')


def read_status_page(store, lessons, link, lesson, number):
    order = find_change(store, lesson, number)
    if order is None:
        return render_change_status(None, None)
    review = lessons.review(lesson, order.review)
    if review is None:
        raise LookupError('无此改版单所据的冻结校对')
    return render_change_status(refresh_change_status(store, link, review, lesson, number), review)
