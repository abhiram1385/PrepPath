# Parsing and indexing (Phase 2)

Everything here runs on your laptop. Nothing is sent to the cloud or to an AI service. The search index is a local Qdrant folder, `data/qdrant/`.

Finish [ingestion.md](ingestion.md) first: only files approved in the review step are used. Run commands from `C:\PrepPath`.

## 1. Parse, chunk and index

```powershell
.\.venv\Scripts\python.exe -m scripts.index run --course CE361
```

The first run downloads the two embedding models once (about 80 MB) and takes about 30 minutes for CE 361 on this laptop's CPU, if the laptop does not sleep. Later runs reuse the cached parses and only embed chunks that changed.

| Output | Location |
|---|---|
| Parsed pages, one file per content hash | `data/parsed/` |
| Chunks (for inspection) | `chunks` table in `data/ingest.db` |
| Search index | `data/qdrant/` |
| Report: files, pages, poorly read pages, chunks | `data/reports/CE361_index.md` |

Add `--no-index` to parse and chunk without embedding.

A file is left out, with the reason in the report, if it is not approved, if the copy on the laptop no longer matches the approved content, or if it is an exact copy of another file. Withdrawing an approval removes the file's chunks at the next run.

## 2. Inspect the chunks

```powershell
.\.venv\Scripts\python.exe -m streamlit run scripts/chunks_app.py
```

Pick a file and a page: the page image is shown next to the chunks made from it. Page flags:

| Flag | Meaning |
|---|---|
| `ocr` | The page had no text layer, so its text came from text recognition |
| `empty` | No text was found (poor) |
| `little_text` | Very little text, such as a slide with only a picture |
| `garbled` | The text does not look like words: recognition probably failed (poor) |

## 2b. Typed transcripts of handwriting (Phase 9)

OCR cannot read most handwriting. A handwritten page can be typed out instead: the transcript is used in place of what the parser found on those pages, and the other pages keep their parsed text. A photo (`.jpg`, `.png`), which is otherwise skipped, can be used through a transcript of its whole page.

A transcript is a Markdown file named after the content hash (`sha256` in the review file) of the file it types out, so it only applies to that exact version: `data/transcripts/<sha256>.md`.

```markdown
<!-- PrepPath transcript
file: CE351/Quizzes/Solutions/1.pdf
checked: no
-->

## Page 1

Text of page 1. A blank line starts a new paragraph.

### A heading inside the page
```

Check each one on the admin app (**Files → Typed transcripts of handwriting**, or `python -m streamlit run scripts/transcripts_app.py`): every typed page is shown next to a picture of the original. A transcript counts only after you press **mark as checked** (`checked: yes`). Then run the index again (`python -m scripts.pipeline run --course <code> --from index`). The index report lists the typed pages, and any transcript that was not used and why. `data/` is never committed, so transcripts stay on the laptop like the files they type out.

## 3. Compare embedding models (step 8)

Write a question set first: each question with the file and page that answers it.

```powershell
.\.venv\Scripts\python.exe -m scripts.compare_models template --course CE361
```

Fill in `data/eval/CE361_questions.csv` (30 to 40 questions; delete the example rows). For CE 361 the file already holds 50 questions drafted with an AI assistant (2026-12-02), each marked "DRAFT" in `notes`, to be checked by the owner.

Columns: `question`; `file` (the path, as in the review CSV); `pages` (e.g. `3;4`); `source` (`paper` or `own`); `notes`; and the optional `also`, for other places that answer the question equally well, such as the same topic in another year's slides: `path @ 3;4 | other path @ 7`. A result counts as correct if it comes from any listed place. Then:

```powershell
.\.venv\Scripts\python.exe -m scripts.compare_models run --course CE361
```

The first run downloads the candidate models (about 1.2 GB in total). The result goes to `data/reports/CE361_model_comparison.md`. The question set is course material and stays out of Git.

A full run takes about 35 minutes on this laptop (Splade alone about 10). To save time, leave out candidates with `--skip` (repeat it; the current models always run, and the report names what was left out):

```powershell
.\.venv\Scripts\python.exe -m scripts.compare_models run --course CE351 --skip prithivida/Splade_PP_en_v1 --skip nomic-ai/nomic-embed-text-v1.5-Q --skip Qdrant/minicoil-v1
```

## How it works

1. **Choose files.** Approved in the review CSV, unchanged since approval, not a duplicate.
2. **Parse.** Typed PDFs go through Docling, which finds headings, paragraphs, lists and tables with their page numbers. Pictures inside them are read with RapidOCR (English). Files that are mostly scans or tablet handwriting are read differently: each page image goes straight to RapidOCR, because Docling kept no text for handwritten maths. Results are cached by file hash.
3. **Score each page.** Characters found, share of real-looking words, odd characters. Equation-editor letters (𝐻, H₁) count as normal. Cached parses are re-scored on every run, so changing the check needs no re-parse.
4. **Chunk** (own code, `preppath/index/chunker.py`). A chunk never crosses a page. Slides give one chunk per slide; other files start a chunk at each heading. Long pieces are cut at a paragraph or sentence; short ones join a neighbour on the same page.
5. **Embed** with FastEmbed: `BAAI/bge-small-en-v1.5` (384 numbers for meaning) and `Qdrant/bm25` (keyword weights; Qdrant adds the IDF weighting).
6. **Index.** Each chunk's ID comes from its file version, position and text, so re-runs change nothing, and chunks that no longer exist are deleted.

## Known limitations

- **Handwriting is read only partly.** Words and numbers often come through; equations and symbols are often misread. These pages are flagged `ocr`, and answers must link to the page image.
- **The quality check cannot tell good from bad handwriting recognition** when the misread text still looks like words or maths. Check flagged pages by eye.
- **Equations in typed PDFs are not read.** Docling's formula reading took over 10 minutes a page on this CPU, so it is off (`FORMULA_ENRICHMENT` in `preppath/config.py`).
- **Some PDFs use fonts whose symbols cannot be decoded** (shown as `�`, or μ appearing as `=`). Those pages are flagged `garbled`.
- **Search does not yet treat 𝐻 and H as the same letter.** The chunk text keeps the characters as found; whether to normalize it before embedding is a question for the model comparison.
- **Pictures are not described.** Diagrams are only reachable through their page.
- Only PDFs are parsed. A photo is used only through a checked transcript.
- Docling sometimes puts a slide's title after its bullet points; the chunker still uses it as the slide's heading.
- The index is only on this laptop. Uploading to Qdrant Cloud waits for written permission from the instructors.
