import unittest
from unittest import mock

from preppath.chat import chat
from preppath.chat.chat import ANSWER, ERROR, PAGES, REFUSAL, Chat
from preppath.chat.search import RERANKED, Searcher
from tests.chat.fakes import COLLECTION, COURSE, FakeLLM, FakeReranker, make_index


class ChatTest(unittest.TestCase):
    def setUp(self):
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())

    def chat(self, llm=None, threshold=0.0):
        return Chat(self.searcher, COURSE, llm, RERANKED, threshold)

    def test_answer_keeps_only_valid_citations_and_renumbers_them(self):
        llm = FakeLLM("The phi index is a rainfall rate [1]. Invented [9].")
        reply = self.chat(llm).reply("What is the phi index rainfall rate?")
        self.assertEqual(reply.kind, ANSWER)
        self.assertEqual(reply.text, "The phi index is a rainfall rate [1]. Invented.")
        self.assertEqual([p.heading for p in reply.passages], ["Phi index"])
        self.assertEqual([p.heading for p in reply.check_pages], ["Phi index"])  # OCR page
        system, sent = llm.sent[-1]
        self.assertIn("course XY101", system)
        self.assertIn('<passage number="1"', sent)

    def test_citation_numbers_follow_the_sources_shown(self):
        llm = FakeLLM("Second passage fact [2]. First passage fact [1].")
        reply = self.chat(llm).reply("phi index aquifer")
        self.assertEqual(reply.text, "Second passage fact [1]. First passage fact [2].")
        self.assertEqual(len(reply.passages), 2)

    def test_weak_support_refuses_without_calling_the_llm(self):
        llm = FakeLLM("Should not be used [1].")
        reply = self.chat(llm, threshold=10.0).reply("What is quicksort?")
        self.assertEqual(reply.kind, REFUSAL)
        self.assertEqual(reply.text, chat.REFUSAL_TEXT)
        self.assertTrue(reply.passages)  # the nearest pages are still shown
        self.assertEqual(llm.sent, [])

    def test_answer_without_valid_citation_or_model_refusal_becomes_refusal(self):
        for text in ("A confident answer with no source.", "NOT_IN_MATERIAL"):
            with self.subTest(text=text):
                reply = self.chat(FakeLLM(text)).reply("phi index rainfall rate")
                self.assertEqual(reply.kind, REFUSAL)

    def test_without_llm_the_best_pages_are_shown(self):
        reply = self.chat(None).reply("class A pan diameter")
        self.assertEqual(reply.kind, PAGES)
        self.assertEqual(reply.passages[0].heading, "Pan evaporation")

    def test_llm_failure_is_reported_plainly(self):
        reply = self.chat(FakeLLM(fail=True)).reply("phi index rainfall rate")
        self.assertEqual(reply.kind, ERROR)
        self.assertIn("Try again", reply.text)

    def test_hint_level_changes_the_instructions(self):
        llm = FakeLLM("Use the rate [1].")
        self.chat(llm).reply("phi index rainfall rate", hint_level=1)
        self.assertIn("Mode: hint", llm.sent[-1][0])

    def test_long_questions_are_cut(self):
        prepared = self.chat().prepare("phi " * 2000)
        self.assertLessEqual(len(prepared.question), 1000)


