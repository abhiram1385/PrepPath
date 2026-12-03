"""Model comparison: question file, scoring, the comparison run and its report.

Fakes stand in for the models and Qdrant runs in memory or in a temp folder, so
no model is downloaded and nothing under data/ is touched.
"""

import contextlib
import csv
import io
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

import numpy as np
from qdrant_client import QdrantClient

from preppath import config
from preppath.index import compare, embed
from preppath.index.chunk_store import ChunkStore
from preppath.index.compare import Question, QuestionFileError
from preppath.index.models import Chunk
from preppath.ingest.pipeline import CourseFiles
from scripts import compare_models
from tests.index.fakes import FakeEmbedder

PAGES = {
    ("C/infiltration.pdf", 1): "Horton equation infiltration capacity decays with time",
    ("C/infiltration.pdf", 2): "Phi index average infiltration rate of a storm",
    ("C/hydrograph.pdf", 1): "Unit hydrograph direct runoff from one centimetre of rain",
    ("C/hydrograph.pdf", 2): "S curve hydrograph from a long uniform rainfall",
    ("C/evaporation.pdf", 1): "Evaporation from a lake measured with a class A pan",
}


def make_chunks(course="C1"):
    chunks = []
    for position, ((path, page), text) in enumerate(PAGES.items()):
        chunks.append(Chunk(
            chunk_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{course}/{path}/{page}")),
            course_code=course, drive_id=f"d-{path}", sha256="h", path=path,
            name=path.split("/")[-1], page=page, position=position, heading="",
            text=text, doc_type="slides", exam_type="", year="",
        ))
    return chunks


def question(text, file, pages, row=2, source="paper"):
    return Question(row, text, file, tuple(pages), source)


QUESTIONS = [
    question("What does the Horton equation say about infiltration capacity?",
             "C/infiltration.pdf", [1], row=2),
    question("How is evaporation from a lake measured with a pan?",
             "C/evaporation.pdf", [1], row=3, source="own"),
    question("Unit hydrograph direct runoff", "C/hydrograph.pdf", [1, 2], row=4),
]


class FakeDense(FakeEmbedder):
    def __init__(self, name):
        super().__init__()
        self.dense_model = name


class FakeSparse(FakeEmbedder):
    def __init__(self, name, requires_idf=True):
        super().__init__()
        self.sparse_model = name
        self.requires_idf = requires_idf


def fake_rss():
    """Process memory that grows by 1 MB at every reading."""
    readings = iter(range(0, 10**6))
    return lambda: next(readings) * 2**20


def write_csv(path, rows, header=compare.COLUMNS, encoding="utf-8-sig"):
    with open(path, "w", encoding=encoding, newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


class TempFolderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)


