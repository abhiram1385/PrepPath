import unittest
from unittest import mock

from preppath import config
from preppath.chat import chat
from preppath.chat.chat import ANSWER, ERROR, GENERAL, PAGES, REFUSAL, Chat
from preppath.chat.facts import course_facts
from preppath.chat.search import RERANKED, Passage, Searcher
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

    def test_weak_support_still_asks_the_model_and_is_recorded(self):
        # Owner's policy (2026-12-04): the model decides, a weak search is not a refusal.
        llm = FakeLLM(f"{chat.prompt.GENERAL}\nEvaporation from a lake depends on wind.")
        reply = self.chat(llm, threshold=10.0).reply("Why does wind speed up lake evaporation?")
        self.assertEqual(reply.kind, GENERAL)
        self.assertEqual(reply.text, "Evaporation from a lake depends on wind.")
        self.assertTrue(reply.passages)  # the nearest pages of the material are still shown
        self.assertFalse(self.chat(llm, threshold=10.0).prepare("lake evaporation").supported)

    def test_a_general_answer_is_labelled_and_never_cites_the_material(self):
        for text in ("A confident answer with no source.", "Only an invented source [9].",
                     f"{chat.prompt.GENERAL}\nThe phi index [1] is a rate."):
            with self.subTest(text=text):
                reply = self.chat(FakeLLM(text)).reply("phi index rainfall rate")
                self.assertEqual(reply.kind, GENERAL)
                self.assertNotIn("[", reply.text)
                self.assertLessEqual(len(reply.passages), 5)

    def test_off_topic_or_nothing_to_say_is_refused(self):
        reply = self.chat(FakeLLM(chat.prompt.OFF_TOPIC)).reply("Write quicksort in Python")
        self.assertEqual((reply.kind, reply.text, reply.passages), (REFUSAL, chat.OFF_TOPIC_TEXT, []))
        for text in ("NOT_IN_MATERIAL", ""):
            with self.subTest(text=text):
                reply = self.chat(FakeLLM(text)).reply("phi index rainfall rate")
                self.assertEqual((reply.kind, reply.text), (REFUSAL, chat.REFUSAL_TEXT))

    def test_a_partial_answer_keeps_its_beyond_the_material_paragraph(self):
        raw = f"The phi index is a rainfall rate [1].\n\n{chat.prompt.BEYOND} The W index excludes depression storage."
        reply = self.chat(FakeLLM(raw)).reply("phi index and W index")
        self.assertEqual(reply.kind, ANSWER)
        self.assertIn(chat.prompt.BEYOND, reply.text)

    def test_markdown_bold_and_heading_marks_are_taken_out(self):
        llm = FakeLLM("## Phi index\nThe **phi index** is a rainfall rate [1].")
        reply = self.chat(llm).reply("phi index rainfall rate")
        self.assertEqual(reply.text, "Phi index\nThe phi index is a rainfall rate [1].")
        self.assertIn("not Markdown", llm.sent[-1][0])

    def test_single_asterisks_and_star_bullets_become_plain_text(self):
        self.assertEqual(chat.plain_marks("Only rain *above* it runs off.\n* first\n  * nested"),
                         "Only rain above it runs off.\n- first\n  - nested")
        for maths in ("Q = C * i * A", "2*3*4", "x*y", "a ** b"):  # not emphasis (** is bold, removed)
            with self.subTest(maths=maths):
                self.assertNotIn("above", chat.plain_marks(maths))
                self.assertEqual(chat.plain_marks(maths).count("*"), maths.replace("**", "").count("*"))

    def test_more_passages_than_the_recall_count_go_to_the_model(self):
        searcher = mock.Mock(wraps=self.searcher)
        Chat(searcher, COURSE, FakeLLM("x [1]."), RERANKED, 0.0).reply("phi index")
        self.assertEqual(searcher.search.call_args.kwargs["limit"], config.CHAT_PASSAGES)

    def test_course_facts_go_with_every_question_and_can_be_cited(self):
        facts = course_facts(COURSE, [{"course_code": COURSE, "topic_id": "t1", "name": "Infiltration",
                                       "pyq_weight": 0.6, "study_order": 1, "unit": "Losses"}], [])
        llm = FakeLLM("Infiltration has the highest weight [1].")
        chat_ = Chat(mock.Mock(search=mock.Mock(return_value=[])), COURSE, llm, RERANKED, 0.0, facts=facts)
        reply = chat_.reply("which topic comes most in exams?")
        self.assertEqual((reply.kind, reply.passages), (ANSWER, [facts]))
        self.assertIn("PrepPath course facts", llm.sent[-1][1])
        self.assertIn("Infiltration (Losses; 60.0%", llm.sent[-1][1])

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
        self.assertEqual(reply.kind, GENERAL)  # shown with the label, not as from the material

    def test_a_new_question_or_no_previous_answer_goes_through_the_search(self):
        cases = (
            ("and what is quicksort?", FakeLLM("OFF_TOPIC", rewrite="What is quicksort?"), self.first.passages),
            ("explain that more simply", FakeLLM("OFF_TOPIC", rewrite="PREVIOUS: Explain it simply."),
             []),  # the last reply was not an answer
        )
        for question, llm, previous in cases:
            with self.subTest(previous=bool(previous)):
                searcher = mock.Mock(wraps=self.searcher)
                reply = Chat(searcher, COURSE, llm, RERANKED, 1000.0).reply(
                    question, self.history, previous=previous)
                searcher.search.assert_called_once()
                self.assertEqual((reply.kind, reply.again), (REFUSAL, False))

    def test_an_example_request_also_searches_for_a_solved_example(self):
        solved = Passage("tut1", "XY101/tutorial.pdf", "tutorial.pdf", 2, "",
                         "Solved: phi index for 3 hours of rain ... phi = 0.5 cm/h", "d")
        searcher = mock.Mock(search=mock.Mock(return_value=[self.first.passages[0], solved]))
        llm = FakeLLM("From the tutorial: phi = 0.5 cm/h [2].",
                      rewrite="PREVIOUS: Give a numerical example of the phi index.")
        reply = Chat(searcher, COURSE, llm, RERANKED, 0.0).reply(
            "give me a numerical example of that", self.history, previous=self.first.passages)
        searcher.search.assert_called_once()
        self.assertEqual((reply.kind, reply.again), (ANSWER, True))
        self.assertEqual(reply.passages, [solved])  # the course's own solved example, cited
        system, sent = llm.sent[-1]
        self.assertIn("solved example", system)
        self.assertIn("final number", system)
        self.assertEqual(sent.count("phi index is the rainfall rate"), 1)  # not given twice

    def test_the_example_search_is_capped(self):
        many = [Passage(f"ex{i}", "XY101/x.pdf", "x.pdf", i, "", "text", "d") for i in range(10)]
        searcher = mock.Mock(search=mock.Mock(return_value=many))
        chat_ = Chat(searcher, COURSE, FakeLLM("", rewrite="PREVIOUS: A worked example."), RERANKED, 0.0)
        prepared = chat_.prepare("a worked example of this", self.history, previous=self.first.passages)
        self.assertEqual(prepared.passages,
                         self.first.passages + many[: config.CHAT_EXAMPLE_PASSAGES])


