import json
import unittest
from unittest import mock

from preppath import config
from preppath.chat import history
from preppath.chat.chat import ANSWER, ERROR, GENERAL, Reply
from preppath.chat.search import Passage


def passage(name="L15.pdf", page=2, text="Return period T = (N + 1) / m."):
    return Passage("c1", f"CE361/{name}", name, page, "Return period", text, "drive-1", ["ocr"],
                   dense_score=0.5, rerank_score=3.0)


def chat():
    first = Reply(ANSWER, "T is the return period [1].", [passage()], "what is return period", 3.0,
                  check_pages=[passage()], follow_ups=["What is risk?"])
    second = Reply(GENERAL, "El Nino warms the Pacific.", [passage("L3.pdf", 16)], again=True)
    return [
        {"role": "student", "text": "what is return period", "label": None},
        {"role": "assistant", "text": first.text, "reply": first, "question": "what is return period",
         "level": None, "reported": True},
        {"role": "student", "text": "and el nino?", "label": "Hint"},
        {"role": "assistant", "text": second.text, "reply": second, "question": "and el nino?", "level": 1},
    ]


class HistoryTest(unittest.TestCase):
    def test_a_chat_comes_back_as_it_was_after_json(self):
        saved = json.loads(json.dumps(history.to_saved(chat())))  # as the database returns it
        back = history.from_saved(saved)
        self.assertEqual([m["role"] for m in back], ["student", "assistant", "student", "assistant"])
        self.assertEqual(back[2], {"role": "student", "text": "and el nino?", "label": "Hint"})
        first, second = back[1], back[3]
        self.assertEqual((first["reply"].kind, first["text"], first["question"], first["level"], first["reported"]),
                         (ANSWER, "T is the return period [1].", "what is return period", None, True))
        self.assertEqual(first["reply"].follow_ups, ["What is risk?"])
        self.assertEqual(first["reply"].search_query, "what is return period")
        self.assertEqual([p.source for p in first["reply"].passages], ["L15.pdf, page 2"])
        self.assertEqual(first["reply"].passages[0].link, "https://drive.google.com/file/d/drive-1/view")
        self.assertEqual(first["reply"].passages[0].quality, ["ocr"])
        self.assertEqual([p.source for p in first["reply"].check_pages], ["L15.pdf, page 2"])
        self.assertEqual((second["reply"].kind, second["reply"].again, second["level"]), (GENERAL, True, 1))

    def test_only_the_last_reply_keeps_its_pages_text(self):
        saved = history.to_saved(chat())
        self.assertEqual(saved[1]["passages"][0]["text"], "")  # where the page is, enough for the source
        self.assertEqual(saved[3]["passages"][0]["text"], "Return period T = (N + 1) / m.")  # for a follow-up
        self.assertNotIn("dense_score", saved[3]["passages"][0])

    def test_an_error_reply_is_not_the_last_answer(self):
        messages = chat() + [{"role": "student", "text": "more", "label": None},
                             {"role": "assistant", "text": "busy", "reply": Reply(ERROR, "busy", []),
                              "question": "more", "level": None}]
        saved = history.to_saved(messages)
        self.assertEqual(saved[3]["passages"][0]["text"], "Return period T = (N + 1) / m.")
        self.assertEqual(history.from_saved(saved)[-1]["reply"].kind, ERROR)

    def test_a_long_chat_keeps_its_last_messages(self):
        with mock.patch.object(config, "CHAT_SAVED_MESSAGES", 2):
            saved = history.to_saved(chat())
        self.assertEqual([m["text"] for m in saved], ["and el nino?", "El Nino warms the Pacific."])

    def test_title_is_the_start_of_the_first_question(self):
        self.assertEqual(history.title(chat()), "what is return period")
        long = [{"role": "student", "text": "why\n  " + "x" * 100, "label": None}]
        made = history.title(long)
        self.assertEqual(len(made), config.CHAT_TITLE_CHARS)
        self.assertTrue(made.startswith("why x") and made.endswith("…"))
        self.assertEqual(history.title([]), "Chat")

    def test_reading_is_forgiving(self):
        self.assertEqual(history.from_saved(None), [])
        self.assertEqual(history.from_saved("not a list"), [])
        back = history.from_saved([1, {"role": "system", "text": "x"}, {"role": "assistant", "text": 5,
                                   "passages": [{"page": "two"}, "x"], "level": "high", "follow_ups": [1, "ok"]}])
        self.assertEqual(len(back), 1)
        reply = back[0]["reply"]
        self.assertEqual((reply.kind, reply.text, back[0]["level"], reply.follow_ups), (ERROR, "", None, ["ok"]))
        self.assertEqual((reply.passages[0].page, reply.passages[0].name), (0, ""))


if __name__ == "__main__":
    unittest.main()
