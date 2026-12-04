import unittest
from concurrent.futures import ThreadPoolExecutor
from itertools import product

from tests.http_fixture import EffectTiming, Museum, PAIRS, attribute, topics


class ChangeTests(unittest.TestCase):
    def test_nonempty_bridge(self):
        left, right = EffectTiming(), EffectTiming()
        museum = Museum(self, left, right)
        museum.prepare()
        prefixes = []

        def observe(request, effect):
            if request['order'].startswith('change-') and effect.applied:
                prefixes.append(tuple(topics(museum.menu(seat)) for seat in ('L', 'R')))

        left.observer = right.observer = observe
        code, completed = museum.change()
        self.assertEqual(code, 200)
        self.assertEqual(attribute(completed, 'status'), 'effective')
        self.assertGreaterEqual(len(prefixes), 3)
        self.assertEqual(prefixes[-1], (('A', 'C'), ('X', 'Z')))
        for first, second in prefixes:
            self.assertIn('A', first)
            self.assertIn('X', second)
            self.assertTrue(all(f'{a}/{b}' in PAIRS for a, b in product(first, second)), (first, second))

    def test_before_apply(self):
        timing = EffectTiming(pause=True)
        museum = Museum(self, left_timing=timing)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        self.assertEqual(topics(old_left), ('A', 'B'))
        self.assertEqual(topics(old_right), ('X', 'Y'))
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(museum.change)
            try:
                self.assertTrue(timing.wait_for_arrivals(1), '甲席未抵达实际收回前的暂停点')
                code, pending = museum.status(1)
                self.assertEqual(code, 202)
                order = attribute(pending, 'order')
                continuation = workers.submit(museum.resume, order)
                self.assertTrue(timing.wait_for_arrivals(2), '原号续办未到同一待办步骤')
                self.assertEqual(topics(museum.menu('L')), ('A', 'B'))
                self.assertNotIn('Z', topics(museum.menu('R')), 'V3_BEFORE_APPLY_Z: B 尚能兑现时乙已提供 Z')
                self.assertIn('X', topics(museum.menu('R')))
                self.assertIsNone(museum.link.read_effect('L', 'prisms', 'change-' + order, 1))
                self.assertIn(attribute(museum.status(order)[1], 'status'), ('pending', 'working'))
            finally:
                timing.release.set()
            self.assertEqual(first.result(timeout=15)[0], 200)
            self.assertEqual(continuation.result(timeout=15)[0], 200)
        self.assertEqual(topics(museum.menu('L')), ('A', 'C'))
        self.assertEqual(topics(museum.menu('R')), ('X', 'Z'))
        self.assertEqual(museum.choose('L', 'B', old_left)[0], 409, 'V3_OLD_PAGE_B: 旧页已撤 B 仍可首次领取')
        left_code, left = museum.choose('L', 'A', old_left)
        right_code, right = museum.choose('R', 'X', old_right)
        self.assertEqual((left_code, right_code), (200, 200))
        self.assertEqual(topics(museum.seal(attribute(left, 'choice'), attribute(right, 'choice'))[1]), ('A', 'X'))

    def test_withdrawn_options_from_original_pages(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        self.assertEqual(museum.change()[0], 200)
        for seat, topic, page in (('L', 'B', old_left), ('R', 'Y', old_right)):
            code, rejected = museum.choose(seat, topic, page)
            self.assertEqual(code, 409, f'V3_OLD_PAGE_WITHDRAWN: 原页已撤 {topic} 仍可首次领取')
            self.assertIn('撤下', rejected)
            self.assertNotIn('data-choice=', rejected)
            self.assertIsNone(museum.link.read_state(seat, 'prisms').choice)
        code, new = museum.choose('R', 'Z', museum.menu('R'))
        self.assertEqual(code, 200)
        self.assertEqual(museum.seal('L-1', attribute(new, 'choice'))[0], 409)

    def test_kept_options_from_original_pages_reach_brief(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        self.assertEqual(museum.change()[0], 200)
        left_code, left = museum.choose('L', 'A', old_left)
        right_code, right = museum.choose('R', 'X', old_right)
        self.assertEqual((left_code, right_code), (200, 200))
        number_l, number_r = attribute(left, 'choice'), attribute(right, 'choice')
        code, brief = museum.seal(number_l, number_r)
        self.assertEqual(code, 200)
        self.assertEqual(topics(brief), ('A', 'X'))
        self.assertIn(f'data-choice="{number_l}"', brief)
        self.assertIn(f'data-choice="{number_r}"', brief)

    def test_no_safe_path(self):
        museum = Museum(self)
        museum.prepare('separate', 'A', 'X')
        code, conflict = museum.change('separate', {'left': 'C', 'right': 'Z'})
        self.assertEqual(code, 409)
        self.assertEqual(attribute(conflict, 'status'), 'conflict')
        self.assertIn('没有安全的逐席换法', conflict)
        for seat, code_name in (('L', 'A'), ('R', 'X')):
            self.assertEqual(topics(museum.menu(seat, 'separate')), (code_name,))
            self.assertEqual(museum.link.read_state(seat, 'separate').revision, 1)
            self.assertEqual(museum.choose(seat, code_name, museum.menu(seat, 'separate'), 'separate')[0], 200)

    def test_lost_reply_keeps_unconfirmed_order(self):
        museum = Museum(self, left_timing=EffectTiming(lose=True))
        museum.prepare()
        before = museum.link.read_state('L', 'prisms')
        code, after = museum.change()
        self.assertEqual(code, 202, 'V5_LOST_REPLY_STATUS: 失答后馆务提前显示完成')
        self.assertEqual(attribute(after, 'status'), 'pending')
        number = attribute(after, 'order')
        local = museum.link.read_state('L', 'prisms')
        effect = museum.link.read_effect('L', 'prisms', 'change-' + number, 1)
        self.assertTrue(effect['applied'])
        self.assertEqual(local.revision, before.revision + 1)
        self.assertEqual(tuple(effect['options']), local.options)
        self.assertEqual(topics(museum.menu('L')), ('A',))
        self.assertEqual(topics(museum.menu('R')), ('X', 'Y'))
        self.assertEqual(museum.status(number)[0], 202)
        self.assertEqual(topics(museum.menu('R')), ('X', 'Y'))
        self.assertIsNone(local.choice)
        self.assertEqual(museum.resume(number)[0], 200)

    def test_unknown_order(self):
        museum = Museum(self)
        self.assertEqual(museum.status(770)[0], 404)
        self.assertEqual(museum.resume(770)[0], 404)
        museum.prepare()
        code, done = museum.change()
        self.assertEqual(code, 200)
        self.assertEqual(museum.status(attribute(done, 'order'), 'separate')[0], 404)

    def test_first_receipt_blocks_target_after_offline_choice(self):
        museum = Museum(self)
        museum.prepare()
        old_left, old_right = museum.menu('L'), museum.menu('R')
        museum.stop_editor()
        code, first = museum.choose('L', 'B', old_left)
        self.assertEqual(code, 200)
        number = attribute(first, 'choice')
        self.assertEqual(museum.choose('L', 'B', old_left), (200, first))
        self.assertEqual(museum.choose('L', 'A', old_left)[0], 409)
        self.assertEqual(museum.receipt('L', number)[0], 200)
        museum.start_editor()
        code, conflict = museum.change()
        self.assertEqual(code, 409)
        self.assertEqual(attribute(conflict, 'status'), 'conflict')
        self.assertIn('排除本席已选原题', conflict)
        self.assertEqual(museum.receipt('L', number), (200, first))
        self.assertEqual(topics(museum.menu('R')), ('X', 'Y'))
        code, other = museum.choose('R', 'X', old_right)
        self.assertEqual(code, 200)
        code, combined = museum.seal(number, attribute(other, 'choice'))
        self.assertEqual(code, 200)
        self.assertEqual(topics(combined), ('B', 'X'))
        self.assertIn(f'data-choice="{number}"', combined)

    def test_choice_races_with_pending_withdrawal(self):
        timing = EffectTiming(pause=True)
        museum = Museum(self, left_timing=timing)
        museum.prepare()
        old_left = museum.menu('L')
        with ThreadPoolExecutor(max_workers=1) as workers:
            future = workers.submit(museum.change)
            try:
                self.assertTrue(timing.wait_for_arrivals(1))
                code, picked = museum.choose('L', 'B', old_left)
                self.assertEqual(code, 200)
                number = attribute(picked, 'choice')
            finally:
                timing.release.set()
            code, result = future.result(timeout=15)
        self.assertEqual(code, 409)
        self.assertEqual(attribute(result, 'status'), 'conflict')
        self.assertEqual(museum.link.read_state('L', 'prisms').choice['number'], number)
        self.assertNotIn('Z', topics(museum.menu('R')))
