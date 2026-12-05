"""Agentic Ask (Phase 10d): the tool loop in preppath/chat/chat.py, with a scripted model."""

import types
import unittest
from unittest import mock

from preppath import config
from preppath.chat import llm as llm_module
from preppath.chat import chat as chat_module
from preppath.chat import prompt, tools
from preppath.chat.chat import ANSWER, ERROR, GENERAL, Chat
from preppath.chat.llm import CountedLLM, LLMError
from preppath.chat.search import RERANKED, Searcher
from tests.chat.fakes import COLLECTION, COURSE, FakeAgentLLM, FakeLLM, FakeReranker, make_index

TOPICS = [{"course_code": COURSE, "topic_id": "groundwater", "name": "Groundwater"}]
QUESTIONS = [{"course_code": COURSE, "question_id": "endsem-2023-a-q-2", "source": "pyq", "exam_type": "endsem",
              "year": "2023", "number": "2", "marks": 10.0, "topic_ids": ["groundwater"],
              "text": "State Darcy's law and its limits."}]
QUESTION = "What is the phi index rainfall rate?"


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())

    def chat(self, model, agent=True, **extra):
        return Chat(self.searcher, COURSE, model, RERANKED, 0.0, agent=agent,
                    topics=TOPICS, questions=QUESTIONS, **extra)

    def test_off_is_ask_as_before(self):
        model = FakeAgentLLM(["never used"], answer="The phi index is a rainfall rate [1].")
        reply = self.chat(model, agent=False).reply(QUESTION)
        self.assertEqual((reply.kind, reply.steps, model.sessions), (ANSWER, [], []))
        system, _ = model.sent[-1]
        self.assertNotIn("Tools:", system)

    def test_the_switch_decides_by_default_and_a_model_without_tools_is_never_asked_for_them(self):
        with mock.patch.object(config, "AGENT_ENABLED", False):
            model = FakeAgentLLM(["never used"], answer="It is a rate [1].")
            self.assertEqual(Chat(self.searcher, COURSE, model).reply(QUESTION).kind, ANSWER)
            self.assertEqual(model.sessions, [])
        with mock.patch.object(config, "AGENT_ENABLED", True):
            model = FakeAgentLLM(["It is a rate [1]."])
            self.assertEqual(Chat(self.searcher, COURSE, model).reply(QUESTION).kind, ANSWER)
            self.assertEqual(len(model.sessions), 1)
        plain = FakeLLM("It is a rate [1].")  # no agent(): today's model
        self.assertEqual(self.chat(plain).reply(QUESTION).kind, ANSWER)
        self.assertFalse(self.chat(plain).uses_tools())
        self.assertFalse(hasattr(CountedLLM(plain), "agent"))
        self.assertTrue(hasattr(CountedLLM(FakeAgentLLM()), "agent"))

    def test_an_answer_at_once_costs_one_turn(self):
        model = FakeAgentLLM(["The phi index is a rainfall rate [1]."])
        reply = self.chat(model).reply(QUESTION)
        self.assertEqual((reply.kind, reply.steps), (ANSWER, []))
        session = model.sessions[0]
        self.assertEqual((session.finals, session.responses), ([False], []))
        self.assertIn("Tools:", session.system)
        self.assertIn('<passage number="1"', session.prompt)
        self.assertEqual([t["name"] for t in session.tools], [tools.SEARCH, tools.CALCULATE, tools.PAST_PAPERS])

    def test_calculate_then_answer(self):
        model = FakeAgentLLM([[(tools.CALCULATE, {"expression": "1 - (1 - 1/25)^10"})],
                              "The risk is 0.335 [1]."])
        reply = self.chat(model).reply(QUESTION)
        self.assertEqual(reply.kind, ANSWER)
        self.assertEqual(reply.steps, ["Calculated: 1 - (1 - 1/25)^10 = 0.335167"])
        (name, response), = model.sessions[0].responses[0]
        self.assertEqual(name, tools.CALCULATE)
        self.assertAlmostEqual(response["result"], 0.335167, places=5)
        self.assertEqual(model.sessions[0].finals, [False, False])

    def test_new_passages_are_numbered_after_the_others_and_can_be_cited(self):
        with mock.patch.object(config, "CHAT_PASSAGES", 2):
            first = self.chat(FakeLLM("x")).prepare("Darcy's law hydraulic conductivity")
            model = FakeAgentLLM([[(tools.SEARCH, {"query": "class A pan diameter"})], "The pan is 1220 mm [3]."])
            reply = self.chat(model).reply("Darcy's law hydraulic conductivity")
        found = model.sessions[0].responses[0][0][1]["passages"]
        self.assertEqual(found[0]["number"], len(first.passages) + 1)
        self.assertEqual(reply.kind, ANSWER)
        self.assertEqual(reply.passages[0].heading, "Pan evaporation")  # [3] is the new passage
        self.assertEqual(reply.text, "The pan is 1220 mm [1].")
        self.assertEqual(reply.steps, ["Searched again: class A pan diameter"])

    def test_past_papers_can_be_cited_but_are_not_a_page_of_the_material(self):
        model = FakeAgentLLM([[(tools.PAST_PAPERS, {"topic": "groundwater"})], "It came in endsem 2023 [6]."])
        reply = self.chat(model).reply("Was Darcy's law asked in past papers?")
        self.assertEqual([p.source for p in reply.passages], ["PrepPath past papers: Groundwater"])
        self.assertEqual(reply.steps, ["Past papers: Groundwater"])
        model = FakeAgentLLM([[(tools.PAST_PAPERS, {"topic": "groundwater"})],
                              f"{prompt.GENERAL}\nIt is a common question."])
        reply = self.chat(model).reply("Was Darcy's law asked in past papers?")
        self.assertEqual(reply.kind, GENERAL)
        self.assertNotIn(tools.PAST_PAPERS_PATH, [p.path for p in reply.passages])

    def test_the_cap_switches_the_tools_off_for_the_last_turn(self):
        calls = [[(tools.CALCULATE, {"expression": f"{n} + 1"})] for n in range(config.AGENT_MAX_STEPS)]
        model = FakeAgentLLM([*calls, "Done: 3 [1]."])
        reply = self.chat(model).reply(QUESTION)
        session = model.sessions[0]
        self.assertEqual(session.finals, [False] * config.AGENT_MAX_STEPS + [True])
        self.assertEqual(len(session.responses), config.AGENT_MAX_STEPS)
        self.assertEqual(len(reply.steps), config.AGENT_MAX_STEPS)
        self.assertEqual(reply.kind, ANSWER)

    def test_a_model_still_asking_after_the_cap_gets_no_more_tools(self):
        calls = [[(tools.CALCULATE, {"expression": "1 + 1"})]] * (config.AGENT_MAX_STEPS + 2)
        model = FakeAgentLLM(calls)
        reply = self.chat(model).reply(QUESTION)
        self.assertEqual(len(model.sessions[0].responses), config.AGENT_MAX_STEPS)
        self.assertEqual(len(model.sessions[0].finals), config.AGENT_MAX_STEPS + 1)
        self.assertEqual((reply.kind, reply.text), (ERROR, chat_module.AGENT_EMPTY))  # not a refusal

    def test_too_many_calls_in_one_turn(self):
        many = [(tools.CALCULATE, {"expression": f"{n} * 2"}) for n in range(config.AGENT_CALLS_PER_TURN + 2)]
        model = FakeAgentLLM([many, "Answer [1]."])
        reply = self.chat(model).reply(QUESTION)
        results = model.sessions[0].responses[0]
        self.assertEqual(len(results), len(many))  # every call gets a response
        self.assertEqual(sum("result" in r for _, r in results), config.AGENT_CALLS_PER_TURN)
        self.assertIn("Too many", results[-1][1]["error"])
        self.assertEqual(len(reply.steps), config.AGENT_CALLS_PER_TURN)

    def test_a_failing_tool_goes_back_to_the_model(self):
        model = FakeAgentLLM([[(tools.CALCULATE, {"expression": "__import__('os')"}), ("drop_tables", {})],
                              "The rate is 2 [1]."])
        reply = self.chat(model).reply(QUESTION)
        (_, bad), (_, unknown) = model.sessions[0].responses[0]
        self.assertIn("error", bad)
        self.assertIn("no tool", unknown["error"])
        self.assertEqual((reply.kind, reply.steps), (ANSWER, []))

    def test_an_error_mid_loop_is_an_error_reply_with_the_steps_so_far(self):
        model = FakeAgentLLM([[(tools.CALCULATE, {"expression": "2 * 3"})],
                              LLMError("The AI service is busy right now. Try again in a minute.")])
        reply = self.chat(model).reply(QUESTION)
        self.assertEqual((reply.kind, reply.steps), (ERROR, ["Calculated: 2 * 3 = 6"]))
        self.assertIn("busy", reply.text)

    def test_text_before_tool_calls_is_kept_apart_from_the_answer(self):
        model = FakeAgentLLM([["Let me work it out.", (tools.CALCULATE, {"expression": "2 * 3"})], "It is 6 [1]."])
        pieces = list(self.chat(model).stream(self.chat(model).prepare(QUESTION)))
        self.assertEqual(pieces[:2], ["Let me work it out.", "\n\n"])

    def test_every_turn_is_counted(self):
        counted = CountedLLM(FakeAgentLLM([[(tools.CALCULATE, {"expression": "2 * 3"})], "It is 6 [1]."]))
        self.chat(counted).reply(QUESTION)
        self.assertEqual(counted.calls, 2)

    def test_talk_about_tools_is_left_out_of_the_answer(self):
        # Seen on the deployed app: "Using the calculate tool:" in an answer that used none.
        model = FakeAgentLLM(["Using the calculate tool:\n(0.96)^10 = 0.66483, so the risk is 0.335 [1]."])
        reply = self.chat(model).reply(QUESTION)
        self.assertEqual((reply.kind, reply.steps), (ANSWER, []))
        self.assertEqual(reply.text, "(0.96)^10 = 0.66483, so the risk is 0.335 [1].")
        self.assertIn("Do not mention the tools", model.sessions[0].system)

    def test_hint_and_again_modes_get_the_tools_too(self):
        model = FakeAgentLLM(["A hint [1]."])
        self.chat(model).reply(QUESTION, hint_level=1)
        self.assertIn(prompt.HINT_LEVELS[1], model.sessions[0].system)
        self.assertIn("Tools:", model.sessions[0].system)


