import argparse
import hmac
import json
import re
from contextlib import ExitStack, closing
from dataclasses import asdict
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, build_opener

from brief.archive import BriefArchive
from brief.evidence import EvidenceRejected
from brief.view import read_brief_page, render_seal_form, submit_seal
from catalog.lesson import LessonStore, seed_lesson
from catalog.topics import identifier
from desk.choice_forms import ChoiceFormStore, parse_choice_form, render_menu, render_receipt
from desk.choices import ChoiceRejected, submit_choice
from desk.effect_receipts import find_effect
from desk.menus import DeskMenuStore, apply_menu, read_desk_state, retire_choice
from desk.receipts import read_receipt
from editor.catalog_forms import confirm_review_form, render_preview, render_review_form, submit_review_form
from editor.change_forms import render_change_form, submit_change_form, submit_resume_form
from editor.publish_forms import render_issue_form, submit_issue_form
from editor.retire_forms import render_retire_form, submit_retire, submit_retire_status
from editor.status_page import read_status_page
from publication.change import ChangeStore
from publication.conflicts import BusinessConflict
from publication.desk_link import DeskLink, DeskUnavailable
from publication.issue import IssueStore, find_issue
from publication.retire import RetireStore


DEFAULT_SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'lessons.json'


def initialize_local_state(path, seat=None, sample=None):
    if seat is not None:
        desks = DeskMenuStore(path, seat)
        desks.initialize()
        with closing(desks.connect()) as db, db:
            ChoiceFormStore(db).initialize()
        return
    lessons = LessonStore(path)
    lessons.initialize()
    IssueStore(path).initialize()
    ChangeStore(path).initialize()
    BriefArchive(path).initialize()
    RetireStore(path).initialize()
    if sample is not None:
        for data in json.loads(Path(sample).read_text(encoding='utf-8')):
            seed_lesson(lessons, data)


def _page(fragment, navigation):
    return ('<!doctype html><html lang="zh-CN"><meta charset="UTF-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>科学馆双席合讲</title><style>body{font:16px/1.6 system-ui,sans-serif;max-width:56rem;'
            'margin:2rem auto;padding:0 1rem;color:#132b32;background:#f6faf9}nav a{margin-right:1.2rem}'
            'article,section{background:white;padding:1rem;margin:1rem 0;border:1px solid #c5dbd5}'
            'label,textarea{display:block;margin:.6rem 0}textarea{width:100%;box-sizing:border-box}'
            'button{background:#125b50;color:white;padding:.55rem .85rem;border:0;border-radius:.25rem}'
            'input,textarea{font:inherit}a{color:#125b50}</style>'
            f'<nav>{navigation}</nav><main>{fragment}</main></html>')


def _number(params, name):
    text = params.get(name, '')
    if not text.isascii() or not text.isdigit() or len(text) > 19 or not 0 < int(text) <= 2**63 - 1:
        raise ValueError('原号无效')
    return int(text)


def _fields(raw):
    values = parse_qs(raw, keep_blank_values=True, max_num_fields=40, errors='strict')
    if any(len(items) != 1 for items in values.values()):
        raise ValueError('表单字段不得重复')
    return {key: items[0] for key, items in values.items()}