class QuestionFileTest(TempFolderTest):
    def test_paths_come_from_the_course_files(self):
        files = CourseFiles("C1", self.dir)
        self.assertEqual(compare.questions_path(files), self.dir / "eval" / "C1_questions.csv")
        self.assertEqual(compare.eval_qdrant_dir(files), self.dir / "eval" / "qdrant")
        self.assertEqual(
            compare.report_path(files), self.dir / "reports" / "C1_model_comparison.md"
        )
        self.assertNotEqual(compare.eval_qdrant_dir(files), self.dir / "qdrant")

    def test_template_has_bom_header_and_examples_and_is_never_overwritten(self):
        path = self.dir / "eval" / "C1_questions.csv"
        self.assertTrue(compare.write_template(path))
        raw = path.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        with open(path, encoding="utf-8-sig", newline="") as file:
            rows = list(csv.reader(file))
        self.assertEqual(tuple(rows[0]), (*compare.COLUMNS, compare.ALSO))
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row[4].startswith("EXAMPLE") for row in rows[1:]))

        path.write_text("owner's work", encoding="utf-8")
        self.assertFalse(compare.write_template(path))
        self.assertEqual(path.read_text(encoding="utf-8"), "owner's work")

    def test_example_rows_are_refused(self):
        path = self.dir / "q.csv"
        compare.write_template(path)
        with self.assertRaisesRegex(QuestionFileError, "row 2: .*example"):
            compare.load_questions(path)

    def test_loads_good_rows_in_any_column_order_and_skips_blank_rows(self):
        path = self.dir / "q.csv"
        header = ("notes", "Question", "file", "pages", "source")
        write_csv(path, [
            ("", "What is the phi index?", "C/infiltration.pdf", "2", "paper"),
            ("", "", "", "", ""),
            ("my words", "Explain the S curve", "C/hydrograph.pdf", "2; 1;2", "Own"),
            [],
        ], header=header)
        loaded = compare.load_questions(path)
        self.assertEqual(loaded, [
            Question(2, "What is the phi index?", "C/infiltration.pdf", (2,), "paper", ""),
            Question(4, "Explain the S curve", "C/hydrograph.pdf", (1, 2), "own", "my words"),
        ])

    def test_also_column_lists_other_correct_places(self):
        path = self.dir / "q.csv"
        header = ("question", "file", "pages", "source", "notes", "also")
        write_csv(path, [
            ("Q", "C/a.pdf", "1", "paper", "", "C/b @ 1.pdf @ 3;4 | C/c.pdf @ 7 |"),
        ], header=header)
        self.assertEqual(compare.load_questions(path)[0].answers, (
            ("C/a.pdf", (1,)), ("C/b @ 1.pdf", (3, 4)), ("C/c.pdf", (7,)),
        ))
        for also, message in (("C/c.pdf 7", "path @ pages"), ("C/c.pdf @ x", "page 'x'")):
            with self.subTest(also=also):
                write_csv(path, [("Q", "C/a.pdf", "1", "paper", "", also)], header=header)
                with self.assertRaisesRegex(QuestionFileError, message):
                    compare.load_questions(path)

    def test_bad_rows_are_named(self):
        cases = [
            (("", "C/a.pdf", "1", "paper", ""), "row 2: the question is empty"),
            (("Q", "", "1", "paper", ""), "row 2: the file is empty"),
            (("Q", "C/a.pdf", "", "paper", ""), "row 2: no page"),
            (("Q", "C/a.pdf", "1,2", "paper", ""), "row 2: page '1,2'"),
            (("Q", "C/a.pdf", "0", "paper", ""), "row 2: page '0'"),
            (("Q", "C/a.pdf", "1", "book", ""), "row 2: source must be paper or own"),
        ]
        path = self.dir / "q.csv"
        for row, message in cases:
            with self.subTest(message=message):
                write_csv(path, [row])
                with self.assertRaisesRegex(QuestionFileError, message):
                    compare.load_questions(path)

    def test_file_level_problems(self):
        path = self.dir / "q.csv"
        with self.assertRaisesRegex(QuestionFileError, "No question file"):
            compare.load_questions(path)
        write_csv(path, [("Q", "C/a.pdf", "1", "paper")], header=compare.COLUMNS[:4])
        with self.assertRaisesRegex(QuestionFileError, "missing column.*notes"):
            compare.load_questions(path)
        write_csv(path, [])
        with self.assertRaisesRegex(QuestionFileError, "no questions"):
            compare.load_questions(path)
        write_csv(path, [("Évaporation?", "C/a.pdf", "1", "paper", "")], encoding="cp1252")
        with self.assertRaisesRegex(QuestionFileError, "CSV UTF-8"):
            compare.load_questions(path)


