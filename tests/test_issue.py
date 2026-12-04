import unittest

from editor.server import DEFAULT_SAMPLE, initialize_local_state
from tests.http_fixture import PAIRS, Museum, attribute, pair_codes, sample, topics


class IssueTests(unittest.TestCase):
    def setUp(self):
        self.museum = Museum(self)

    def test_coverage_and_initial_pages(self):
        code, preview = self.museum.review()
        self.assertEqual(code, 200)
        self.assertEqual(pair_codes(preview), PAIRS)
        self.assertIn('A/X', pair_codes(preview))
        self.assertFalse(any(pair.startswith('D/') for pair in pair_codes(preview)))
        review = self.museum.freeze(preview)
        self.assertEqual(self.museum.staff('/issue', query={'lesson': 'prisms', 'review': review})[0], 200)
        code, issued = self.museum.issue(review)
        self.assertEqual(code, 200)
        self.assertTrue(attribute(issued, 'issue').isdigit())
        self.assertEqual(topics(self.museum.menu('L')), ('A', 'B'))
        self.assertEqual(topics(self.museum.menu('R')), ('X', 'Y'))

    def test_reverse_mutex_input(self):
        code, original = self.museum.review()
        self.assertEqual(code, 200)
        data = sample()
        data['drafts'] = []
        data['exclusions'] = [['B', 'Z'], ['Y', 'C']]
        code, reversed_input = self.museum.review(data=data)
        self.assertEqual(code, 200)
        self.assertEqual(pair_codes(reversed_input), PAIRS)
        self.assertEqual(pair_codes(original), pair_codes(reversed_input))
        self.assertNotIn('B/Z', pair_codes(reversed_input))

    def test_invalid_references_and_empty_review(self):
        code, original = self.museum.review()
        self.assertEqual(code, 200)
        frozen = self.museum.freeze(original)
        unknown = sample()
        unknown['drafts'][0]['topics'] = ['未知主题']
        self.assertEqual(self.museum.review(data=unknown)[0], 400)
        unknown = sample()
        unknown['exclusions'] = [['不存在', 'X']]
        self.assertEqual(self.museum.review(data=unknown)[0], 400)
        self.assertEqual(self.museum.review('unknown')[0], 404)
        invalid = sample()
        invalid['required'] = ['未知必讲主题']
        self.assertEqual(self.museum.review(data=invalid)[0], 400)
        code, original_reread = self.museum.staff('/review', query={'lesson': 'prisms', 'preview': attribute(original, 'preview')})
        self.assertEqual(code, 200)
        self.assertEqual(pair_codes(original_reread), PAIRS)
        frozen_page = self.museum.staff('/issue', query={'lesson': 'prisms', 'review': frozen})[1]
        self.assertIn('A/X', frozen_page)
        data = sample()
        data['drafts'] = []
        data['required'] = ['原理', '观察', '延伸']
        code, empty = self.museum.review(data=data)
        self.assertEqual(code, 200)
        self.assertEqual(pair_codes(empty), ())
        self.assertEqual(attribute(empty, 'status'), 'empty')
        code, reread = self.museum.staff('/review', query={'lesson': 'prisms', 'preview': attribute(empty, 'preview')})
        self.assertEqual(code, 200)
        self.assertEqual(empty, reread)
        review = self.museum.freeze(empty)
        self.assertEqual(self.museum.issue(review, 'A', 'X')[0], 400)

    def test_seed_repeat_preserves_edits_and_records(self):
        review = self.museum.prepare()
        code, picked = self.museum.choose('L', 'A', self.museum.menu('L'))
        self.assertEqual(code, 200)
        receipt = attribute(picked, 'choice')
        data = sample()
        data['drafts'] = [dict(data['drafts'][0], title='馆员新版白光题')]
        code, preview = self.museum.review(data=data)
        self.assertEqual(code, 200)
        changed_review = self.museum.freeze(preview)
        initialize_local_state(self.museum.db, sample=DEFAULT_SAMPLE)
        self.museum.stop_editor()
        self.museum.start_editor()
        code, repeated = self.museum.review()
        self.assertEqual(code, 200)
        self.assertEqual(pair_codes(repeated), PAIRS)
        self.assertEqual(repeated.split('<ol>')[1].split('</ol>')[0], preview.split('<ol>')[1].split('</ol>')[0])
        self.assertNotEqual(original_page := self.museum.staff('/issue', query={'lesson': 'prisms', 'review': review})[1],
                            self.museum.staff('/issue', query={'lesson': 'prisms', 'review': changed_review})[1])
        self.assertIn('A/X', original_page)
        self.assertEqual(self.museum.receipt('L', receipt)[0], 200)
        self.assertIn('白光的组成', self.museum.menu('L'))
        self.assertNotIn('馆员新版白光题', self.museum.menu('L'))

    def test_cross_pairs_must_all_be_approved(self):
        code, preview = self.museum.review()
        self.assertEqual(code, 200)
        self.assertEqual(pair_codes(preview), PAIRS)
        review = self.museum.freeze(preview)
        code, page = self.museum.issue(review, 'A,B', 'X,Z')
        self.assertEqual(code, 400)
        self.assertIn('未校对的交叉题对', page)
        self.assertNotIn('data-issue=', page)
        for seat in ('L', 'R'):
            menu = self.museum.menu(seat)
            self.assertEqual(attribute(menu, 'status'), 'unissued')
            self.assertNotIn('data-form=', menu)
            self.assertEqual(self.museum.link.read_state(seat, 'prisms').options, ())
