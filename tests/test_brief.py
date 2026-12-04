import unittest

from catalog.lesson import LessonStore
from editor.server import DEFAULT_SAMPLE, initialize_local_state
from tests.http_fixture import Museum, attribute, sample, topics


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.museum = Museum(self)
        self.review = self.museum.prepare()

    def test_only_one_actual_choice(self):
        code, picked = self.museum.choose('L', 'A', self.museum.menu('L'))
        self.assertEqual(code, 200)
        number = attribute(picked, 'choice')
        code, error = self.museum.seal(number, 'R-1')
        self.assertEqual(code, 409)
        self.assertIn('缺少本课两席的实际选题', error)
        self.assertNotIn('data-brief=', error)
        self.assertEqual(self.museum.staff('/brief/read', query={'number': 1})[0], 404)
        self.assertEqual(self.museum.receipt('L', number), (200, picked))

    def test_frozen_source_and_retrieve_sealed_brief(self):
        old_left, old_right = self.museum.menu('L'), self.museum.menu('R')
        revision_l = next(draft.revision for draft in LessonStore(self.museum.db).review('prisms', int(self.review)).revisions
                          if draft.seat == 'L' and draft.topic == 'A')
        code_l, left = self.museum.choose('L', 'A', old_left)
        code_r, right = self.museum.choose('R', 'X', old_right)
        self.assertEqual((code_l, code_r), (200, 200))
        number_l, number_r = attribute(left, 'choice'), attribute(right, 'choice')
        code, sealed = self.museum.seal(number_l, number_r)
        self.assertEqual(code, 200)
        number = attribute(sealed, 'brief')
        self.assertEqual(topics(sealed), ('A', 'X'))
        self.assertIn(f'data-revision="{revision_l}"', sealed)
        self.assertLess(sealed.index('展示白光入口'), sealed.index('说明折射率差异'))
        self.assertLess(sealed.index('先看光带边缘'), sealed.index('再比较光带中央'))
        data = sample()
        data['drafts'] = [dict(data['drafts'][0], title='馆内新题名', cues=['更新后的原理提示'])]
        code, changed = self.museum.review(data=data)
        self.assertEqual(code, 200)
        changed_number = self.museum.freeze(changed)
        self.assertNotEqual(changed_number, self.review)
        current = LessonStore(self.museum.db).review('prisms', int(changed_number))
        self.assertTrue(any(draft.topic == 'A' and draft.title == '馆内新题名' and draft.revision != revision_l
                            for draft in current.revisions))
        initialize_local_state(self.museum.db, sample=DEFAULT_SAMPLE)
        self.museum.stop_editor()
        self.museum.start_editor()
        code, retrieved = self.museum.staff('/brief/read', query={'number': number})
        self.assertEqual((code, retrieved), (200, sealed))
        self.assertNotIn('更新后的原理提示', retrieved)
        self.assertEqual(self.museum.seal(number_l, number_r), (200, sealed))

    def test_pair_guard_on_actual_incompatible_evidence(self):
        # Exercise the archive against two real locally accepted receipts whose
        # menu provenance bypasses publication in this isolated boundary test.
        code, left = self.museum.choose('L', 'B', self.museum.menu('L'))
        self.assertEqual(code, 200)
        review = LessonStore(self.museum.db).review('prisms', int(self.review))
        ref = review.menu_refs('R', ['Z'])[0]
        current = self.museum.link.read_state('R', 'prisms')
        applied = self.museum.link.apply_menu('R', 'prisms', 'archive-input-check', 1, current.revision,
                                             review.cards('R', [ref]))
        self.assertTrue(applied['applied'])
        code, right = self.museum.choose('R', 'Z', self.museum.menu('R'))
        self.assertEqual(code, 200)
        number_l, number_r = attribute(left, 'choice'), attribute(right, 'choice')
        self.assertEqual(self.museum.receipt('L', number_l)[0], 200)
        self.assertEqual(self.museum.receipt('R', number_r)[0], 200)
        code, rejected = self.museum.seal(number_l, number_r)
        self.assertEqual(code, 409)
        self.assertIn('未通过冻结配对校对', rejected)
        self.assertNotIn('data-brief=', rejected)
        self.assertEqual(self.museum.staff('/brief/read', query={'number': 1})[0], 404)
