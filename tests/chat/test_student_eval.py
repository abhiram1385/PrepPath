"""Student-style conversations (preppath/chat/student_eval.py), with a stand-in chat."""

import json
import tempfile
import unittest
from pathlib import Path

from preppath.chat import student_eval
from preppath.chat.chat import ANSWER, ERROR, GENERAL, REFUSAL, Reply
from preppath.chat.facts import FACTS_PATH
from preppath.chat.search import Passage

PAGE = Passage("c1", "XY101/a.pdf", "a.pdf", 3, "", "text", "d")
FACTS = Passage("facts-XY101", FACTS_PATH, "PrepPath course facts", 0, "", "facts", "")


class StandInChat:
    """Replies by keyword and records what each call was given."""

    def __init__(self, busy_once=False):
        self.calls, self.busy = [], busy_once

    def reply(self, question, history, previous=()):
        self.calls.append((question, list(history), list(previous)))
        if self.busy:
            self.busy = False
            return Reply(ERROR, "You have reached the free limit. Try again.", [])
        if "quicksort" in question:
            return Reply(REFUSAL, "no", [])
        if "topic" in question:
            return Reply(ANSWER, "Infiltration [1].", [FACTS])
        if "el nino" in question:
            return Reply(GENERAL, "El Nino warms the Pacific.", [PAGE])
        return Reply(ANSWER, "From the slides [1].", [PAGE])


class StudentEvalTest(unittest.TestCase):
    def chats(self):
        data = {"chats": [
            [{"question": "what is the phi index", "expect": "material"},
             {"question": "and el nino?", "expect": "answer"},
             {"question": "el nino in more detail", "expect": "material"}],
            [{"question": "which topic is most important", "expect": "facts"},
             {"question": "write quicksort", "expect": "refuse"}],
        ]}
        folder = Path(tempfile.mkdtemp())
        (folder / "c.json").write_text(json.dumps(data), encoding="utf-8")
        return student_eval.load_chats(folder / "c.json"), folder

    def test_play_follows_the_app_and_scores_each_turn(self):
        chats, folder = self.chats()
        chat = StandInChat(busy_once=True)
        student_eval.play(chat, chats, say=lambda *_: None, sleep=lambda _: None)
        # The busy reply was asked again; history grows; previous pages follow answers and general answers.
        self.assertEqual(len(chat.calls), 6)
        _, history, previous = chat.calls[3]
        self.assertEqual(history[-1], ("assistant", "El Nino warms the Pacific."))
        self.assertEqual(previous, [PAGE])
        self.assertEqual(chat.calls[4][2], [])  # a new conversation starts empty
        first, second = chats
        self.assertEqual([t.ok for t in first], [True, True, False])  # a general answer is not from the material
        self.assertEqual([(t.kind, t.from_facts, t.sources) for t in second],
                         [(ANSWER, True, []), (REFUSAL, False, [])])
        self.assertEqual([t.ok for t in second], [True, True])
        s = student_eval.summary(chats)
        self.assertEqual((s["helped"], s["deserve"], s["as_expected"], s["general"], s["refused"]), (4, 4, 4, 2, 1))
        self.assertEqual((s["follow_ups"], s["follow_ups_helped"]), (3, 2))

        student_eval.save(chats, folder / "after.json")
        again = student_eval.load_results(folder / "after.json")
        report = student_eval.format_report("XY101", {"before": again, "after": again})
        self.assertIn("| before | 5 | 4 of 4 | 4 of 5 |", report)
        self.assertIn("[material → general, **NO**] el nino in more detail", report)
        self.assertIn("(course facts)", report)

    def test_calls_time_and_tools_are_measured_and_past_papers_are_not_course_pages(self):
        from preppath.chat.tools import PAST_PAPERS_PATH, PastPapersPassage

        papers = PastPapersPassage("p", PAST_PAPERS_PATH, "PrepPath past papers", 0, "Infiltration", "q", "")

        class Agent(StandInChat):
            llm = type("Counted", (), {"calls": 0})()

            def reply(self, question, history, previous=()):
                self.llm.calls += 2
                return Reply(ANSWER, "It came in 2024 [1].", [papers], steps=["Past papers: Infiltration"])

        chats = [[student_eval.Turn("was infiltration asked before", "material")]]
        student_eval.play(Agent(), chats, say=lambda *_: None)
        turn = chats[0][0]
        self.assertEqual((turn.calls, turn.steps, turn.sources), (2, ["Past papers: Infiltration"], []))
        self.assertFalse(turn.ok)  # past papers alone are not the course material
        self.assertGreaterEqual(turn.seconds, 0)
        s = student_eval.summary(chats)
        self.assertEqual((s["calls"], s["used_tools"]), (2.0, 1))
        report = student_eval.format_report("XY101", {"agent": chats})
        self.assertIn("| 2.0 |", report)
        self.assertIn("Steps: Past papers: Infiltration.", report)

    def test_older_runs_load_without_calls_or_steps(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "old.json").write_text(json.dumps([[{"question": "q", "expect": "material", "kind": "answer",
                                                         "text": "t", "sources": ["a.pdf, page 1"]}]]),
                                         encoding="utf-8")
        old = student_eval.load_results(folder / "old.json")
        self.assertEqual((old[0][0].calls, old[0][0].steps), (0, []))
        s = student_eval.summary(old)
        self.assertEqual((s["calls"], s["seconds"]), (None, None))
        self.assertIn("| 0 | - | - | 0 |", student_eval.format_report("XY101", {"after": old}))

    def test_an_error_reply_does_not_break_the_thread(self):
        chats, _ = self.chats()

        class FailsSecond(StandInChat):
            def reply(self, question, history, previous=()):
                if "el nino?" in question:
                    self.calls.append((question, list(history), list(previous)))
                    return Reply(ERROR, "The AI service failed (error 500). Try again.", [])
                return super().reply(question, history, previous)

        chat = FailsSecond()
        student_eval.play(chat, chats[:1], say=lambda *_: None, sleep=lambda _: None)
        _, history, previous = chat.calls[2]  # the turn after the error
        self.assertEqual(history, [("student", "what is the phi index"),
                                   ("assistant", "From the slides [1]."),
                                   ("student", "and el nino?")])  # no error text
        self.assertEqual(previous, [PAGE])  # still the last real answer's pages

    def test_a_stopped_run_keeps_its_finished_conversations(self):
        chats, _ = self.chats()
        saved, _ = self.chats()
        saved[0][0].kind = saved[0][1].kind = saved[0][2].kind = ANSWER  # finished
        saved[1][0].kind, saved[1][1].kind = ANSWER, ERROR  # stopped by the free limit
        chat = StandInChat()
        student_eval.play(chat, chats, say=lambda *_: None, saved=saved)
        self.assertEqual([q for q, _, _ in chat.calls], ["which topic is most important", "write quicksort"])
        self.assertIs(chats[0][0], saved[0][0])
        self.assertFalse(student_eval.finished(saved, 1, chats[1]))
        self.assertFalse(student_eval.finished(saved, 5, chats[1]))
        self.assertFalse(student_eval.finished(None, 0, chats[0]))

    def test_a_turn_needs_a_question_and_a_known_expectation(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "bad.json").write_text(json.dumps({"chats": [[{"question": "x", "expect": "maybe"}]]}),
                                         encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Conversation 1"):
            student_eval.load_chats(folder / "bad.json")


if __name__ == "__main__":
    unittest.main()
