from html import escape
from urllib.parse import urlencode

from catalog.topics import identifier
from publication.conflicts import BusinessConflict
from publication.desk_link import DeskUnavailable
from publication.issue import find_issue
from publication.retire import drive, register

LABELS = {'pending': '待核', 'retired': '已退', 'conflict': '未退'}


def render_retire_form(lesson=''):
    return ('<h1>甲席退号重选</h1><form method="post" action="/retire">'
            f'<label>课次 <input name="lesson" required value="{escape(lesson)}"></label>'
            '<label>甲席原选题号 <input name="choice" required placeholder="例如 L-1"></label>'
            '<label>请求号 <input name="request" required placeholder="字母、数字、连字符或下划线"></label>'
            '<button>办理退号</button></form><form action="/retire/status">'
            f'<label>课次 <input name="lesson" required value="{escape(lesson)}"></label>'
            '<label>请求号 <input name="request" required></label>'
            '<button>按原请求号查单</button></form>')


def _opened_topics(review, record):
    if record.opened is None:
        return ''
    topics = '、'.join(review.references[ref].topic for ref in record.opened if ref in review.references)
    return topics or '无'


def render_retire_result(record, review):
    status = record.status
    code = 409 if status == 'conflict' else 200 if status == 'retired' else 202
    reason = f'<p>{escape(record.reason)}</p>' if record.reason else ''
    opened = ''
    if status == 'retired':
        opened = f'<p>本次重新开放的题：{escape(_opened_topics(review, record))}</p>'
    query = escape(urlencode({'lesson': record.lesson, 'request': record.request}))
    resume = ''
    if status == 'pending':
        resume = ('<form method="post" action="/retire">'
                  f'<input type="hidden" name="lesson" value="{escape(record.lesson)}">'
                  f'<input type="hidden" name="choice" value="{escape(record.choice)}">'
                  f'<input type="hidden" name="request" value="{escape(record.request)}">'
                  '<button>按原请求号续办</button></form>')
    return (code, f'<section data-retire="{escape(record.request)}" data-status="{status}">'
            f'<h1>退号 · {LABELS[status]}</h1>'
            f'<p>课次 {escape(record.lesson)} · 请求号 {escape(record.request)} · '
            f'原选题号 {escape(record.choice)}</p>{reason}{opened}'
            f'<p>状态 {LABELS[status]}。</p><a href="/retire/status?{query}">重查原请求</a>{resume}</section>')


def _choice_number(choice):
    prefix, serial = choice.split('-', 1) if '-' in choice else ('', '')
    if prefix != 'L' or not serial.isascii() or not serial.isdigit() or len(serial) > 19 \
            or not 0 < int(serial) <= 2**63 - 1:
        raise ValueError('甲席原选题号无效')
    return choice


def submit_retire(store, issues, lessons, link, form):
    lesson = identifier(form.get('lesson', ''))
    request = identifier(form.get('request', ''))
    choice = _choice_number(form.get('choice', ''))
    issue = find_issue(issues, lesson)
    if issue is None or not issue.effective:
        raise LookupError('无此已初发课次')
    review = lessons.review(lesson, issue.review)
    if review is None:
        raise LookupError('无此初发所据的冻结校对')
    registered = store.get(lesson, request)
    if registered is None:
        if store.retired_once(lesson):
            raise BusinessConflict('本课已经成功退号一次')
        try:
            receipt = link.read_receipt('L', lesson, choice)
        except DeskUnavailable:
            # The seat cannot confirm the number right now; record the request and
            # report an undetermined result so it can be reopened later.
            receipt = True
        if receipt is None:
            raise LookupError('无此甲席原选题号')
    record = register(store, issue, review, request, choice)
    return render_retire_result(drive(store, link, review, record, publish=True), review)


def submit_retire_status(store, issues, lessons, link, params):
    lesson = identifier(params.get('lesson', ''))
    request = identifier(params.get('request', ''))
    issue = find_issue(issues, lesson)
    if issue is None or not issue.effective:
        raise LookupError('无此已初发课次')
    record = store.get(lesson, request)
    if record is None:
        raise LookupError('无此退号请求')
    if record.review is None or lessons.review(lesson, record.review) is None:
        raise LookupError('无此退号请求所据的冻结校对')
    review = lessons.review(lesson, record.review)
    return render_retire_result(drive(store, link, review, record, publish=False), review)
