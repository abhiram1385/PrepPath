import unittest

from preppath import config
from preppath.index.fusion import rrf


class RrfTest(unittest.TestCase):
    def test_scores_follow_the_formula(self):
        fused = dict(rrf([["a", "b"], ["b", "c"]], k=60))
        self.assertAlmostEqual(fused["a"], 1 / 61)
        self.assertAlmostEqual(fused["b"], 1 / 62 + 1 / 61)
        self.assertAlmostEqual(fused["c"], 1 / 62)

    def test_found_by_both_beats_top_of_one(self):
        fused = rrf([["a", "b"], ["c", "b"]], k=60)
        self.assertEqual([item for item, _ in fused], ["b", "a", "c"])

    def test_default_k_comes_from_config(self):
        self.assertEqual(config.RRF_K, 60)
        self.assertAlmostEqual(rrf([["a"]])[0][1], 1 / (config.RRF_K + 1))

    def test_equal_scores_and_best_rank_fall_back_to_id_order(self):
        fused = rrf([["b", "a"], ["a", "b"]], k=60)
        self.assertEqual(fused[0][1], fused[1][1])  # exactly equal, not just close
        self.assertEqual([item for item, _ in fused], ["a", "b"])
        # k=1: q = 1/3 + 1/3 leads; p and s both score 1/2 from place 1.
        fused = rrf([["p", "q", "r"], ["s", "q", "t"]], k=1)
        self.assertEqual([item for item, _ in fused], ["q", "p", "s", "r", "t"])

    def test_best_rank_breaks_a_tie_before_the_id(self):
        # With k=0: "z" at place 1 scores 1; "a" at places 2 and 2 scores 1 too.
        fused = rrf([["z", "a"], ["y", "a"], ["z2"]], k=0)
        scores = dict(fused)
        self.assertEqual(scores["z"], scores["a"])
        order = [item for item, _ in fused]
        self.assertLess(order.index("z"), order.index("a"))  # z reached place 1

    def test_result_is_the_same_whatever_the_order_of_rankings(self):
        rankings = [["a", "b", "c"], ["c", "d"], ["d", "a"]]
        self.assertEqual(rrf(rankings), rrf(list(reversed(rankings))))

    def test_limit_and_empty_input(self):
        self.assertEqual(len(rrf([["a", "b", "c"]], limit=2)), 2)
        self.assertEqual(rrf([["a"]], limit=0), [])
        self.assertEqual(rrf([]), [])
        self.assertEqual(rrf([[], []]), [])

    def test_repeated_item_in_one_ranking_counts_once_at_its_best_place(self):
        self.assertEqual(rrf([["a", "b", "a"]], k=60), rrf([["a", "b"]], k=60))

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            rrf([["a"]], k=-1)
        with self.assertRaises(ValueError):
            rrf([["a"]], limit=-1)


if __name__ == "__main__":
    unittest.main()
