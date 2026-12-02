import unittest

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


if __name__ == "__main__":
    unittest.main()
