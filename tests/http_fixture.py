import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Condition, Event, Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from editor.server import DEFAULT_SAMPLE, build_desk_server, build_editor_server, initialize_local_state
from publication.desk_link import DeskLink


PAIRS = ('A/X', 'A/Y', 'A/Z', 'B/X', 'B/Y', 'C/X', 'C/Z')
KEY = 'museum-test-local'
TARGET = {'left': 'A,C', 'right': 'X,Z'}


def attribute(page, name):
    match = re.search(r'data-' + name + r'="([^"]+)"', page)
    if match is None:
        raise AssertionError(f'页面缺少 data-{name}: {page}')
    return match[1]


def topics(page):
    return tuple(re.findall(r'data-topic="([^"]+)"', page))


def pair_codes(page):
    return tuple(re.findall(r'data-pair="([^"]+)"', page))


def sample(lesson='prisms'):
    return next(row for row in json.loads(DEFAULT_SAMPLE.read_text(encoding='utf-8')) if row['lesson'] == lesson)


class LiveServer:
    def __init__(self, server):
        self.server = server
        self.url = f'http://127.0.0.1:{server.server_port}'
        self.thread = Thread(target=server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.thread.join(5)
        self.server.server_close()
        if self.thread.is_alive():
            raise AssertionError('本地 HTTP 服务未退出')


class EffectTiming:
    def __init__(self, pause=False, lose=False):
        self.pause = pause
        self.lose = lose
        self.release = Event()
        self.changed = Condition()
        self.arrivals = 0
        self.observer = None

    @staticmethod
    def first_step(request):
        return request['lesson'] == 'prisms' and request['order'].startswith('change-') and request['step'] == 1

    def wait_for_arrivals(self, count):
        with self.changed:
            return self.changed.wait_for(lambda: self.arrivals >= count, timeout=5)

    def before(self, request):
        if self.pause and self.first_step(request):
            with self.changed:
                self.arrivals += 1
                self.changed.notify_all()
            if not self.release.wait(15):
                raise RuntimeError('测试未释放实效时点')

    def after(self, request, effect):
        if self.observer is not None:
            self.observer(request, effect)
        with self.changed:
            if self.lose and self.first_step(request) and effect.applied:
                self.lose = False
                return True
        return False


class Museum:
    def __init__(self, test, left_timing=None, right_timing=None, start_editor=True):
        temporary = TemporaryDirectory(prefix='museum-regression-')
        test.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.db = self.root / 'editor.sqlite3'
        initialize_local_state(self.db, sample=DEFAULT_SAMPLE)
        self.desks = {}
        for seat, timing in (('L', left_timing), ('R', right_timing)):
            server = LiveServer(build_desk_server(self.root / (seat + '.sqlite3'), seat, KEY, timing=timing))
            test.addCleanup(server.close)
            self.desks[seat] = server.url
        self.link = DeskLink(self.desks['L'], self.desks['R'], KEY)
        self.live_editor = None
        self.editor = None
        test.addCleanup(self.stop_editor)
        if start_editor:
            self.start_editor()

    def start_editor(self):
        self.live_editor = LiveServer(build_editor_server(self.db, self.desks['L'], self.desks['R'], KEY))
        self.editor = self.live_editor.url

    def stop_editor(self):
        if self.live_editor is not None:
            self.live_editor.close()
            self.live_editor = None
        self.editor = None

    @staticmethod
    def request(base, route, query=None, form=None):
        if query is not None:
            route += '?' + urlencode(query)
        data = None if form is None else urlencode(form).encode()
        request = Request(base + route, data=data)
        opener = build_opener(ProxyHandler({}))
        try:
            response = opener.open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            return response.code, response.read().decode('utf-8')

    def staff(self, route, query=None, form=None):
        return self.request(self.editor, route, query, form)

    def menu(self, seat, lesson='prisms'):
        return self.request(self.desks[seat], '/menu', query={'lesson': lesson})[1]

    def review(self, lesson='prisms', data=None):
        form = {'lesson': lesson}
        if data is not None:
            form['data'] = json.dumps(data, ensure_ascii=False)
        return self.staff('/review', form=form)

    def freeze(self, preview, lesson='prisms'):
        code, page = self.staff('/review/confirm', form={'lesson': lesson, 'preview': attribute(preview, 'preview')})
        if code != 200:
            raise AssertionError(page)
        return attribute(page, 'review')

    def issue(self, review, left='A,B', right='X,Y', lesson='prisms'):
        return self.staff('/issue', form={'lesson': lesson, 'review': review, 'left': left, 'right': right})

    def prepare(self, lesson='prisms', left='A,B', right='X,Y'):
        code, preview = self.review(lesson)
        if code != 200:
            raise AssertionError(preview)
        review = self.freeze(preview, lesson)
        code, page = self.issue(review, left, right, lesson)
        if code != 200:
            raise AssertionError(page)
        return review

    def choose(self, seat, topic, page, lesson='prisms'):
        match = re.search(r'name="ref" value="(\d+)" data-topic="' + re.escape(topic) + '"', page)
        if match is None:
            raise AssertionError(f'原页未列出 {topic}')
        return self.request(self.desks[seat], '/choose', form={
            'lesson': lesson, 'form': attribute(page, 'form'), 'ref': match[1]})

    def receipt(self, seat, number, lesson='prisms'):
        return self.request(self.desks[seat], '/receipt', query={'lesson': lesson, 'number': number})

    def change(self, lesson='prisms', targets=None):
        return self.staff('/change', form={'lesson': lesson, **(TARGET if targets is None else targets)})

    def status(self, number, lesson='prisms'):
        return self.staff('/change/status', query={'lesson': lesson, 'number': number})

    def resume(self, number, lesson='prisms'):
        return self.staff('/change/resume', form={'lesson': lesson, 'number': number})

    def seal(self, left, right, lesson='prisms'):
        return self.staff('/brief', form={'lesson': lesson, 'left': left, 'right': right})

    def retire(self, choice, request, lesson='prisms'):
        return self.staff('/retire', form={'lesson': lesson, 'choice': choice, 'request': request})

    def retire_status(self, request, lesson='prisms'):
        return self.staff('/retire/status', query={'lesson': lesson, 'request': request})