def _build(address, dispatch, navigation, key=None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._route()

        def do_POST(self):
            self._route()

        def log_message(self, format, *args):
            return

        def _route(self):
            path = urlsplit(self.path)
            internal = path.path.startswith('/internal/')
            try:
                if internal and (key is None or not hmac.compare_digest(
                        key.encode(), self.headers.get('X-Desk-Key', '').encode())):
                    self._send(403, {'error': '禁止访问席端事务入口'}, True)
                    return
                params = _fields(path.query)
                if self.command == 'POST':
                    length = int(self.headers.get('Content-Length', '0'))
                    if length < 1 or length > 1024 * 1024:
                        raise ValueError('提交内容为空或超过允许大小')
                    raw = self.rfile.read(length).decode('utf-8')
                    params = json.loads(raw) if internal else _fields(raw)
                    if not isinstance(params, dict):
                        raise ValueError('请求内容须为对象')
                result = dispatch(self.command, path.path, params)
                if result is None:
                    self.close_connection = True
                    return
                code, body = result
            except (ChoiceRejected, EvidenceRejected) as error:
                code, body = 409, str(error)
            except BusinessConflict as error:
                code, body = 409, str(error)
            except (KeyError, ValueError, OverflowError) as error:
                code, body = 400, str(error)
            except LookupError as error:
                code, body = 404, str(error)
            except DeskUnavailable as error:
                code, body = 503, str(error)
            if code >= 400:
                if internal and isinstance(body, str):
                    body = {'error': body}
                elif not internal and not body.startswith(('<p>', '<section')):
                    body = f'<p>{escape(body)}</p>'
                elif not internal:
                    # Route renderers return fragments. Exception messages are escaped above routes.
                    if not body.startswith(('<p>无此', '<section data-order=', '<section data-retire=')):
                        body = f'<p>{escape(body)}</p>'
            self._send(code, body, internal)

        def _send(self, code, body, internal):
            text = json.dumps(body, ensure_ascii=False) if internal else _page(body, navigation)
            data = text.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8' if internal else 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

    return ThreadingHTTPServer(address, Handler)


def build_editor_server(path, left, right, key, address=('127.0.0.1', 0)):
    initialize_local_state(path)
    lessons, issues, changes = LessonStore(path), IssueStore(path), ChangeStore(path)
    archive = BriefArchive(path)
    retires = RetireStore(path)
    link = DeskLink(left, right, key)
    navigation = ('<a href="/review">录入校对</a><a href="/change">改版查单</a>'
                  '<a href="/retire">甲席退号</a><a href="/brief">合讲单</a>')

    def issue_review(lesson, review_number):
        review = lessons.review(lesson, review_number)
        if review is None:
            raise LookupError('无此课次的冻结校对')
        return review

    def dispatch(method, route, params):
        lesson = params.get('lesson', '')
        action = method, route
        if action in (('GET', '/'), ('GET', '/review')):
            if 'preview' in params:
                preview = lessons.preview(lesson, _number(params, 'preview'))
                if preview is None:
                    raise LookupError('无此校对预览')
                return 200, render_preview(preview)
            return 200, render_review_form(lesson)
        if action == ('POST', '/review'):
            return submit_review_form(lessons, params)
        if action == ('POST', '/review/confirm'):
            _number(params, 'preview')
            return confirm_review_form(lessons, params)
        if action in (('GET', '/issue'), ('POST', '/issue')):
            review = issue_review(lesson, _number(params, 'review'))
            if method == 'GET':
                return 200, render_issue_form(review)
            return submit_issue_form(issues, link, review, params)
        if action == ('GET', '/change'):
            return 200, render_change_form(lesson)
        if action == ('POST', '/change'):
            if params.get('number'):
                _number(params, 'number')
            return submit_change_form(changes, issues, lessons, link, params)
        if action == ('GET', '/change/status'):
            return read_status_page(changes, lessons, link, lesson, _number(params, 'number'))
        if action == ('POST', '/change/resume'):
            _number(params, 'number')
            return submit_resume_form(changes, lessons, link, params)
        if action == ('GET', '/brief'):
            return 200, render_seal_form(lesson)
        if action == ('POST', '/brief'):
            issue = find_issue(issues, lesson)
            review = issue_review(lesson, issue.review) if issue and issue.effective else None
            return submit_seal(archive, review, link, lessons.revision, params)
        if action in (('GET', '/retire'), ('POST', '/retire')):
            if method == 'GET':
                return 200, render_retire_form(lesson)
            return submit_retire(retires, issues, lessons, link, params)
        if action == ('GET', '/retire/status'):
            return submit_retire_status(retires, issues, lessons, link, params)
        if action == ('GET', '/brief/read'):
            return read_brief_page(archive, _number(params, 'number'))
        raise LookupError('无此馆务页面')

    return _build(address, dispatch, navigation)


def build_desk_server(path, seat, key, address=('127.0.0.1', 0), timing=None):
    initialize_local_state(path, seat)
    store = DeskMenuStore(path, seat)
    navigation = '<a href="/">本席选题</a>'

    def dispatch(method, route, params):
        action = method, route
        if action == ('GET', '/'):
            return (200, '<h1>本席选题</h1><form action="/menu"><label>课次 '
                    '<input name="lesson" required></label><button>查看菜单</button></form>')
        lesson = identifier(params.get('lesson', ''))
        if action == ('GET', '/menu'):
            with closing(store.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                menu = store.read_in(db, lesson)
                form = ChoiceFormStore(db).create(menu) if menu.cards and menu.choice is None else None
                return 200, render_menu(menu, form)
        if action == ('POST', '/choose'):
            return 200, render_receipt(submit_choice(store, *parse_choice_form(params)))
        if action in (('GET', '/receipt'), ('GET', '/internal/receipt')):
            with closing(store.connect()) as db:
                receipt = read_receipt(db, lesson, seat, params['number'])
            if receipt is None:
                raise LookupError('无此选题回执')
            return 200, asdict(receipt) if route.startswith('/internal/') else render_receipt(receipt)
        if action == ('GET', '/internal/state'):
            menu = read_desk_state(store, lesson)
            choice = asdict(menu.choice) if menu.choice else None
            return 200, {'lesson': lesson, 'seat': seat, 'revision': menu.revision,
                         'options': menu.options, 'choice': choice}
        if action == ('GET', '/internal/effect'):
            with closing(store.connect()) as db:
                effect = find_effect(db, lesson, seat, params['order'], _number(params, 'step'))
            if effect is None:
                raise LookupError('无此生效步骤')
            return 200, asdict(effect)
        if action == ('POST', '/internal/apply'):
            if timing is not None:
                timing.before(params)
            effect = apply_menu(store, lesson, identifier(params['order']), params['step'],
                                params['expected'], params['cards'])
            if timing is not None and timing.after(params, effect):
                return None
            return 200, asdict(effect)
        if action == ('POST', '/internal/retire'):
            if timing is not None:
                timing.before(params)
            effect = retire_choice(store, lesson, identifier(params['order']), params['step'],
                                   params['expected'], params['cards'], params['number'])
            if timing is not None and timing.after(params, effect):
                return None
            return 200, asdict(effect)
        raise LookupError('无此席端页面')

    return _build(address, dispatch, navigation, key)


def _demo():
    opener = build_opener(ProxyHandler({}))

    def open_page(base, route, fields=None):
        body = None if fields is None else urlencode(fields).encode()
        with opener.open(base + route, data=body, timeout=10) as response:
            return response.read().decode('utf-8')

    def attribute(page, name):
        match = re.search(r'data-' + name + r'="([^"]+)"', page)
        if match is None:
            raise RuntimeError(f'演示缺少业务字段 {name}')
        return match[1]

    with TemporaryDirectory(prefix='museum-demo-') as root, ExitStack() as stack:
        root = Path(root)
        key = 'museum-demo-local'
        path = root / 'editor.sqlite3'
        initialize_local_state(path, sample=DEFAULT_SAMPLE)

        def run(server):
            stack.callback(server.server_close)
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
            return f'http://127.0.0.1:{server.server_port}'

        left = run(build_desk_server(root / 'left.sqlite3', 'L', key))
        right = run(build_desk_server(root / 'right.sqlite3', 'R', key))
        editor = run(build_editor_server(path, left, right, key))
        lesson = 'prisms'
        preview = open_page(editor, '/review', {'lesson': lesson})
        pairs = re.findall(r'data-pair="([^"]+)"', preview)
        expected_pairs = ['A/X', 'A/Y', 'A/Z', 'B/X', 'B/Y', 'C/X', 'C/Z']
        if pairs != expected_pairs:
            raise RuntimeError(f'校对结果不符：{pairs}')
        review = attribute(open_page(editor, '/review/confirm', {'lesson': lesson, 'preview': attribute(preview, 'preview')}), 'review')
        open_page(editor, '/issue', {'lesson': lesson, 'review': review, 'left': 'A,B', 'right': 'X,Y'})
        old_pages = [open_page(base, '/menu?lesson=prisms') for base in (left, right)]
        order = open_page(editor, '/change', {'lesson': lesson, 'left': 'A,C', 'right': 'X,Z'})
        current = [re.findall(r'data-topic="([^"]+)"', open_page(base, '/menu?lesson=prisms')) for base in (left, right)]
        expected_menus = [['A', 'C'], ['X', 'Z']]
        if attribute(order, 'status') != 'effective' or current != expected_menus:
            raise RuntimeError(f'实际目标菜单不符：{current}')
        receipts = []
        for base, page, topic in zip((left, right), old_pages, ('A', 'X')):
            ref = re.search(r'name="ref" value="(\d+)" data-topic="' + topic + '"', page)[1]
            receipt = open_page(base, '/choose', {'lesson': lesson, 'form': attribute(page, 'form'), 'ref': ref})
            receipts.append(attribute(receipt, 'choice'))
        brief = open_page(editor, '/brief', {'lesson': lesson, 'left': receipts[0], 'right': receipts[1]})
        number = attribute(brief, 'brief')
        reread = open_page(editor, '/brief/read?number=' + number)
        sealed_topics = re.findall(r'data-topic="([^"]+)"', reread)
        if sealed_topics != ['A', 'X'] or reread != brief or re.findall(r'data-choice="([^"]+)"', reread) != receipts:
            raise RuntimeError('合讲单未按原实选封存')
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v1.coverage', 'input': {'lesson': lesson, 'required': ['原理', '观察'],
                'left': {'A': ['原理'], 'B': ['原理'], 'C': ['原理'], 'D': ['延伸']},
                'right': {'X': ['观察'], 'Y': ['观察'], 'Z': ['观察']}, 'exclusions': ['Z/B', 'C/Y']},
            'expected': expected_pairs, 'actual': pairs,
            'downstream_expected': {'menus': expected_menus, 'brief': ['A', 'X']},
            'downstream_actual': {'menus': current, 'brief': sealed_topics},
            'code_paths': ['catalog/compatibility.py', 'publication/transition_plan.py', 'desk/choices.py', 'brief/archive.py'],
            'oracle': '逐项枚举手算：D 缺原理，B/Z 与 C/Y 互斥，其余七对合法；从原页选 A/X 后按甲乙顺序复领。'
        }, ensure_ascii=False))
        print(f'改版 {attribute(order, "order")} 已生效，实际选题 {receipts[0]} / {receipts[1]}，合讲单 {number}。')