class ScoringTest(unittest.TestCase):
    def setUp(self):
        self.chunks = make_chunks()
        self.by_id = {c.chunk_id: c for c in self.chunks}
        self.id = {(c.path, c.page): c.chunk_id for c in self.chunks}

    def test_correct_means_same_file_and_one_of_the_pages(self):
        q = question("q", "C/hydrograph.pdf", [2])
        self.assertTrue(compare.is_correct(self.by_id[self.id["C/hydrograph.pdf", 2]], q))
        self.assertFalse(compare.is_correct(self.by_id[self.id["C/hydrograph.pdf", 1]], q))
        self.assertFalse(compare.is_correct(self.by_id[self.id["C/infiltration.pdf", 2]], q))

    def test_also_adds_other_correct_places(self):
        q = Question(2, "q", "C/hydrograph.pdf", (2,), "own",
                     also=(("C/infiltration.pdf", (2,)),))
        self.assertTrue(compare.is_correct(self.by_id[self.id["C/infiltration.pdf", 2]], q))
        self.assertTrue(compare.is_correct(self.by_id[self.id["C/hydrograph.pdf", 2]], q))
        self.assertFalse(compare.is_correct(self.by_id[self.id["C/hydrograph.pdf", 1]], q))

    def test_recall_and_mrr(self):
        q1 = question("q", "C/hydrograph.pdf", [2])
        q2 = question("q", "C/evaporation.pdf", [1])
        wrong, right = self.id["C/hydrograph.pdf", 1], self.id["C/hydrograph.pdf", 2]
        rankings = [[wrong, right], [wrong, right, "unknown-id"]]
        self.assertEqual(compare.score(rankings, [q1, q2], self.by_id, limit=10), (0.5, 0.25))
        # A correct hit below the limit does not count.
        self.assertEqual(compare.score(rankings, [q1, q2], self.by_id, limit=1), (0.0, 0.0))

    def test_questions_without_chunks_are_left_out_with_a_reason(self):
        typo = question("q", "C/hydrograph.PDF", [1], row=5)
        empty_page = question("q", "C/hydrograph.pdf", [9], row=6)
        usable, skipped = compare.check_questions([*QUESTIONS, typo, empty_page], self.chunks)
        self.assertEqual(usable, QUESTIONS)
        self.assertEqual([(q.row, reason) for q, reason in skipped], [
            (5, "no chunks from C/hydrograph.PDF (check the path)"),
            (6, "no chunks on C/hydrograph.pdf pages 9"),
        ])
        # A typo in an 'also' place is caught too.
        bad_also = Question(7, "q", "C/hydrograph.pdf", (2,), "own",
                            also=(("C/typo.pdf", (1,)),))
        self.assertEqual(compare.check_questions([bad_also], self.chunks)[1],
                         [(bad_also, "no chunks from C/typo.pdf (check the path)")])