class ThreadTest(unittest.TestCase):
    """The answer gets the conversation, and an error reply does not break the thread."""

    def setUp(self):
        self.pages = [Passage("p1", "XY101/a.pdf", "a.pdf", 1, "", "Return period T = (N+1)/m.", "d")]
        self.searcher = mock.Mock(search=mock.Mock(return_value=list(self.pages)))

    def test_after_an_error_reply_the_last_real_answer_is_used(self):
        # The Ask page leaves the error reply out, so two student messages come together.
        history = [("student", "What is the return period?"),
                   ("assistant", "T = (N+1)/m [1]."),
                   ("student", "give a numerical example")]  # this one got "the AI service is busy"
        llm = FakeLLM("Example with made-up numbers: T = 11 years [1].",
                      rewrite="PREVIOUS: Give a numerical example of the return period.")
        reply = Chat(self.searcher, COURSE, llm, RERANKED, 0.0).reply(
            "explain the numerical example step by step", history, previous=self.pages)
        self.assertTrue(reply.again)
        sent = llm.sent[-1][1]
        self.assertIn("<previous_answer>\nT = (N+1)/m [1].\n</previous_answer>", sent)
        self.assertIn("<student>give a numerical example</student>", sent)

    def test_the_answer_gets_the_last_three_questions_and_answers(self):
        history = []
        for n in range(1, 6):
            history += [("student", f"question {n}"), ("assistant", f"answer {n} " + "x" * 3000)]
        llm = FakeLLM("More [1].", rewrite="A new question about the return period?")
        Chat(self.searcher, COURSE, llm, RERANKED, 0.0).reply(
            "and what else?", history, previous=self.pages)
        sent = llm.sent[-1][1]
        earlier = sent.split("<earlier_messages>")[1].split("</earlier_messages>")[0]
        # answer 5 is the previous answer, quoted on its own; before it, six messages
        self.assertNotIn("question 2", earlier)
        for n in (3, 4, 5):
            self.assertIn(f"<student>question {n}</student>", earlier)
        self.assertIn("<assistant>answer 3 ", earlier)
        self.assertNotIn("answer 5", earlier)
        self.assertIn("<previous_answer>\nanswer 5 ", sent)
        self.assertLess(len(earlier), 6 * config.CHAT_HISTORY_CHARS + 200)  # long answers are cut

    def test_the_first_question_has_no_conversation(self):
        llm = FakeLLM("T = (N+1)/m [1].")
        Chat(self.searcher, COURSE, llm, RERANKED, 0.0).reply("What is the return period?")
        self.assertNotIn("earlier_messages", llm.sent[-1][1])
        self.assertNotIn("previous_answer", llm.sent[-1][1])


