import json
from html import escape
from urllib.parse import urlencode

from catalog.lesson import freeze_review, prepare_review


def render_review_form(lesson=''):
    return ('<h1>录入与校对讲题</h1><form method="post" action="/review">'
            f'<label>课次 <input name="lesson" required value="{escape(lesson)}"></label>'
            '<label>课次大纲和稿件 JSON <textarea name="data" rows="12" '
            'placeholder="留空则校对已登记稿件"></textarea></label><button>查看校对预览</button></form>')


def render_preview(preview):
    revisions = {draft.revision: draft for draft in preview.revisions}
    rows = []
    for pair in preview.pairs:
        left, right = revisions[pair.left], revisions[pair.right]
        rows.append(f'<li data-pair="{escape(left.topic)}/{escape(right.topic)}">'
                    f'{escape(left.topic)} / {escape(right.topic)} · 原稿 {pair.left}/{pair.right}</li>')
    results = '<ol>' + ''.join(rows) + '</ol>' if rows else '<p data-status="empty">没有合法题对。</p>'
    lesson = escape(preview.lesson)
    query = escape(urlencode({'lesson': preview.lesson, 'preview': preview.number}))
    return (f'<section data-preview="{preview.number}"><h1>{lesson}的校对预览</h1>{results}'
            f'<a href="/review?{query}">重看此预览</a><form method="post" action="/review/confirm">'
            f'<input type="hidden" name="lesson" value="{lesson}">'
            f'<input type="hidden" name="preview" value="{preview.number}"><button>冻结此校对</button>'
            '</form></section>')


def submit_review_form(store, form):
    raw = form.get('data', '').strip()
    data = json.loads(raw) if raw else None
    if raw and not isinstance(data, dict):
        raise ValueError('录入内容须为 JSON 对象')
    return 200, render_preview(prepare_review(store, form['lesson'], data))


def confirm_review_form(store, form):
    review = freeze_review(store, form['lesson'], int(form['preview']))
    query = escape(urlencode({'lesson': review.lesson, 'review': review.number}))
    return (200, f'<section data-review="{review.number}"><h1>已冻结校对 {review.number}</h1>'
            f'<p>合法题对 {len(review.pairs)} 组。</p><a href="/issue?{query}">办理初发</a></section>')