class CompareTest(TempFolderTest):
    def setUp(self):
        super().setUp()
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        self.chunks = make_chunks()
        self.loaded = []

    def load_dense(self, name):
        self.loaded.append(name)
        return FakeDense(name)

    def load_sparse(self, name):
        self.loaded.append(name)
        return FakeSparse(name, requires_idf=name != "test/splade")

    def run_compare(self, **kwargs):
        options = dict(
            dense_models=("BAAI/bge-small-en-v1.5", "test/other-dense"),
            sparse_models=("Qdrant/bm25", "test/splade"),
            hybrid_sparse="Qdrant/bm25",
            rss=fake_rss(),
        )
        options.update(kwargs)
        return compare.compare("C1", self.chunks, QUESTIONS, self.client,
                               self.load_dense, self.load_sparse, **options)

    def test_every_configuration_is_scored_and_timed(self):
        result = self.run_compare()
        kinds = [(r.kind, r.model) for r in result.results]
        self.assertEqual(kinds, [
            ("dense", "BAAI/bge-small-en-v1.5"),
            ("dense", "test/other-dense"),
            ("sparse", "Qdrant/bm25"),
            ("sparse", "test/splade"),
            ("hybrid", "BAAI/bge-small-en-v1.5 + Qdrant/bm25"),
            ("hybrid", "test/other-dense + Qdrant/bm25"),
        ])
        for r in result.results:
            with self.subTest(model=r.model):
                self.assertFalse(r.failed, r.error)
                self.assertTrue(0 <= r.recall <= 1 and 0 <= r.mrr <= r.recall)
                self.assertGreaterEqual(r.index_seconds, 0)
                self.assertGreater(r.query_ms, 0)
        # Keyword search on word counts finds every question's page first.
        bm25 = result.results[2]
        self.assertEqual((bm25.recall, bm25.mrr), (1.0, 1.0))
        # Fake memory rises 1 MB per reading: before, after loading, after indexing.
        self.assertEqual(bm25.memory_mb, 2)
        self.assertEqual(result.results[4].memory_mb, 4)  # dense + sparse
        self.assertEqual([r.current for r in result.results],
                         [True, False, True, False, True, False])
        self.assertEqual(len(result.questions), 3)
        self.assertEqual(self.loaded.count("Qdrant/bm25"), 1)

    def test_each_model_has_its_own_collection_with_the_right_vectors(self):
        self.run_compare()
        bm25 = self.client.get_collection(compare.eval_collection("sparse", "Qdrant/bm25"))
        splade = self.client.get_collection(compare.eval_collection("sparse", "test/splade"))
        dense = self.client.get_collection(compare.eval_collection("dense", "test/other-dense"))
        params = {name: c.config.params for name, c in
                  (("bm25", bm25), ("splade", splade), ("dense", dense))}
        self.assertEqual(params["bm25"].sparse_vectors[config.SPARSE_VECTOR].modifier, "idf")
        self.assertIsNone(params["splade"].sparse_vectors[config.SPARSE_VECTOR].modifier)
        self.assertEqual(params["dense"].vectors[config.DENSE_VECTOR].size, 16)
        self.assertFalse(params["dense"].sparse_vectors)
        self.assertEqual(self.client.count(compare.eval_collection("dense", "test/other-dense"))
                         .count, len(self.chunks))
        self.assertEqual(compare.eval_collection("dense", "BAAI/bge-small-en-v1.5"),
                         "eval__dense__baai-bge-small-en-v1-5")

    def test_running_twice_rebuilds_rather_than_adds(self):
        self.run_compare()
        self.run_compare()
        name = compare.eval_collection("sparse", "Qdrant/bm25")
        self.assertEqual(self.client.count(name).count, len(self.chunks))

    def test_a_model_that_fails_to_load_is_reported_not_raised(self):
        def load_dense(name):
            if name == "test/other-dense":
                raise OSError("download failed\nconnection reset " + "x" * 500)
            return FakeDense(name)

        result = compare.compare(
            "C1", self.chunks, QUESTIONS, self.client, load_dense, self.load_sparse,
            dense_models=("BAAI/bge-small-en-v1.5", "test/other-dense"),
            sparse_models=("Qdrant/bm25",), rss=fake_rss(),
        )
        by_model = {r.model: r for r in result.results}
        failed = by_model["test/other-dense"]
        self.assertTrue(failed.error.startswith("OSError: download failed connection reset"))
        self.assertLessEqual(len(failed.error), config.REPORT_ERROR_CHARS)
        self.assertIsNone(failed.recall)
        self.assertIn("dense model failed", by_model["test/other-dense + Qdrant/bm25"].error)
        self.assertFalse(by_model["BAAI/bge-small-en-v1.5 + Qdrant/bm25"].failed)

    def test_failing_hybrid_sparse_model_fails_every_hybrid(self):
        def load_sparse(name):
            raise RuntimeError("no such model")

        result = compare.compare(
            "C1", self.chunks, QUESTIONS, self.client, self.load_dense, load_sparse,
            dense_models=("a/dense",), sparse_models=(), hybrid_sparse="Qdrant/bm25",
            rss=fake_rss(),
        )
        self.assertEqual([(r.kind, r.failed) for r in result.results],
                         [("dense", False), ("hybrid", True)])
        self.assertIn("sparse model failed", result.results[1].error)

    def test_hybrid_is_our_rrf_of_both_rankings(self):
        result = self.run_compare(dense_models=("d",), sparse_models=("Qdrant/bm25",))
        hybrid = result.results[-1]
        self.assertEqual(hybrid.kind, "hybrid")
        with mock.patch.object(compare, "rrf", wraps=compare.rrf) as spy:
            self.run_compare(dense_models=("d",), sparse_models=("Qdrant/bm25",))
        self.assertEqual(spy.call_count, len(QUESTIONS))
        rankings = spy.call_args.args[0]
        self.assertEqual(len(rankings), 2)
        self.assertEqual(spy.call_args.kwargs["limit"], config.SEARCH_LIMIT)

    def test_no_answerable_question_stops_the_run(self):
        with self.assertRaisesRegex(QuestionFileError, "check the file paths"):
            compare.compare("C1", self.chunks, [question("q", "nowhere.pdf", [1])],
                            self.client, self.load_dense, self.load_sparse, rss=fake_rss())
        self.assertEqual(self.loaded, [])

    def test_report(self):
        def load_sparse(name):
            if name == "test/splade":
                raise RuntimeError("broken | model")
            return FakeSparse(name)

        skipped = question("Where | is it?", "C/missing.pdf", [3], row=9)
        result = compare.compare(
            "C1", self.chunks, [*QUESTIONS, skipped], self.client, self.load_dense,
            load_sparse, dense_models=("BAAI/bge-small-en-v1.5",),
            sparse_models=("Qdrant/bm25", "test/splade"), rss=fake_rss(),
        )
        report = compare.format_report(result)
        self.assertIn("# Embedding model comparison: C1", report)
        self.assertIn("Questions scored: 3 (2 from papers, 1 in own words); left out: 1",
                      report)
        self.assertIn("small differences here mean nothing", report)
        self.assertIn("one question is worth 33.3 percentage points", report)
        self.assertIn("| sparse | Qdrant/bm25 (current) | 100% | 1.000 |", report)
        self.assertIn("| sparse | test/splade | failed: RuntimeError: broken \\| model |",
                      report)
        self.assertIn("- Row 9: no chunks from C/missing.pdf (check the path)", report)
        self.assertIn(f"k = {config.RRF_K}", report)

        path = self.dir / "reports" / "C1_model_comparison.md"
        compare.write_report(path, result)
        self.assertEqual(path.read_text(encoding="utf-8"), report)