class FollowUpTest(unittest.TestCase):
    """Any follow-up sees the previous answer and its pages along with the new search."""

    def setUp(self):
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())
        self.first = Chat(self.searcher, COURSE, FakeLLM("A class A pan is 1220 mm wide [1]."),
                          RERANKED, 0.0).reply("class A pan diameter")
        self.history = [("student", "class A pan diameter"), ("assistant", self.first.text)]

    def test_the_previous_pages_and_answer_are_given_with_the_new_search(self):
        found = [p for p in self.first.passages]  # a search that finds nothing new
        llm = FakeLLM("It converts pan to lake evaporation [1].",
                      rewrite="How is class A pan evaporation converted to lake evaporation?")
        searcher = mock.Mock(search=mock.Mock(return_value=[]))
        reply = Chat(searcher, COURSE, llm, RERANKED, 0.0).reply(
            "how do we convert it to lake evaporation?", self.history, previous=found)
        self.assertEqual((reply.kind, reply.passages, reply.again), (ANSWER, found, False))
        sent = llm.sent[-1][1]
        self.assertIn("<previous_answer>\nA class A pan is 1220 mm wide [1].\n</previous_answer>", sent)

    def test_pages_already_found_are_not_given_twice_and_are_capped(self):
        many = [Passage(f"old{i}", "XY101/x.pdf", "x.pdf", i, "", "text", "d") for i in range(10)]
        searcher = mock.Mock(search=mock.Mock(return_value=many[:2]))
        chat_ = Chat(searcher, COURSE, FakeLLM("", rewrite="Why is that?"), RERANKED, 0.0)
        prepared = chat_.prepare("why is that?", self.history, previous=many)
        self.assertEqual([p.chunk_id for p in prepared.passages],
                         [p.chunk_id for p in many[: 2 + config.CHAT_PREVIOUS_PASSAGES]])


