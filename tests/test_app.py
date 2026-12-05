"""The app, run with Streamlit's test runner on invented course data and
stand-ins for Supabase. Usernames are invented."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import streamlit as st
from streamlit.testing.v1 import AppTest

from app import chat_page, login_page
from app.study import ASK
from preppath import config, store
from preppath.auth import accounts, guest
from preppath.chat.search import Searcher
from preppath.config import ROOT
from tests.auth.fakes import CODE, FakeAccounts, FakeStore
from tests.chat.fakes import COLLECTION, COURSE, FakeLLM, FakeReranker, make_index

APP = str(ROOT / "streamlit_app.py")


class AppTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.courses = Path(folder.name) / "courses.json"
        link = "https://drive.google.com/drive/folders/abc"
        self.courses.write_text(json.dumps({"courses": [
            {"code": COURSE, "name": "X", "drive_folders": [link]},
            {"code": "ZZ999", "name": "Z", "drive_folders": [link]},
        ]}), encoding="utf-8")
        self.patch(config, "COURSES_FILE", self.courses)
        # laptop mode's store: never the real published copies or study data
        self.patch(config, "TOPICS_DIR", Path(folder.name) / "topics")
        self.patch(config, "LESSONS_DIR", Path(folder.name) / "lessons")
        self.patch(config, "PRACTICE_DIR", Path(folder.name) / "practice")
        self.patch(config, "MOCK_DIR", Path(folder.name) / "mock")
        self.patch(config, "LAPTOP_STUDY_FILE", Path(folder.name) / "laptop_study.json")
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())
        self.llm = None
        self.patch(chat_page, "load_engine", lambda: chat_page.Engine(
            self.searcher, self.llm, {COURSE}))
        self.patch(config, "load_env", lambda *args, **kwargs: None)
        environment = mock.patch.dict(os.environ, self.environment())
        environment.start()
        self.addCleanup(environment.stop)
        st.cache_data.clear()
        st.cache_resource.clear()

    def environment(self):
        return {"PREPPATH_NO_LOGIN": "1"}  # the chat tests run in laptop mode

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self, page=ASK):
        """The app, opened on one page (the chat tests start on Ask; the app's own default is Today's plan)."""
        app = AppTest.from_file(APP, default_timeout=30)
        if page is not None:
            app.session_state["page"] = page
        app.run()
        self.ok(app)
        return app

    def ok(self, app):
        self.assertEqual(len(app.exception), 0, app.exception)

    def ask(self, app, question):
        app.chat_input[0].set_value(question).run()
        self.ok(app)

    def markdown(self, app):
        return "\n".join(m.value for m in app.markdown)

    def click(self, app, label):
        next(b for b in app.button if b.label == label).click().run()
        self.ok(app)


class ChatPageTest(AppTestCase):
    def test_without_a_courses_file_the_indexed_courses_are_offered(self):
        # The deployed app has no courses file: the index lists the courses.
        self.patch(config, "COURSES_FILE", self.courses.parent / "missing.json")
        app = self.start()
        self.assertEqual(app.title[0].value, "PrepPath")
        self.assertEqual(app.selectbox[0].options, [COURSE])

    def test_no_courses_at_all(self):
        self.patch(config, "COURSES_FILE", self.courses.parent / "missing.json")
        self.patch(chat_page, "load_engine", lambda: chat_page.Engine(self.searcher, None, set()))
        app = self.start()
        self.assertIn("No course material is available yet", app.info[0].value)

    def test_course_without_index_says_how_to_build_it(self):
        app = self.start()
        app.selectbox[0].set_value("ZZ999").run()
        self.assertIn("python -m scripts.index run --course ZZ999", app.info[0].value)

    def test_without_llm_the_matching_pages_are_shown(self):
        app = self.start()
        self.assertIn("AI answers are switched off", app.info[0].value)
        self.ask(app, "What is the diameter of a class A pan?")
        self.assertIn("best match the question", app.info[1].value)
        text = self.markdown(app)
        self.assertIn("**Matching pages**", text)
        self.assertIn("evaporation.pdf, page 1 · [open in Drive]"
                      "(https://drive.google.com/file/d/drive-evaporation/view)", text)
        self.assertTrue(any("1220 mm" in t.value for t in app.text))

    def test_answer_with_numbered_sources_and_check_page_warning(self):
        self.llm = FakeLLM("The phi index is a rainfall rate [1].")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            self.ask(app, "What is the phi index rainfall rate?")
        text = self.markdown(app)
        self.assertIn("The phi index is a rainfall rate \\[1\\].", text)
        self.assertIn("**Sources**", text)
        self.assertIn("\\[1\\] infiltration.pdf, page 4", text)
        self.assertIn("read by text recognition", app.warning[0].value)

    def starter_labels(self, app):
        return [b.label for b in app.button if b.key and b.key.startswith("starter_")]

    def test_a_new_chat_offers_starters_which_are_asked_like_typed_questions(self):
        from preppath.chat.starters import GENERAL
        self.llm = FakeLLM("The phi index is a rainfall rate [1].")
        app = self.start()
        self.assertIn(":orange[:material/lightbulb:] What's your doubt?", [h.value for h in app.subheader])
        self.assertEqual(self.starter_labels(app), list(GENERAL))  # no published topics here
        next(b for b in app.button if b.key == "starter_1").click().run()
        self.ok(app)
        self.assertIn("The phi index is a rainfall rate", self.markdown(app))
        self.assertEqual(app.session_state["messages"][COURSE][0]["text"], GENERAL[1])
        self.assertEqual(self.starter_labels(app), [])  # gone once the chat has begun
        self.assertEqual([h.value for h in app.subheader], [])
        self.click(app, "New chat")
        self.assertEqual(self.starter_labels(app), list(GENERAL))

    def test_starters_come_from_the_courses_published_topics(self):
        topics = [{"course_code": COURSE, "topic_id": f"t{i}", "name": name, "pyq_weight": weight}
                  for i, (name, weight) in enumerate((("Infiltration", 0.3), ("Runoff", 0.2), ("Wells", 0.1)))]
        self.patch(chat_page, "topics_for", lambda course_data, code: topics if code == COURSE else [])
        app = self.start()
        self.assertEqual(self.starter_labels(app)[1:], ["Explain infiltration simply",
                                                        "What came in past papers on runoff?",
                                                        "Solve a numerical on wells step by step"])

    def test_the_models_lines_are_kept_and_a_list_ends_before_the_next_sentence(self):
        text = "Rates:\n- Hour 1: 1.0 cm/hr\n  - nested\n- Hour 4: 0.5 cm/hr\nSuppose the runoff is 2 cm.\nNext line."
        self.assertEqual(chat_page.keep_lines(text),
                         "Rates:\n\n- Hour 1: 1.0 cm/hr\n  - nested\n- Hour 4: 0.5 cm/hr\n\n"
                         "Suppose the runoff is 2 cm.\n\nNext line.")
        self.assertEqual(chat_page.keep_lines("One.\n\nTwo."), "One.\n\nTwo.")  # no extra blank lines

    def test_a_general_answer_is_labelled_with_the_closest_pages(self):
        self.llm = FakeLLM("Not from your course material.\nEl Nino warms the eastern Pacific [1].")
        app = self.start()
        self.ask(app, "How does El Nino affect the Indian monsoon?")
        text = self.markdown(app)
        self.assertIn("El Nino warms the eastern Pacific.", text)  # no citation of the material
        self.assertIn("Not from your course material: a general answer", app.warning[0].value)
        self.assertIn("**Closest pages in your material**", text)
        self.assertNotIn("**Sources**", text)

    def test_off_topic_is_refused_without_pages(self):
        self.llm = FakeLLM("OFF_TOPIC")
        app = self.start()
        self.ask(app, "What is the time complexity of quicksort?")
        text = self.markdown(app)
        self.assertIn("outside this course", text)
        self.assertNotIn("pages", text)

    def test_course_facts_are_given_in_laptop_mode(self):
        config.TOPICS_DIR.mkdir(parents=True)
        (config.TOPICS_DIR / f"{COURSE}_published.json").write_text(json.dumps({
            "topics": [{"course_code": COURSE, "topic_id": "t1", "name": "Infiltration", "unit": "Losses",
                        "pyq_weight": 0.7, "study_order": 1}],
            "questions": [{"course_code": COURSE, "question_id": "midsem-2024-q-1", "source": "pyq",
                           "exam_type": "midsem", "year": 2024, "marks": 5, "topic_ids": ["t1"]}],
        }), encoding="utf-8")
        self.llm = FakeLLM("Infiltration has the highest PYQ weight [6].")
        app = self.start()
        self.ask(app, "which topic has the highest chance of coming in the exam?")
        sent = self.llm.sent[-1][1]  # the five pages of the stand-in course, then the facts
        self.assertIn('<passage number="6" source="PrepPath course facts', sent)
        self.assertIn("Infiltration (Losses; 70.0%; 1 questions; 5.0 marks)", sent)
        self.assertIn("\\[1\\] PrepPath course facts \\(topics and past-paper marks\\)", self.markdown(app))

    def test_hint_mode_climbs_hint_next_step_full_solution(self):
        self.llm = FakeLLM("Think about the rainfall rate [1].")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            app.toggle[0].set_value(True).run()
            self.ask(app, "Find the phi index rainfall rate")
            self.assertIn("Mode: hint", self.llm.sent[-1][0])
            app.main.button[0].click().run()
            self.ok(app)
            self.assertIn("Mode: next step", self.llm.sent[-1][0])
            app.main.button[0].click().run()
            self.assertIn("Mode: full solution", self.llm.sent[-1][0])
            self.assertEqual(len(app.main.button), 0)  # nothing after the full solution
        self.assertIn("Full solution", [c.value for c in app.caption])

    def test_markdown_and_html_in_answers_stay_plain(self):
        self.llm = FakeLLM("Click [here](http://evil.example) <b>now</b> $x$ [1].")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            self.ask(app, "phi index rainfall rate")
        text = self.markdown(app)
        self.assertIn("\\[here\\]\\(http://evil.example\\) \\<b\\>now\\</b\\> \\$x\\$", text)
        self.assertNotIn("](http://evil", text.replace("\\](", ""))

    def test_llm_failure_shows_an_error(self):
        self.llm = FakeLLM(fail=True)
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            self.ask(app, "phi index rainfall rate")
        self.assertIn("Try again", app.error[0].value)

    def test_explain_again_uses_the_answer_above(self):
        self.llm = FakeLLM("The phi index is a rainfall rate [1].",
                           rewrite="PREVIOUS: Explain the phi index more simply.")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            self.ask(app, "What is the phi index rainfall rate?")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 1000.0}):  # a new search would refuse
            self.ask(app, "explain that more simply")
        self.ok(app)
        self.assertIn("Mode: explain again", self.llm.sent[-1][0])
        self.assertIn("<previous_answer>", self.llm.sent[-1][1])
        self.assertIn("Explained again from the same pages as the answer above.", [c.value for c in app.caption])
        self.assertNotIn("could not find this", self.markdown(app))

    def test_after_an_error_the_thread_goes_on_from_the_last_answer(self):
        self.llm = FakeLLM("The phi index is a rainfall rate [1].",
                           rewrite="PREVIOUS: Give a numerical example of the phi index.")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            self.ask(app, "What is the phi index rainfall rate?")
            self.llm.fail = True
            self.ask(app, "give a numerical example of that")
            self.assertIn("Try again", app.error[0].value)
            self.llm.fail = False
            self.ask(app, "explain the numerical example step by step")
        self.ok(app)
        system, sent = self.llm.sent[-1]
        self.assertIn("Mode: explain again", system)
        self.assertIn("<previous_answer>\nThe phi index is a rainfall rate [1].\n</previous_answer>", sent)
        self.assertIn("<student>give a numerical example of that</student>", sent)
        self.assertNotIn("Try again", sent)

    def test_suggested_questions_are_buttons_and_the_top_one_is_the_box_hint(self):
        self.llm = FakeLLM("The phi index is a rainfall rate [1].\nFollow-ups:\n"
                           "- How is the phi index found?\n- What is the W index?")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            self.assertEqual(app.chat_input[0].placeholder, "Ask a doubt about this course")
            self.assertEqual(self.tab_scripts(app), [])  # nothing to fill in yet
            self.ask(app, "What is the phi index rainfall rate?")
            self.assertEqual(self.tab_scripts(app), [chat_page.TAB_ACCEPTS])  # Tab fills the box
            self.assertNotIn("Follow-ups", self.markdown(app))
            self.assertIn("Ask next:", [c.value for c in app.caption])
            self.assertEqual([b.label for b in app.main.button],
                             ["How is the phi index found?", "What is the W index?"])
            self.assertEqual(app.chat_input[0].placeholder, "Try: How is the phi index found?")
            self.click(app, "What is the W index?")
        self.assertIn("What is the W index?", [m.value for m in app.markdown])  # asked as the student
        self.assertIn("<question>\nWhat is the W index?\n</question>", self.llm.sent[-1][1])

    def test_no_suggestions_after_a_refusal(self):
        self.llm = FakeLLM("OFF_TOPIC")
        app = self.start()
        self.ask(app, "What is the time complexity of quicksort?")
        self.assertEqual(len(app.main.button), 0)
        self.assertEqual(app.chat_input[0].placeholder, "Ask a doubt about this course")
        self.assertEqual(self.tab_scripts(app), [])

    def tab_scripts(self, app):
        return [h.proto.body for h in app.get("html") if "preppathTabAccepts" in h.proto.body]

    def test_the_tab_script_holds_no_answer_text(self):
        # It reads the suggestion from the box when Tab is pressed; model text never enters it.
        script = chat_page.TAB_ACCEPTS
        self.assertIn('startsWith("Try: ")', script)
        self.assertIn("box.placeholder.slice(5)", script)
        self.assertNotIn("innerHTML", script)



EMAIL = "teststudent9@iitk.ac.in"
PASSWORD = "a long test password 7"


class LoginTestCase(AppTestCase):
    """Logged-in mode with stand-ins for Supabase; no tests of its own."""

    def setUp(self):
        self.accounts, self.store = FakeAccounts(), FakeStore(cap=3)
        super().setUp()
        self.patch(accounts.SupabaseAccounts, "connect", lambda *args: self.accounts)
        self.patch(store, "SupabaseStore", self.store_for)

    def store_for(self, client, guest_key=None):
        self.store.guest_key = guest_key  # like the real store: the guest's chats only
        return self.store

    def environment(self):
        return {"PREPPATH_NO_LOGIN": "", "SUPABASE_URL": "https://example.supabase.co",
                "SUPABASE_PUBLISHABLE_KEY": "test-publishable-key"}

    def log_in(self, app, username="TestStudent9", password=PASSWORD):
        app.text_input[0].input(username)
        app.text_input[1].input(password)
        self.click(app, "Log in")


class LoginTest(LoginTestCase):

    def test_the_chat_needs_a_login_and_the_privacy_notice_is_shown(self):
        app = self.start()
        self.assertEqual([t.label for t in app.tabs],
                         ["Log in", "New account or forgot password", "Privacy"])
        self.assertEqual(len(app.chat_input), 0)
        text = self.markdown(app)
        self.assertIn("What PrepPath stores", text)
        self.assertIn("never stores or logs it", text)
        self.assertIn("your mastery of each topic", text)
        self.assertIn("on servers in Tokyo, Japan", text)
        self.assertIn("nothing is sent to an AI provider", text)
        self.assertIn("Do not use your IITK password", app.warning[0].value)

    def test_new_account_by_emailed_code(self):
        app = self.start()
        app.text_input(key="code_username").input(EMAIL.upper())
        self.click(app, "Email me a code")
        self.assertEqual(self.accounts.sent, [EMAIL])
        self.assertIn(f"Code sent to {EMAIL}", app.success[0].value)
        app.text_input[2].input(CODE)
        app.text_input[3].input(PASSWORD)
        app.text_input[4].input(PASSWORD)
        self.click(app, "Set password and log in")
        self.assertEqual(self.accounts.passwords, {EMAIL: PASSWORD})
        self.assertEqual(self.store.students, ["teststudent9"])
        self.assertIn("Logged in as **teststudent9**", self.markdown(app))
        self.assertEqual(len(app.chat_input), 1)

    def test_code_and_password_mistakes_are_explained(self):
        app = self.start()
        app.text_input(key="code_username").input("someone@gmail.com")
        self.click(app, "Email me a code")
        self.assertIn("Other email addresses cannot make an account", app.error[0].value)
        self.assertEqual(self.accounts.sent, [])
        app.text_input(key="code_username").input("teststudent9")
        self.click(app, "Email me a code")
        for code, password, repeat, message in (
            ("12ab", PASSWORD, PASSWORD, "digits only"),
            (CODE, "short", "short", "at least 10 characters"),
            (CODE, PASSWORD, PASSWORD + "x", "two passwords are different"),
            ("999999", PASSWORD, PASSWORD, "wrong or has expired"),
        ):
            with self.subTest(message=message):
                app.text_input[2].input(code)
                app.text_input[3].input(password)
                app.text_input[4].input(repeat)
                self.click(app, "Set password and log in")
                self.assertIn(message, app.error[0].value)
        self.assertEqual(self.accounts.passwords, {})

    def test_wrong_passwords_lock_the_username_for_a_while(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        app = self.start()
        for _ in range(config.FAILED_LOGIN_LIMIT):
            self.log_in(app, password="wrong password!")
            self.assertIn("Wrong username or password", app.error[0].value)
        self.log_in(app)  # even the right password must wait now
        self.assertIn("Too many attempts for this username", app.error[0].value)
        self.assertIsNone(self.accounts.signed_in)

    def test_questions_count_against_the_daily_cap(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        self.store.cap = 1
        app = self.start()
        self.log_in(app)
        self.ask(app, "What is the diameter of a class A pan?")
        self.assertIn("1 of 1 questions used today.", [c.value for c in app.caption])
        self.ask(app, "What is the phi index?")
        self.assertIn("You have used all 1 questions for today", app.warning[0].value)
        students = [m for m in app.session_state["messages"][COURSE] if m["role"] == "student"]
        self.assertEqual(len(students), 1)  # the second question was not asked

    def test_each_answer_records_model_calls_and_times_never_the_question(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        self.llm = FakeLLM("The phi index is a rainfall rate [1].")
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0}):
            app = self.start()
            self.log_in(app)
            self.ask(app, "What is the phi index rainfall rate?")
            self.ask(app, "And its unit?")  # a follow-up: the search query is rewritten first
        (first_search, first_answer, first_calls), (_, _, second_calls) = self.store.answers
        self.assertEqual((first_calls, second_calls), (1, 2))
        self.assertTrue(all(isinstance(ms, int) and ms >= 0 for ms in (first_search, first_answer)))

    def test_without_ai_an_answer_makes_no_model_call(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        app = self.start()
        self.log_in(app)
        self.ask(app, "What is the diameter of a class A pan?")
        self.assertEqual([calls for _, _, calls in self.store.answers], [0])

    def test_two_replies_each_have_their_own_report_form(self):
        # each reply's form was keyed by its last source number, so a second reply crashed the page
        self.accounts.passwords[EMAIL] = PASSWORD
        app = self.start()
        self.log_in(app)
        self.ask(app, "What is the diameter of a class A pan?")
        self.ask(app, "What is the phi index?")
        self.assertEqual(len([t for t in app.text_area if t.label.startswith("What is wrong")]), 2)
        app.text_area[0].input("First reply is wrong")
        next(b for b in app.button if b.label == "Send report" and "report_1" in str(b.form_id)).click().run()
        self.ok(app)
        self.assertEqual([(q, n) for _, q, _, _, n in self.store.reports],
                         [("What is the diameter of a class A pan?", "First reply is wrong")])

    def test_report_a_reply(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        app = self.start()
        self.log_in(app)
        self.ask(app, "What is the diameter of a class A pan?")
        app.text_area[0].input("Wrong page")
        self.click(app, "Send report")
        ((course, question, reply, sources, note),) = self.store.reports
        self.assertEqual((course, question, note), (COURSE, "What is the diameter of a class A pan?",
                                                    "Wrong page"))
        self.assertTrue(reply.startswith("[pages]"))
        self.assertIn("evaporation.pdf, page 1", sources)
        self.assertIn("Reported. Thank you.", [c.value for c in app.caption])

    def test_search_failure_is_shown_and_logged_without_the_question(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        app = self.start()
        self.log_in(app)
        self.patch(self.searcher, "search", mock.Mock(side_effect=ConnectionError("down")))
        self.ask(app, "What is a secret question?")
        self.assertIn("Searching the course material failed", app.error[0].value)
        self.assertEqual(self.store.errors, [("search", "ConnectionError")])

    def test_database_failure_blocks_the_question(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        self.store.fail = True
        app = self.start()
        self.log_in(app)
        self.ask(app, "What is the phi index?")
        self.assertIn("database could not be reached", app.error[0].value)

    def test_log_out_and_expiry(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        app = self.start()
        self.log_in(app)
        self.click(app, "Log out")
        self.assertIsNone(self.accounts.signed_in)
        self.assertEqual(len(app.chat_input), 0)
        self.log_in(app)
        with mock.patch.object(config, "SESSION_IDLE_MINUTES", -1):
            app.run()
        self.assertIn("logged out after a quiet hour", app.info[0].value)
        self.assertIsNone(self.accounts.signed_in)
        self.log_in(app)
        self.accounts.alive = False  # e.g. the account was removed in Supabase
        app.run()
        self.assertIn("Your login ended", app.info[0].value)

    def test_missing_settings_keep_the_app_closed(self):
        with mock.patch.dict(os.environ, {"SUPABASE_URL": ""}):
            app = self.start()
        self.assertIn("Login is not set up", app.error[0].value)
        self.assertIn("SUPABASE_URL", app.error[0].value)
        self.assertEqual(len(app.chat_input), 0)


class AgentPageTest(AppTestCase):
    """Agentic Ask on the page (Phase 10e), with a scripted tool-calling model."""

    def publish(self):
        config.TOPICS_DIR.mkdir(parents=True)
        (config.TOPICS_DIR / f"{COURSE}_published.json").write_text(json.dumps({
            "topics": [{"course_code": COURSE, "topic_id": "t1", "name": "Infiltration", "unit": "Losses",
                        "pyq_weight": 0.7, "study_order": 1}],
            "questions": [{"course_code": COURSE, "question_id": "midsem-2024-q-1", "source": "pyq",
                           "exam_type": "midsem", "year": 2024, "number": "1", "marks": 5, "topic_ids": ["t1"],
                           "text": "Find the phi index of a storm."}],
        }), encoding="utf-8")

    def test_steps_are_shown_under_the_answer_and_kept_in_the_saved_chat(self):
        from preppath.chat import tools
        from tests.chat.fakes import FakeAgentLLM

        self.publish()
        self.patch(config, "AGENT_ENABLED", True)
        self.llm = FakeAgentLLM([[(tools.PAST_PAPERS, {"topic": "Infiltration"}),
                                  (tools.CALCULATE, {"expression": "(20 + 1) / 4"})],
                                 "It came in midsem 2024 [7]; T is 5.25 years [1]."])
        app = self.start()
        self.ask(app, "Was the phi index asked in past papers?")
        steps = [c.value for c in app.caption if c.value.startswith("Steps: ")]
        # escaped, so Markdown shows it as typed: (20 + 1) / 4 = 5.25
        self.assertEqual(steps, [r"Steps: Past papers: Infiltration · Calculated: \(20 \+ 1\) / 4 = 5.25"])
        text = self.markdown(app)
        self.assertIn("PrepPath past papers: Infiltration", text)
        session = self.llm.sessions[0]
        self.assertIn("Find the phi index of a storm.", session.responses[0][0][1]["passages"][0]["text"])
        saved = json.loads(config.LAPTOP_STUDY_FILE.read_text(encoding="utf-8"))["chats"]
        self.assertEqual(saved[0]["messages"][1]["steps"],
                         ["Past papers: Infiltration", "Calculated: (20 + 1) / 4 = 5.25"])

    def test_off_no_steps_and_no_topics_read_for_tools(self):
        from tests.chat.fakes import FakeAgentLLM

        self.patch(config, "AGENT_ENABLED", False)
        self.publish()
        self.llm = FakeAgentLLM(["never"], answer="The phi index is a rainfall rate [1].")
        app = self.start()
        self.ask(app, "What is the phi index rainfall rate?")
        self.assertEqual(self.llm.sessions, [])
        self.assertFalse([c.value for c in app.caption if c.value.startswith("Steps: ")])
        self.assertNotIn("course_rows", app.session_state)

    def test_an_error_after_a_tool_keeps_the_steps(self):
        from preppath.chat import tools
        from preppath.chat.llm import LLMError
        from tests.chat.fakes import FakeAgentLLM

        self.patch(config, "AGENT_ENABLED", True)
        self.llm = FakeAgentLLM([[(tools.CALCULATE, {"expression": "2 * 3"})], LLMError("The AI service is busy.")])
        app = self.start()
        self.ask(app, "What is the phi index rainfall rate?")
        self.assertIn("The AI service is busy.", [e.value for e in app.error])
        reply = app.session_state["messages"][COURSE][-1]["reply"]
        self.assertEqual(reply.steps, ["Calculated: 2 * 3 = 6"])


class SavedChatsTest(AppTestCase):
    """Saved Ask chats in the side panel (laptop mode: the local study file)."""

    def setUp(self):
        super().setUp()
        self.llm = FakeLLM("The phi index is a rainfall rate [1].")
        thresholds = mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0})
        thresholds.start()
        self.addCleanup(thresholds.stop)

    def chats(self, app):
        return [b.label for b in app.sidebar.button if b.key and b.key.startswith("chat_")]

    def test_chats_are_saved_listed_reopened_and_kept_for_the_next_visit(self):
        app = self.start()
        self.assertIn("Your chats will appear here.", [c.value for c in app.sidebar.caption])
        self.ask(app, "What is the phi index rainfall rate?")
        self.assertEqual(self.chats(app), ["XY101 · What is the phi index rainfall rate?"])
        app.sidebar.button(key="new_chat").click().run()
        self.ok(app)
        self.assertEqual(app.session_state["messages"][COURSE], [])
        self.assertEqual(app.chat_input[0].placeholder, "Ask a doubt about this course")
        self.ask(app, "What is a confined aquifer?")
        self.assertEqual(self.chats(app), ["XY101 · What is a confined aquifer?",
                                           "XY101 · What is the phi index rainfall rate?"])  # newest first

        app.sidebar.button(key="chat_1").click().run()  # the first chat, from the file
        self.ok(app)
        self.assertEqual([m["text"] for m in app.session_state["messages"][COURSE]],
                         ["What is the phi index rainfall rate?", "The phi index is a rainfall rate [1]."])
        self.assertIn("\\[1\\] infiltration.pdf, page 4", self.markdown(app))  # its sources, still linked
        self.llm.rewrite = "PREVIOUS: Explain the phi index more simply."
        self.ask(app, "explain that more simply")  # the thread goes on from the saved answer
        self.assertIn("<previous_answer>\nThe phi index is a rainfall rate [1].\n</previous_answer>",
                      self.llm.sent[-1][1])
        self.assertIn("rainfall rate above which all rainfall becomes runoff", self.llm.sent[-1][1])
        self.assertEqual(len(self.chats(app)), 2)  # the same chat, now the newest
        self.assertEqual(self.chats(app)[0], "XY101 · What is the phi index rainfall rate?")

        again = self.start()  # a new visit: the chats are still there, and Ask starts empty
        self.assertEqual(len(self.chats(again)), 2)
        self.assertEqual(again.session_state["messages"][COURSE], [])

    def test_opening_a_chat_from_another_page_goes_to_ask(self):
        app = self.start()
        self.ask(app, "What is the phi index rainfall rate?")
        other = self.start(page="Today's plan")
        other.sidebar.button(key="chat_1").click().run()
        self.ok(other)
        self.assertEqual(other.session_state["page"], "Ask")
        self.assertEqual(other.selectbox[0].value, COURSE)
        self.assertEqual(len(other.session_state["messages"][COURSE]), 2)

    def test_delete_a_chat(self):
        app = self.start()
        self.ask(app, "What is the phi index rainfall rate?")
        app.sidebar.button(key="delete_chat_1").click().run()
        self.ok(app)
        self.assertEqual(self.chats(app), [])
        self.assertEqual(app.session_state["messages"][COURSE], [])  # it was open: Ask starts afresh
        self.ask(app, "What is a confined aquifer?")
        self.assertEqual(self.chats(app), ["XY101 · What is a confined aquifer?"])  # a new chat, not the deleted one

    def test_titles_stay_plain_text(self):
        app = self.start()
        self.ask(app, "What is [here](http://evil.example) **now**?")
        self.assertEqual(self.chats(app), [r"XY101 · What is \[here\]\(http://evil.example\) \*\*now\*\*?"])


GUEST_PASSWORD = "a shared guest password 3"
GUEST_EMAIL = "guest@iitk.ac.in"


class GuestLoginTest(LoginTestCase):
    """The shared guest account: details filled in, no code, each browser's chats its own."""

    def setUp(self):
        super().setUp()
        self.accounts.passwords[GUEST_EMAIL] = GUEST_PASSWORD
        self.llm = FakeLLM("The phi index is a rainfall rate [1].")
        self.cookie = None  # the key this browser keeps; None: a new browser, which keeps the offered one
        self.answered = True  # False: the browser has not sent its key yet
        self.patch(login_page, "browser_guest_key",
                   lambda offered: (self.cookie or offered) if self.answered else None)

    def environment(self):
        return {**super().environment(), config.GUEST_PASSWORD_SETTING: GUEST_PASSWORD}

    def guest_log_in(self, app):
        self.click(app, "Log in as guest")

    def test_the_guest_tab_has_the_details_filled_in(self):
        app = self.start()
        self.assertEqual([t.label for t in app.tabs],
                         ["Log in", "Guest", "New account or forgot password", "Privacy"])
        username, password = app.text_input[2], app.text_input[3]
        self.assertEqual((username.value, password.value), ("guest", GUEST_PASSWORD))
        self.assertTrue(username.disabled and password.disabled)
        self.guest_log_in(app)
        self.assertIn("Logged in as **guest**", self.markdown(app))
        self.assertIn(login_page.GUEST_NOTE, [c.value for c in app.sidebar.caption])
        self.assertTrue(guest.valid_key(self.store.guest_key))
        self.assertEqual(app.session_state["guest_key"], self.store.guest_key)
        self.assertEqual(len(app.chat_input), 1)

    def test_without_the_setting_there_is_no_guest_tab(self):
        with mock.patch.dict(os.environ, {config.GUEST_PASSWORD_SETTING: ""}):
            app = self.start()
        self.assertNotIn("Guest", [t.label for t in app.tabs])

    def test_each_browser_sees_only_its_own_guest_chats(self):
        first = self.start()
        self.guest_log_in(first)
        self.ask(first, "What is the phi index rainfall rate?")
        first_key = first.session_state["guest_key"]
        self.assertEqual([c["guest_key"] for c in self.store.chats], [first_key])

        second = self.start()  # another visitor's browser: no cookie, a new key
        self.guest_log_in(second)
        self.assertNotEqual(second.session_state["guest_key"], first_key)
        self.assertIn("Your chats will appear here.", [c.value for c in second.sidebar.caption])
        self.assertIsNone(self.store.conversation(1))
        self.store.delete_conversation(1)  # another guest cannot delete it either
        self.assertEqual(len(self.store.chats), 1)

        self.cookie = first_key  # the first visitor comes back in the same browser
        again = self.start()
        self.guest_log_in(again)
        self.assertEqual(again.session_state["guest_key"], first_key)
        self.assertEqual([b.label for b in again.sidebar.button if b.key and b.key.startswith("chat_")],
                         ["XY101 · What is the phi index rainfall rate?"])

    def test_until_the_browser_sends_its_key_no_guest_chats_are_read(self):
        self.store.chats = [{"id": 1, "course_code": COURSE, "title": "another guest's chat", "messages": [],
                             "updated_at": "2026-12-06T10:00:00+00:00", "guest_key": "k" * 32}]
        self.answered = False
        app = self.start()
        self.guest_log_in(app)
        self.assertIn(login_page.GUEST_WAIT, [c.value for c in app.caption])
        self.assertNotIn("another guest's chat", str([b.label for b in app.sidebar.button]))
        self.assertNotIn("guest_key", app.session_state)
        self.assertEqual(len(app.chat_input), 0)
        self.answered = True  # the browser answers: the app goes on with its own (new) key
        app.run()
        self.ok(app)
        self.assertIn("Logged in as **guest**", self.markdown(app))
        self.assertEqual(app.session_state["guest_key"], app.session_state["guest_offered"])
        self.assertIn("Your chats will appear here.", [c.value for c in app.sidebar.caption])

    def test_no_code_email_for_the_guest_and_no_lock(self):
        app = self.start()
        app.text_input(key="code_username").input("guest")
        self.click(app, "Email me a code")
        self.assertIn("Use the Guest tab", app.error[0].value)
        self.assertEqual(self.accounts.sent, [])
        for _ in range(config.FAILED_LOGIN_LIMIT + 1):
            self.log_in(app, username="guest", password="wrong password!")
            self.assertIn("Wrong username or password", app.error[0].value)
        self.guest_log_in(app)  # wrong tries never lock the visitors out
        self.assertIn("Logged in as **guest**", self.markdown(app))

    def test_the_guest_key_outlives_logging_out_in_the_same_browser_session(self):
        app = self.start()
        self.guest_log_in(app)
        key = app.session_state["guest_key"]
        self.click(app, "Log out")
        self.guest_log_in(app)
        self.assertEqual(app.session_state["guest_key"], key)

    def test_students_have_no_guest_key(self):
        self.accounts.passwords[EMAIL] = PASSWORD
        app = self.start()
        self.log_in(app)
        self.assertIsNone(self.store.guest_key)
        self.assertNotIn("guest_key", app.session_state)