class EmbedHelpersTest(unittest.TestCase):
    """The FastEmbed wrappers, with FastEmbed's model class replaced: no download."""

    def test_sparse_models_that_need_idf(self):
        # FastEmbed's built-in model list; reading it downloads nothing.
        self.assertTrue(embed.sparse_requires_idf("Qdrant/bm25"))
        self.assertTrue(embed.sparse_requires_idf("Qdrant/minicoil-v1"))
        self.assertFalse(embed.sparse_requires_idf("prithivida/Splade_PP_en_v1"))
        with self.assertRaises(ValueError):
            embed.sparse_requires_idf("test/unknown")

    def test_dense_model_adds_the_model_card_prefixes(self):
        seen = []

        class FakeTextEmbedding:
            def __init__(self, model, cache_dir):
                pass

            @staticmethod
            def list_supported_models():
                return [{"model": "nomic-ai/nomic-embed-text-v1.5-Q", "dim": 2},
                        {"model": "BAAI/bge-small-en-v1.5", "dim": 2}]

            def passage_embed(self, texts, batch_size):
                seen.extend(texts)
                return iter([np.zeros(2) for _ in texts])

            def query_embed(self, text):
                seen.append(text)
                return iter([np.zeros(2)])

        with mock.patch("fastembed.TextEmbedding", FakeTextEmbedding):
            nomic = embed.DenseModel("nomic-ai/nomic-embed-text-v1.5-Q", Path("unused"))
            bge = embed.DenseModel("BAAI/bge-small-en-v1.5", Path("unused"))
            self.assertEqual(nomic.dense(["a"]), [[0.0, 0.0]])
            nomic.dense_query("b")
            bge.dense(["c"])
            bge.dense_query("d")
        self.assertEqual(nomic.dense_size, 2)
        self.assertEqual(seen, ["search_document: a", "search_query: b", "c", "d"])


