import unittest
from concurrent.futures import ThreadPoolExecutor

from tests.http_fixture import EffectTiming, Museum, attribute, topics


def opened_topics(page):
    marker = '本次重新开放的题：'
    return page.split(marker, 1)[1].split('</p>', 1)[0]


class RetireTests(unittest.TestCase):
    def test_opens_per_right_seat_reality(self):
        museum = Museum(self)
        museum.prepare()
        old_left = museum.menu('L')
        code, picked = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        number = attribute(picked, 'choice')
        self.assertEqual(museum.change(targets={'left': 'A,B,C', 'right': 'X,Z'})[0], 200)
        code, page = museum.retire(number, 'r1')
        self.assertEqual(code, 200)
        self.assertEqual(attribute(page, 'status'), 'retired')
        # B is excluded against Z, so only A/C survive the frozen menu A,B,C.
        self.assertEqual(opened_topics(page), 'A、C')
        self.assertEqual(museum.link.read_state('L', 'prisms').options, (1, 3))
        self.assertEqual(topics(museum.menu('R')), ('X', 'Z'))

    def test_chosen_right_seat_limits_to_exact_ref(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        code, right = museum.choose('R', 'X', old_right)
        self.assertEqual(code, 200)
        right_number = attribute(right, 'choice')
        museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        code, page = museum.retire(attribute(left, 'choice'), 'r1')
        self.assertEqual(code, 200)
        self.assertEqual(attribute(page, 'status'), 'retired')
        # Z would be incompatible with B and C/Y exclusion does not apply to X; only A/C remain because
        # the frozen menu is A,C and X allows both.
        self.assertEqual(opened_topics(page), 'A、C')
        code, new = museum.choose('L', 'C', museum.menu('L'))
        self.assertEqual(code, 200)
        self.assertEqual(museum.seal(attribute(left, 'choice'), right_number)[0], 409)
        code, brief = museum.seal(attribute(new, 'choice'), right_number)
        self.assertEqual(code, 200)
        self.assertEqual(topics(brief), ('C', 'X'))

    def test_selected_right_seat_opens_all_compatible(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        code, right = museum.choose('R', 'X', old_right)
        self.assertEqual(code, 200)
        self.assertEqual(museum.change(targets={'left': 'A,B,C', 'right': 'X,Z'})[0], 200)
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        code, page = museum.retire(attribute(left, 'choice'), 'r1')
        self.assertEqual(code, 200)
        # Because the right seat really holds X, every left topic pairs with X: A, B, C.
        self.assertEqual(opened_topics(page), 'A、B、C')
        self.assertEqual(topics(museum.menu('L')), ('A', 'B', 'C'))

    def test_no_alternative_keeps_original_and_allows_seal(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        self.assertEqual(museum.change(targets={'left': 'A', 'right': 'X'})[0], 200)
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        code, conflict = museum.retire(attribute(left, 'choice'), 'r1')
        self.assertEqual(code, 409)
        self.assertEqual(attribute(conflict, 'status'), 'conflict')
        self.assertIn('没有可改选', conflict)
        self.assertEqual(museum.link.read_state('L', 'prisms').options, (1,))
        self.assertEqual(museum.receipt('L', attribute(left, 'choice'))[0], 200)
        code, right = museum.choose('R', 'X', old_right)
        self.assertEqual(code, 200)
        self.assertEqual(museum.seal(attribute(left, 'choice'), attribute(right, 'choice'))[0], 200)

    def test_old_page_cannot_rechoose_after_retirement(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
        self.assertEqual(museum.retire(attribute(left, 'choice'), 'r1')[0], 200)
        self.assertEqual(museum.choose('L', 'A', old_left)[0], 409)
        code, new = museum.choose('L', 'C', museum.menu('L'))
        self.assertEqual(code, 200)
        code, receipt = museum.receipt('L', attribute(left, 'choice'))
        self.assertEqual(code, 200)
        self.assertIn('data-status="retired"', receipt)
        self.assertIn('已退', receipt)
        self.assertEqual(museum.choose('R', 'X', old_right)[0], 200)

    def test_one_successful_retirement_per_lesson(self):
        museum = Museum(self)
        museum.prepare()
        old_left = museum.menu('L')
        code, left = museum.choose('L', 'A', old_left)
        museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
        self.assertEqual(museum.retire(attribute(left, 'choice'), 'r1')[0], 200)
        code, new = museum.choose('L', 'C', museum.menu('L'))
        self.assertEqual(code, 200)
        code, conflict = museum.retire(attribute(new, 'choice'), 'r2')
        self.assertEqual(code, 409)
        self.assertIn('已经成功退号一次', conflict)

    def test_same_request_same_or_changed_choice(self):
        museum = Museum(self)
        museum.prepare()
        old_left = museum.menu('L')
        code, left = museum.choose('L', 'A', old_left)
        museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
        code, first = museum.retire(attribute(left, 'choice'), 'r1')
        self.assertEqual(code, 200)
        self.assertEqual(museum.retire(attribute(left, 'choice'), 'r1'), (200, first))
        code, changed = museum.retire('L-2', 'r1')
        self.assertEqual(code, 409)
        self.assertIn('不可改换原选题号', changed)
        # A new request cannot start because the lesson already retired successfully.
        code, other = museum.retire('L-2', 'r2')
        self.assertEqual(code, 409)
        self.assertIn('已经成功退号一次', other)

    def test_format_and_unknown_references(self):
        museum = Museum(self)
        museum.prepare()
        self.assertEqual(museum.retire('bad', 'r1')[0], 400)
        self.assertEqual(museum.retire('L-1', 'bad id')[0], 400)
        self.assertEqual(museum.retire('L-1', 'r1', 'unknown')[0], 404)
        self.assertEqual(museum.retire('R-1', 'r2')[0], 400)
        self.assertEqual(museum.retire('L-99', 'r3')[0], 404)
        self.assertEqual(museum.retire_status('r9')[0], 404)

    def test_change_pending_blocks_retirement(self):
        timing = EffectTiming(pause=True)
        museum = Museum(self, left_timing=timing)
        museum.prepare()
        old_left = museum.menu('L')
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(museum.change)
            try:
                self.assertTrue(timing.wait_for_arrivals(1))
                code, blocked = museum.retire(attribute(left, 'choice'), 'r1')
            finally:
                timing.release.set()
            self.assertEqual(code, 409)
            self.assertIn('改版正在办理', blocked)
            self.assertEqual(future.result(timeout=15)[0], 200)
        self.assertEqual(museum.retire(attribute(left, 'choice'), 'r2')[0], 200)

    def test_retirement_pending_blocks_change(self):
        timing = EffectTiming(pause=True)

        def retire_step(request):
            return request['lesson'] == 'prisms' and request['order'].startswith('retire-') and request['step'] == 1
        timing.first_step = staticmethod(retire_step)
        museum = Museum(self, left_timing=timing)
        museum.prepare()
        old_left = museum.menu('L')
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(museum.retire, attribute(left, 'choice'), 'r1')
            try:
                self.assertTrue(timing.wait_for_arrivals(1))
                code, blocked = museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
            finally:
                timing.release.set()
            self.assertEqual(code, 409)
            self.assertIn('退号待核', blocked)
            self.assertEqual(attribute(future.result(timeout=15)[1], 'status'), 'retired')

    def test_lost_reply_reopens_to_decision(self):
        timing = EffectTiming(lose=True)
        timing.first_step = staticmethod(
            lambda request: request['lesson'] == 'prisms' and request['order'].startswith('retire-')
            and request['step'] == 1)
        museum = Museum(self, left_timing=timing)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
        number = attribute(left, 'choice')
        code, pending = museum.retire(number, 'r1')
        self.assertEqual(code, 202)
        self.assertEqual(attribute(pending, 'status'), 'pending')
        self.assertEqual(topics(museum.menu('L')), ('A', 'C'))
        self.assertEqual(museum.receipt('L', number)[0], 200)
        code, checked = museum.retire_status('r1')
        self.assertEqual(code, 200)
        self.assertEqual(attribute(checked, 'status'), 'retired')
        code, resumed = museum.retire(number, 'r1')
        self.assertEqual(code, 200)
        self.assertEqual(resumed, checked)
        self.assertIn('已退', museum.receipt('L', number)[1])
        code, right = museum.choose('R', 'X', old_right)
        self.assertEqual(code, 200)
        self.assertEqual(museum.seal(number, attribute(right, 'choice'))[0], 409)

    def test_sealed_brief_blocks_retirement(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        code, left = museum.choose('L', 'A', old_left)
        code, right = museum.choose('R', 'X', old_right)
        self.assertEqual((code, left), (200, left))
        code, brief = museum.seal(attribute(left, 'choice'), attribute(right, 'choice'))
        self.assertEqual(code, 200)
        code, conflict = museum.retire(attribute(left, 'choice'), 'r1')
        self.assertEqual(code, 409)
        self.assertIn('已经签存', conflict)
        self.assertEqual(museum.staff('/brief/read', query={'number': attribute(brief, 'brief')})[0], 200)
        self.assertEqual(museum.seal(attribute(left, 'choice'), attribute(right, 'choice')), (200, brief))

    def test_pending_retirement_blocks_seal(self):
        timing = EffectTiming(lose=True)
        timing.first_step = staticmethod(
            lambda request: request['lesson'] == 'prisms' and request['order'].startswith('retire-')
            and request['step'] == 1)
        museum = Museum(self, left_timing=timing)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        code, left = museum.choose('L', 'A', old_left)
        code, right = museum.choose('R', 'X', old_right)
        self.assertEqual((code, left), (200, left))
        museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
        number = attribute(left, 'choice')
        self.assertEqual(museum.retire(number, 'r1')[0], 202)
        code, rejected = museum.seal(number, attribute(right, 'choice'))
        self.assertEqual(code, 409)
        self.assertIn('退号', rejected)



    def test_concurrent_requests_retire_at_most_once(self):
        museum = Museum(self)
        museum.prepare()
        old_left = museum.menu('L')
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        number = attribute(left, 'choice')
        self.assertEqual(museum.change(targets={'left': 'A,C', 'right': 'X,Z'})[0], 200)
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = [workers.submit(museum.retire, number, request) for request in ('r1', 'r2')]
            codes = [future.result(timeout=20)[0] for future in results]
        self.assertEqual(sorted(codes), [200, 409])
        self.assertEqual(museum.link.read_state('L', 'prisms').options, (1, 3))
        outcomes = [museum.retire_status(request) for request in ('r1', 'r2')]
        winners = [page for code, page in outcomes
                   if code == 200 and attribute(page, 'status') == 'retired']
        self.assertEqual(len(winners), 1)
        # The losing request either was never registered (404) or is stored as a conflict.
        self.assertTrue(all(code == 404 or attribute(page, 'status') == 'conflict'
                            for code, page in outcomes if code != 200))


class RetireRestartTests(unittest.TestCase):
    def test_reopen_by_request_number(self):
        from tests.test_restart import EditorProcess
        timing = EffectTiming(lose=True)
        timing.first_step = staticmethod(
            lambda request: request['lesson'] == 'prisms' and request['order'].startswith('retire-')
            and request['step'] == 1)
        museum = Museum(self, left_timing=timing, start_editor=False)
        process = EditorProcess(self, museum)
        museum.editor = process.url
        museum.prepare()
        old_left = museum.menu('L')
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        museum.change(targets={'left': 'A,C', 'right': 'X,Z'})
        number = attribute(left, 'choice')
        code, pending = museum.retire(number, 'r1')
        self.assertEqual(code, 202)
        self.assertEqual(attribute(pending, 'status'), 'pending')
        process.close()
        reopened = EditorProcess(self, museum)
        self.assertNotEqual(reopened.process.pid, process.process.pid)
        museum.editor = reopened.url
        code, checked = museum.retire_status('r1')
        self.assertEqual(code, 200)
        self.assertEqual(attribute(checked, 'status'), 'retired')
        self.assertEqual(museum.retire(number, 'r1'), (200, checked))
        self.assertIn('已退', museum.receipt('L', number)[1])
        self.assertEqual(topics(museum.menu('L')), ('A', 'C'))

    def test_old_form_rejects_even_after_reselecting_same_topic(self):
        museum = Museum(self)
        museum.prepare()
        old_left = museum.menu('L')
        code, left = museum.choose('L', 'A', old_left)
        self.assertEqual(code, 200)
        number = attribute(left, 'choice')
        self.assertEqual(museum.change(targets={'left': 'A,C', 'right': 'X,Z'})[0], 200)
        self.assertEqual(museum.retire(number, 'r1')[0], 200)
        code, reselected = museum.choose('L', 'A', museum.menu('L'))
        self.assertEqual(code, 200)
        self.assertNotEqual(attribute(reselected, 'choice'), number)
        self.assertEqual(museum.choose('L', 'A', old_left)[0], 409)