class SavedChatsLoginTest(LoginTestCase):
    def setUp(self):
        super().setUp()
        self.accounts.passwords[EMAIL] = PASSWORD
        self.llm = FakeLLM("The phi index is a rainfall rate [1].")

    def test_chats_are_in_the_database_and_back_after_logging_in_again(self):
        app = self.start()
        self.log_in(app)
        self.ask(app, "What is the phi index rainfall rate?")
        saved = self.store.chats[0]
        self.assertEqual((saved["course_code"], saved["title"]), (COURSE, "What is the phi index rainfall rate?"))
        self.assertEqual([m["role"] for m in saved["messages"]], ["student", "assistant"])
        self.click(app, "Log out")
        for key in ("chat_list", "chat_ids", "ask_course"):
            self.assertNotIn(key, app.session_state)  # nothing of theirs is left in the browser session
        self.log_in(app)
        self.assertEqual([b.label for b in app.sidebar.button if b.key and b.key.startswith("chat_")],
                         ["XY101 · What is the phi index rainfall rate?"])
        app.sidebar.button(key="chat_1").click().run()
        self.assertIn("The phi index is a rainfall rate", self.markdown(app))

    def test_a_failed_save_never_stops_the_chat(self):
        self.store.save_conversation = mock.Mock(side_effect=store.StoreError("down"))
        app = self.start()
        self.log_in(app)
        self.ask(app, "What is the phi index rainfall rate?")
        self.assertIn("The phi index is a rainfall rate", self.markdown(app))
        self.assertIn("This chat could not be saved", app.warning[0].value)
        self.assertIn(("chat_save", "StoreError"), self.store.errors)

    def test_without_the_saved_chats_table_the_side_panel_says_so(self):
        self.store.conversations = mock.Mock(side_effect=store.StoreError("down"))
        app = self.start()
        self.log_in(app)
        self.assertIn("Saved chats are not available right now.", [c.value for c in app.sidebar.caption])
        self.ask(app, "What is the phi index rainfall rate?")
        self.assertIn("The phi index is a rainfall rate", self.markdown(app))


if __name__ == "__main__":
    unittest.main()