class CommandTest(TempFolderTest):
    def setUp(self):
        super().setUp()
        courses = self.dir / "courses.json"
        link = "https://drive.google.com/drive/folders/abc"
        courses.write_text(
            json.dumps({"courses": [{"code": "C1", "name": "X", "drive_folders": [link]}]}),
            encoding="utf-8",
        )
        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.dir)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.files = CourseFiles("C1", self.dir)

    def run_command(self, *args):
        out, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(errors), contextlib.redirect_stdout(out):
            code = compare_models.main(list(args))
        return code, out.getvalue(), errors.getvalue()

    def write_questions(self):
        path = compare.questions_path(self.files)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_csv(path, [(q.text, q.file, ";".join(map(str, q.pages)), q.source, "")
                         for q in QUESTIONS])

    def test_unknown_course(self):
        code, _, errors = self.run_command("template", "--course", "XX")
        self.assertEqual(code, 1)
        self.assertIn("Courses listed: C1", errors)

    def test_template_once(self):
        code, out, _ = self.run_command("template", "--course", "C1")
        self.assertEqual(code, 0)
        self.assertTrue(compare.questions_path(self.files).is_file())
        code, _, errors = self.run_command("template", "--course", "C1")
        self.assertEqual(code, 1)
        self.assertIn("was not changed", errors)

    def test_run_needs_the_question_file(self):
        code, _, errors = self.run_command("run", "--course", "C1")
        self.assertEqual(code, 1)
        self.assertIn("scripts.compare_models template --course C1", errors)

    def test_run_with_template_left_as_is_names_the_row(self):
        self.run_command("template", "--course", "C1")
        code, _, errors = self.run_command("run", "--course", "C1")
        self.assertEqual(code, 1)
        self.assertIn("row 2", errors)

    def test_run_needs_chunks_and_does_not_create_a_database(self):
        self.write_questions()
        code, _, errors = self.run_command("run", "--course", "C1")
        self.assertEqual(code, 1)
        self.assertIn("scripts.index run --course C1", errors)
        self.assertFalse(self.files.database.exists())
        with ChunkStore(self.files.database) as store:
            store.replace_course("C2", make_chunks("C2"))
        code, _, errors = self.run_command("run", "--course", "C1")
        self.assertEqual(code, 1)
        self.assertIn("No chunks for C1", errors)

    def test_run_writes_the_report_using_a_separate_qdrant_folder(self):
        self.write_questions()
        with ChunkStore(self.files.database) as store:
            store.replace_course("C1", make_chunks())
        with mock.patch.object(embed, "DenseModel", lambda name, cache: FakeDense(name)), \
                mock.patch.object(embed, "SparseModel", lambda name, cache: FakeSparse(name)):
            code, out, errors = self.run_command("run", "--course", "C1")
        self.assertEqual(code, 0, errors)
        report = compare.report_path(self.files)
        self.assertTrue(report.is_file())
        self.assertIn("Questions scored: 3", report.read_text(encoding="utf-8"))
        self.assertIn(f"Report: {report}", out)
        self.assertTrue(compare.eval_qdrant_dir(self.files).is_dir())
        self.assertFalse((self.dir / config.QDRANT_LOCAL_DIR.name).exists())
        expected = len(config.DENSE_CANDIDATES) * 2 + len(config.SPARSE_CANDIDATES)
        self.assertEqual(out.count("recall@"), expected)

    def test_skipped_models_are_left_out_and_named(self):
        self.write_questions()
        with ChunkStore(self.files.database) as store:
            store.replace_course("C1", make_chunks())
        dense, sparse = config.DENSE_CANDIDATES[-1], config.SPARSE_CANDIDATES[-1]
        with mock.patch.object(embed, "DenseModel", lambda name, cache: FakeDense(name)), \
                mock.patch.object(embed, "SparseModel", lambda name, cache: FakeSparse(name)):
            code, out, errors = self.run_command("run", "--course", "C1", "--skip", dense, "--skip", sparse)
        self.assertEqual(code, 0, errors)
        self.assertNotIn(dense, out)
        self.assertEqual(out.count("recall@"), (len(config.DENSE_CANDIDATES) - 1) * 2
                         + len(config.SPARSE_CANDIDATES) - 1)
        self.assertIn(f"Left out on request (--skip): {', '.join(sorted((dense, sparse)))}.",
                      compare.report_path(self.files).read_text(encoding="utf-8"))

    def test_unknown_or_current_model_cannot_be_skipped(self):
        self.write_questions()
        with ChunkStore(self.files.database) as store:
            store.replace_course("C1", make_chunks())
        for model, problem in (("no/such-model", "not a candidate"), (config.EMBEDDING_MODEL, "current model")):
            code, _, errors = self.run_command("run", "--course", "C1", "--skip", model)
            self.assertEqual(code, 1)
            self.assertIn(problem, errors)


if __name__ == "__main__":
    unittest.main()