class SuggestionTest(unittest.TestCase):
    """The answer ends with questions the student might ask next, shown as buttons."""

    def setUp(self):
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())

    def reply(self, answer, question="What is the phi index rainfall rate?"):
        return Chat(self.searcher, COURSE, FakeLLM(answer), RERANKED, 0.0).reply(question)

    def test_the_questions_are_taken_off_the_answer(self):
        reply = self.reply("The phi index is a rainfall rate [1].\nFollow-ups:\n"
                           "- How is the phi index found from a hyetograph?\n"
                           "- What is the W index? [2]\n- How is it different from Horton's?")
        self.assertEqual(reply.kind, ANSWER)
        self.assertEqual(reply.text, "The phi index is a rainfall rate [1].")
        self.assertEqual(reply.follow_ups, ["How is the phi index found from a hyetograph?",
                                            "What is the W index?",
                                            "How is it different from Horton's?"])

    def test_marks_numbers_and_bad_lines_are_cleaned_and_at_most_three_kept(self):
        text, questions = chat.split_follow_ups(
            "Answer.\n**Follow-ups:** 1. What is runoff?\n2) \"What is baseflow?\"\n"
            "* what is RUNOFF?\n- See http://example.com\n- <b>bold</b>\n- " + "x" * 200 + "\n\n"
            "- What is a hydrograph?\n- What is a unit hydrograph?")
        self.assertEqual(text, "Answer.")
        self.assertEqual(questions, ["What is runoff?", "What is baseflow?", "What is a hydrograph?"])

    def test_only_the_last_follow_ups_line_counts(self):
        text, questions = chat.split_follow_ups("Follow-ups: are common.\nMore.\nFollow-ups:\n- Why?")
        self.assertEqual((text, questions), ("Follow-ups: are common.\nMore.", ["Why?"]))
        self.assertEqual(chat.split_follow_ups("No suggestions here."), ("No suggestions here.", []))

    def test_other_wordings_of_the_heading(self):
        # "Follows:" was seen from Gemini on 2026-12-05 and stayed in the answer.
        for heading in ("Follows:", "**Follow-up questions:**", "Follow up:", "FOLLOWUPS:"):
            text, questions = chat.split_follow_ups(f"R = 0.335 [1].\n\n{heading}\n- Why?\n- How?")
            self.assertEqual((text, questions), ("R = 0.335 [1].", ["Why?", "How?"]), heading)
        text = "The water follows Darcy's law [1].\nIt follows: Q = KiA."
        self.assertEqual(chat.split_follow_ups(text), (text, []))

    def test_without_suggestions_or_with_only_the_same_question_the_defaults_are_used(self):
        self.assertEqual(self.reply("The phi index is a rainfall rate [1].").follow_ups,
                         list(chat.DEFAULT_FOLLOW_UPS))
        reply = self.reply("Rate [1].\nFollow-ups:\n- what is the phi index rainfall rate?")
        self.assertEqual(reply.follow_ups, list(chat.DEFAULT_FOLLOW_UPS))

    def test_a_general_answer_has_them_too_and_off_topic_has_none(self):
        general = self.reply(f"{chat.prompt.GENERAL}\nEl Nino warms the Pacific.\n"
                             "Follow-ups:\n- How does El Nino change rainfall?")
        self.assertEqual((general.kind, general.text), (GENERAL, "El Nino warms the Pacific."))
        self.assertEqual(general.follow_ups, ["How does El Nino change rainfall?"])
        off = self.reply("OFF_TOPIC\nFollow-ups:\n- What is Python?")
        self.assertEqual((off.kind, off.follow_ups), (REFUSAL, []))


if __name__ == "__main__":
    unittest.main()