class RewriteTest(unittest.TestCase):
    def setUp(self):
        self.history = [("student", "What is a confined aquifer?"),
                        ("assistant", "One between two impermeable layers [1].")]

    def test_first_question_is_not_rewritten(self):
        llm = FakeLLM(rewrite="something else")
        self.assertEqual(Chat(None, COURSE, llm).rewrite("and it?", []), "and it?")
        self.assertEqual(llm.sent, [])

    def test_llm_rewrites_a_follow_up(self):
        llm = FakeLLM(rewrite="What is an unconfined aquifer?")
        query = Chat(None, COURSE, llm).rewrite("and the unconfined one?", self.history)
        self.assertEqual(query, "What is an unconfined aquifer?")
        self.assertIn("<student>What is a confined aquifer?</student>", llm.sent[0][1])

    def test_without_llm_a_short_follow_up_joins_the_last_question(self):
        rewrite = Chat(None, COURSE, None).rewrite
        self.assertEqual(rewrite("and how is it measured?", self.history),
                         "What is a confined aquifer? and how is it measured?")
        # A short but complete question stays as it is.
        self.assertEqual(rewrite("What is the vadose zone?", self.history),
                         "What is the vadose zone?")

    def test_failed_or_empty_rewrite_falls_back_to_the_rule(self):
        for llm in (FakeLLM(fail=True), FakeLLM(rewrite="  ")):
            with self.subTest(llm=llm):
                self.assertEqual(Chat(None, COURSE, llm).rewrite("why is that?", self.history),
                                 "What is a confined aquifer? why is that?")

    def test_the_model_marks_a_request_to_explain_again(self):
        llm = FakeLLM(rewrite="PREVIOUS: Explain a confined aquifer more simply.")
        self.assertEqual(Chat(None, COURSE, llm).understand("explain that more simply", self.history),
                         ("Explain a confined aquifer more simply.", True))
        llm = FakeLLM(rewrite="How is a confined aquifer recharged?")
        self.assertEqual(Chat(None, COURSE, llm).understand("how is it recharged?", self.history),
                         ("How is a confined aquifer recharged?", False))
        self.assertIn("PREVIOUS:", chat.prompt.REWRITE_SYSTEM)

    def test_a_request_pointing_back_counts_even_if_the_model_misses_it(self):
        llm = FakeLLM(rewrite="Can you give me a numerical example of a confined aquifer?")
        understand = Chat(None, COURSE, llm).understand
        self.assertEqual(understand("give me a numerical example of that", self.history),
                         ("Can you give me a numerical example of a confined aquifer?", True))
        # An example of something new does not point back: it is searched as usual.
        llm.rewrite = "Give an example of an unconfined aquifer."
        self.assertFalse(understand("give an example of an unconfined aquifer", self.history)[1])

    def test_without_the_model_a_rule_spots_a_request_to_explain_again(self):
        understand = Chat(None, COURSE, None).understand
        for text in ("explain that more simply", "give me an example", "I don't understand",
                     "can you elaborate?", "step by step please"):
            with self.subTest(text=text):
                self.assertTrue(understand(text, self.history)[1])
        for text in ("and how is it recharged?", "What is the vadose zone?",
                     "give an example of an unconfined aquifer in India and explain how its water table "
                     "changes in the monsoon"):  # long: a new question
            with self.subTest(text=text):
                self.assertFalse(understand(text, self.history)[1])


class AgainTest(unittest.TestCase):
    """A follow-up asking to explain the previous answer again uses that answer's pages."""

    def setUp(self):
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())
        first = Chat(self.searcher, COURSE, FakeLLM("The phi index is a rainfall rate [1]."), RERANKED, 0.0)
        self.first = first.reply("What is the phi index rainfall rate?")
        self.history = [("student", "What is the phi index rainfall rate?"), ("assistant", self.first.text)]

    def test_explained_again_from_the_same_pages_without_a_search(self):
        llm = FakeLLM("Simply put, it is the rate above which rain runs off [1].",
                      rewrite="PREVIOUS: Explain the phi index more simply.")
        searcher = mock.Mock(wraps=self.searcher)
        reply = Chat(searcher, COURSE, llm, RERANKED, 1000.0).reply(  # a search would refuse
            "explain that more simply", self.history, previous=self.first.passages)
        searcher.search.assert_not_called()
        self.assertEqual((reply.kind, reply.again), (ANSWER, True))
        self.assertEqual(reply.passages, self.first.passages)
        system, sent = llm.sent[-1]
        self.assertIn("Mode: explain again", system)
        self.assertIn("Example with made-up numbers", system)
        self.assertIn("<previous_answer>\nThe phi index is a rainfall rate [1].\n</previous_answer>", sent)

    def test_the_citation_check_still_applies(self):
        llm = FakeLLM("Something with no source.", rewrite="PREVIOUS: Explain the phi index simply.")
        reply = Chat(self.searcher, COURSE, llm, RERANKED, 0.0).reply(
            "explain that more simply", self.history, previous=self.first.passages)
        self.assertEqual(reply.kind, REFUSAL)

    def test_a_new_question_or_no_previous_answer_goes_through_the_search(self):
        cases = (
            ("and what is quicksort?", FakeLLM("Off topic [1].", rewrite="What is quicksort?"), self.first.passages),
            ("explain that more simply", FakeLLM("Off topic [1].", rewrite="PREVIOUS: Explain it simply."),
             []),  # the last reply was not an answer
        )
        for question, llm, previous in cases:
            with self.subTest(previous=bool(previous)):
                reply = Chat(self.searcher, COURSE, llm, RERANKED, 1000.0).reply(
                    question, self.history, previous=previous)
                self.assertEqual((reply.kind, reply.again), (REFUSAL, False))


if __name__ == "__main__":
    unittest.main()