class ToolTalkTest(unittest.TestCase):
    def test_phrases_and_sentences_about_tools_are_cut(self):
        cases = {
            "Using the calculate tool:\n(0.96)^10 = 0.66483": "\n(0.96)^10 = 0.66483",
            "We compute this using the calculate tool: (0.96)^10": "We compute this: (0.96)^10",
            "Using the calculator tool, the risk is 0.335.": "The risk is 0.335.",
            "The result (using the calculate tool) is 0.335.": "The result is 0.335.",
            "With the `search_course` tool I found it [3].": "I found it [3].",
            "I used the search_course tool to find the table. The table gives 5 m [3].": "The table gives 5 m [3].",
            "Step 1\n\nUsing the `calculate` tool:\n\n0.96^10 = 0.66": "Step 1\n\n0.96^10 = 0.66",
            "Let me use the calculate tool:\n0.96^10 = 0.66": "\n0.96^10 = 0.66",
        }
        for text, expected in cases.items():
            self.assertEqual(chat_module.without_tool_talk(text), expected, text)

    def test_calculators_and_methods_are_not_tool_talk(self):
        for text in ("A scientific calculator gives 0.335.", "Using a calculator, 0.96^10 = 0.66.",
                     "We use the rational method here. Q = CIA/3.6.", "I used Darcy's law [1].",
                     "Search the past papers for this topic.", "Tools such as a rain gauge measure it."):
            self.assertEqual(chat_module.without_tool_talk(text), text)


