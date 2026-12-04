import queue
import subprocess
import sys
import unittest
from pathlib import Path
from threading import Thread

from tests.http_fixture import KEY, EffectTiming, Museum, attribute, topics


class EditorProcess:
    def __init__(self, test, museum):
        root = Path(__file__).resolve().parents[1]
        argv = [sys.executable, '-B', '-m', 'editor.server', 'editor', '--db', str(museum.db),
                '--port', '0', '--key', KEY, '--left', museum.desks['L'], '--right', museum.desks['R']]
        self.process = subprocess.Popen(argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, encoding='utf-8')
        test.addCleanup(self.close)
        ready = queue.Queue()

        def read_ready():
            for line in self.process.stdout:
                if line.startswith('READY '):
                    ready.put(line.strip().split(' ', 1)[1])
                    return
            ready.put(None)

        self.reader = Thread(target=read_ready, daemon=True)
        self.reader.start()
        try:
            self.url = ready.get(timeout=10)
        except queue.Empty as error:
            raise AssertionError('馆务子进程未就绪') from error
        if self.url is None:
            raise AssertionError('馆务子进程就绪前退出')

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        self.reader.join(timeout=5)
        self.process.stdout.close()


class RestartTests(unittest.TestCase):
    def test_resume_original_order_in_new_process(self):
        museum = Museum(self, left_timing=EffectTiming(lose=True), start_editor=False)
        initial = EditorProcess(self, museum)
        museum.editor = initial.url
        museum.prepare()
        original_pages = [museum.menu(seat) for seat in ('L', 'R')]
        code, pending = museum.change()
        self.assertEqual(code, 202)
        self.assertEqual(attribute(pending, 'status'), 'pending')
        number = attribute(pending, 'order')
        old_effect = museum.link.read_effect('L', 'prisms', 'change-' + number, 1)
        self.assertTrue(old_effect['applied'])
        self.assertEqual(topics(museum.menu('L')), ('A',))
        self.assertEqual(topics(museum.menu('R')), ('X', 'Y'))
        initial.close()
        self.assertIsNotNone(initial.process.poll())
        reopened = EditorProcess(self, museum)
        self.assertNotEqual(reopened.process.pid, initial.process.pid)
        museum.editor = reopened.url
        code, recovered = museum.status(number)
        self.assertEqual(code, 202)
        self.assertEqual(attribute(recovered, 'order'), number)
        self.assertIn('实际菜单 A', recovered)
        self.assertEqual(topics(museum.menu('R')), ('X', 'Y'))
        code, completed = museum.resume(number)
        self.assertEqual(code, 200)
        self.assertEqual(attribute(completed, 'order'), number)
        self.assertEqual(attribute(completed, 'status'), 'effective')
        self.assertEqual(topics(museum.menu('L')), ('A', 'C'))
        self.assertEqual(topics(museum.menu('R')), ('X', 'Z'))
        self.assertEqual(museum.link.read_effect('L', 'prisms', 'change-' + number, 1), old_effect)
        revisions = {seat: museum.link.read_state(seat, 'prisms').revision for seat in ('L', 'R')}
        self.assertEqual(museum.resume(number), (200, completed))
        self.assertEqual({seat: museum.link.read_state(seat, 'prisms').revision for seat in revisions}, revisions)
        for seat, topic, page in zip(('L', 'R'), ('A', 'X'), original_pages):
            self.assertIsNone(museum.link.read_state(seat, 'prisms').choice)
            code, picked = museum.choose(seat, topic, page)
            self.assertEqual(code, 200)
            self.assertEqual(museum.choose(seat, topic, page), (200, picked))

        form = {'lesson': 'prisms', 'number': number, 'left': 'A', 'right': 'X'}
        self.assertEqual(museum.staff('/change', form=form)[0], 400)
