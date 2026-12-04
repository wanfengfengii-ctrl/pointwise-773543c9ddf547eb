from html import escape
from urllib.parse import urlencode

from publication.issue import issue_menus


def _codes(raw):
    return [item.strip() for item in raw.split(',') if item.strip()]


def read_menus(review, form):
    return (review.menu_refs('L', _codes(form.get('left', ''))),
            review.menu_refs('R', _codes(form.get('right', ''))))


def render_issue_form(review):
    by_seat = {seat: '、'.join(draft.topic for draft in review.revisions if draft.seat == seat) for seat in ('L', 'R')}
    refs = review.references
    pairs = '、'.join(f'{refs[pair.left].topic}/{refs[pair.right].topic}' for pair in review.pairs)
    return (f'<h1>发题 · {escape(review.lesson)}</h1><p>冻结校对 {review.number}。'
            f'合法题对 {escape(pairs) if pairs else "无"}。</p><form method="post" action="/issue">'
            f'<input type="hidden" name="lesson" value="{escape(review.lesson)}">'
            f'<input type="hidden" name="review" value="{review.number}">'
            f'<label>甲菜单 <input name="left" required></label><p>甲题号 {escape(by_seat["L"])}</p>'
            f'<label>乙菜单 <input name="right" required></label><p>乙题号 {escape(by_seat["R"])}</p>'
            '<p>用逗号分隔题号。</p><button>发给两席</button></form>')


def submit_issue_form(store, link, review, form):
    issue = issue_menus(store, link, review, read_menus(review, form))
    if issue.effective:
        query = escape(urlencode({'lesson': issue.lesson}))
        return (200, f'<section data-issue="{issue.number}" data-status="effective"><h1>两席已领题</h1>'
                f'<p>发题号 {issue.number}</p><a href="/change?{query}">办理改版</a></section>')
    return (202, f'<section data-issue="{issue.number}" data-status="pending"><h1>初发待核</h1>'
            f'<p>发题号 {issue.number}。保持原课次和菜单重投。</p></section>')