class GeminiAgentTest(unittest.TestCase):
    """The Gemini session, with a stand-in client (the real calls were checked in 10a)."""

    def make(self, turns):
        from google.genai import types as gtypes

        gemini = llm_module.GeminiLLM.__new__(llm_module.GeminiLLM)
        gemini.model, gemini.sleep, gemini.sent = "m", (lambda _: None), []

        def generate(**kwargs):
            gemini.sent.append(kwargs)
            outcome = turns.pop(0)
            if isinstance(outcome, int):
                from google.genai import errors
                raise errors.APIError(outcome, {"error": {"message": "x"}})
            for parts in outcome:
                yield types.SimpleNamespace(candidates=[types.SimpleNamespace(
                    content=gtypes.Content(role="model", parts=parts))])

        gemini._client = types.SimpleNamespace(models=types.SimpleNamespace(generate_content_stream=generate))
        return gemini, gtypes

    def test_a_call_then_an_answer_sends_the_model_turn_back_unchanged(self):
        from google.genai import types as gtypes

        call = gtypes.Part(function_call=gtypes.FunctionCall(name="calculate", args={"expression": "2 * 3"}),
                           thought_signature=b"sig")
        empty = gtypes.Part(text="", thought_signature=b"sig2")
        gemini, _ = self.make([[[call], [empty]], [[gtypes.Part(text="It is ")], [gtypes.Part(text="6 [1].")]]])
        session = gemini.agent("SYSTEM", "PROMPT", tools.declarations(["Groundwater"]))
        self.assertEqual(list(session.stream()), [])
        self.assertEqual([(c.name, c.args) for c in session.calls], [("calculate", {"expression": "2 * 3"})])
        session.respond([("calculate", {"result": 6.0})])
        self.assertEqual(list(session.stream(final=True)), ["It is ", "6 [1]."])
        self.assertEqual(session.calls, [])
        first, second = gemini.sent
        settings = first["config"]
        self.assertEqual(settings.system_instruction, "SYSTEM")
        self.assertEqual([d.name for d in settings.tools[0].function_declarations],
                         [tools.SEARCH, tools.CALCULATE, tools.PAST_PAPERS])
        self.assertTrue(settings.automatic_function_calling.disable)
        self.assertEqual(settings.tool_config.function_calling_config.mode, "AUTO")
        self.assertIsNone(second["config"].tools)  # the last turn gets no tools at all
        user, model_turn, results = second["contents"]
        self.assertEqual(model_turn.parts, [call, empty])  # signatures and the empty part kept
        self.assertEqual(results.parts[0].function_response.response, {"result": 6.0})
        self.assertEqual(results.parts[-1].text, prompt.TOOLS_DONE)
        self.assertEqual(len(session.contents[-1].parts), 1)  # the note is not kept

    def test_busy_is_asked_again_and_other_errors_are_plain_messages(self):
        from google.genai import types as gtypes

        gemini, _ = self.make([503, [[gtypes.Part(text="ok")]]])
        self.assertEqual(list(gemini.agent("s", "p", []).stream()), ["ok"])
        gemini, _ = self.make([429])
        with self.assertRaisesRegex(LLMError, "free limit"):
            list(gemini.agent("s", "p", []).stream())


if __name__ == "__main__":
    unittest.main()