def main(argv=None):
    parser = argparse.ArgumentParser(description='科学馆双席合讲工作台')
    commands = parser.add_subparsers(dest='command', required=True)
    seed = commands.add_parser('init')
    seed.add_argument('--db', type=Path, required=True)
    seed.add_argument('--sample', type=Path, default=DEFAULT_SAMPLE)
    commands.add_parser('demo')
    editor = commands.add_parser('editor')
    desk = commands.add_parser('desk')
    for service in (editor, desk):
        service.add_argument('--db', type=Path, required=True)
        service.add_argument('--port', type=int, required=True)
        service.add_argument('--key', required=True)
    desk.add_argument('--seat', choices=('L', 'R'), required=True)
    editor.add_argument('--left', required=True)
    editor.add_argument('--right', required=True)
    args = parser.parse_args(argv)
    if args.command == 'init':
        initialize_local_state(args.db, sample=args.sample)
        return 0
    if args.command == 'demo':
        _demo()
        return 0
    if not args.key or not args.key.isascii() or any(not 33 <= ord(char) <= 126 for char in args.key):
        parser.error('--key 须为非空的可见 ASCII 文本')
    address = ('127.0.0.1', args.port)
    server = (build_desk_server(args.db, args.seat, args.key, address) if args.command == 'desk' else
              build_editor_server(args.db, args.left, args.right, args.key, address))
    with server:
        print(f'READY http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
