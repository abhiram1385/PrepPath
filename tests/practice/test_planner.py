import unittest
from datetime import date

from preppath.practice.planner import LEARN, PRACTICE, PlanTopic, make_plan

TODAY = date(2026, 12, 3)
TOPICS = [PlanTopic("cycle", "Water cycle", 0.1, [], 1),
          PlanTopic("rain", "Rainfall", 0.3, ["cycle"], 2),
          PlanTopic("floods", "Floods", 0.5, ["rain"], 3),
          PlanTopic("wells", "Wells", 0.1, [], 4)]


def order(plan):
    seen = []
    for day in plan.days:
        for task in day.tasks:
            if task.topic_id not in seen:
                seen.append(task.topic_id)
    return seen


class PlanTest(unittest.TestCase):
    def test_enough_time_prerequisites_first_then_priority(self):
        plan = make_plan(TOPICS, {"cycle": 1.0}, TODAY, date(2026, 12, 13), 3)
        self.assertEqual((plan.dropped, plan.note), ([], ""))
        # cycle (mastered, 30 min), rain 180, floods 180, wells 180 = 570 of 1800 minutes
        self.assertEqual((plan.minutes_needed, plan.minutes_available), (570, 1800))
        # cycle is mastered (priority 0) but Floods (0.5) needs it, so it comes before Wells (0.1)
        self.assertEqual(order(plan), ["cycle", "rain", "floods", "wells"])
        self.assertTrue(all(day.minutes <= 180 for day in plan.days))
        first = plan.days[0].tasks
        self.assertEqual([(t.topic_id, t.kind, t.minutes) for t in first[:2]],
                         [("cycle", LEARN, 12), ("cycle", PRACTICE, 18)])

    def test_priority_picks_among_ready_topics_and_first_goes_first(self):
        plan = make_plan(TOPICS, {}, TODAY, date(2026, 12, 13), 3)
        self.assertEqual(order(plan), ["cycle", "rain", "floods", "wells"])  # wells: low weight
        plan = make_plan(TOPICS, {}, TODAY, date(2026, 12, 13), 3, first="wells")
        self.assertEqual(order(plan)[0], "wells")

    def test_lesson_read_means_practice_only(self):
        plan = make_plan(TOPICS, {}, TODAY, date(2026, 12, 13), 3, lessons_read={"cycle"})
        self.assertEqual([(t.kind, t.minutes) for t in plan.days[0].tasks if t.topic_id == "cycle"],
                         [(PRACTICE, 180)])

    def test_short_time_shrinks_toward_the_minimum(self):
        plan = make_plan(TOPICS, {}, TODAY, date(2026, 12, 5), 3)  # 2 days, 360 of 720 minutes
        self.assertIn("less time", plan.note)
        self.assertEqual(plan.dropped, [])
        self.assertLessEqual(sum(d.minutes for d in plan.days), 360)
        self.assertEqual(len(plan.days), 2)

    def test_too_short_drops_low_priority_topics_but_never_a_needed_prerequisite(self):
        plan = make_plan(TOPICS, {}, TODAY, date(2026, 12, 4), 1.5)  # 90 minutes: 3 topics of 30
        self.assertEqual(plan.dropped, ["Wells"])
        self.assertIn("some are dropped", plan.note)
        plan = make_plan(TOPICS, {}, TODAY, date(2026, 12, 4), 1)  # 60 minutes: 2 topics
        # Floods has the highest priority but needs Rainfall and the water cycle, so it goes
        self.assertEqual(plan.dropped, ["Floods", "Wells"])
        self.assertEqual(order(plan), ["cycle", "rain"])

    def test_no_task_is_split_into_a_tiny_piece(self):
        plan = make_plan(TOPICS, {"cycle": 0.6, "rain": 0.3}, TODAY, date(2026, 12, 13), 1.3)
        pieces = [t.minutes for d in plan.days for t in d.tasks]
        self.assertGreaterEqual(min(pieces), 15)
        self.assertTrue(all(d.minutes <= 78 for d in plan.days))
        totals = {}
        for d in plan.days:
            for t in d.tasks:
                totals[t.topic_id] = totals.get(t.topic_id, 0) + t.minutes
        self.assertEqual(sum(totals.values()), plan.minutes_needed)  # nothing lost, just moved
        tiny = make_plan(TOPICS[:1], {}, TODAY, date(2026, 12, 13), 0.1)  # 6 minutes a day
        self.assertEqual({t.minutes for d in tiny.days for t in d.tasks}, {6})

    def test_shortened_plans_always_fit(self):
        for days in range(1, 30):
            for hours in (0.5, 1, 1.3, 2, 3, 5):
                for mastery in ({}, {"cycle": 0.6, "rain": 0.3}, {"floods": 1.0}):
                    plan = make_plan(TOPICS, mastery, TODAY, date.fromordinal(TODAY.toordinal() + days), hours)
                    with self.subTest(days=days, hours=hours, mastery=mastery):
                        self.assertNotIn("do not fit", plan.note)
                        self.assertTrue(all(d.minutes <= hours * 60 for d in plan.days))

    def test_more_or_no_hours_on_a_single_day(self):
        exam = date(2026, 12, 13)
        usual = make_plan(TOPICS, {}, TODAY, exam, 1)
        more = make_plan(TOPICS, {}, TODAY, exam, 1, day_hours={TODAY: 3})
        self.assertEqual(usual.days[0].minutes, 60)
        self.assertTrue(165 < more.days[0].minutes <= 180)  # a piece under 15 minutes is never split off
        self.assertTrue(all(d.minutes <= 60 for d in more.days[1:]))  # other days keep their hours
        self.assertEqual(more.minutes_available, usual.minutes_available + 120)
        off = make_plan(TOPICS, {}, TODAY, exam, 1, day_hours={TODAY: 0})
        self.assertNotEqual(off.days[0].day, TODAY)  # a day off has no tasks
        self.assertEqual(off.minutes_available, usual.minutes_available - 60)
        later = make_plan(TOPICS, {}, TODAY, exam, 1, day_hours={date(2026, 12, 5): 0})
        self.assertNotIn(date(2026, 12, 5), [d.day for d in later.days])

    def test_no_plan_for_a_past_exam_or_no_time(self):
        self.assertIn("has passed", make_plan(TOPICS, {}, TODAY, TODAY, 3).note)
        self.assertIn("study time", make_plan(TOPICS, {}, TODAY, date(2026, 12, 9), 0).note)
        self.assertEqual(make_plan([], {}, TODAY, date(2026, 12, 9), 2).days, [])


if __name__ == "__main__":
    unittest.main()
