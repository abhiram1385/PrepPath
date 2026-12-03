# Topics (Phase 5)

A course's topics and their prerequisites, drafted by Gemini and reviewed by the owner. Laptop only.

## Draft

```powershell
.\.venv\Scripts\python.exe -m scripts.topics draft --course CE361
```

Needs the indexed chunks (`scripts.index run`) and a `GEMINI_API_KEY`. It sends the newest approved handout's text (email addresses removed) and the headings of the approved slides and lecture notes, each file under a key such as F3. Gemini replies with JSON; our own code drops unknown lecture keys and prerequisites, removes self-links and writes notes about what it changed. The graph is saved to `data/topics/<course>.json` (not in Git). An existing file is kept unless `--replace` is given, because it may hold the owner's review.

## Review

```powershell
.\.venv\Scripts\python.exe -m streamlit run scripts/topics_app.py
```

One topic at a time: name, unit, description, prerequisites and lecture files, then tick **Reviewed**. Topics can be added or deleted (deleting also removes links to the topic). A save that would add a problem, such as a prerequisite loop, is refused and nothing is written.

## Check

```powershell
.\.venv\Scripts\python.exe -m scripts.topics check --course CE361
```

Lists the draft's notes, any problems and the study order (every prerequisite before the topics that need it).

## Tag chunks with topics

```powershell
.\.venv\Scripts\python.exe -m scripts.topics tag --course CE361
```

Needs a reviewed graph with no problems. For every topic, the cross-encoder scores every chunk against "topic name: description" (10 to 15 minutes on this laptop for 795 chunks and 21 topics). A chunk from one of the topic's lecture files gets a bonus. The chunk is tagged with its best topic, plus a second one only if it scores almost as well; below a minimum score it gets no topic. The settings are in `config.py` (`TOPIC_*`).

It writes the scores and tags to `data/topics/<course>_tags.json`, sets `topic_ids` on every chunk in the local index (close the chat app first) and in Qdrant Cloud (`--no-cloud` to skip), and writes a spot-check sheet of 40 chunks to `data/eval/<course>_topic_tags.csv`. After changing a setting, `--reuse-scores` chooses again from the saved scores in seconds. Re-indexing keeps the tags of unchanged chunks; run `tag` again after adding files.

**Spot-check:** open the sheet in Excel and fill the `correct` column for each chunk: `yes` (the tags are right), `partly` (one right, one wrong or missing) or `no`; write better topics in `better_topics` if you like. Then `scripts.topics check` prints the result. The sheet is kept once any row is judged.

## Split past papers into questions

```powershell
.\.venv\Scripts\python.exe -m scripts.topics papers --course CE361
```

Needs a reviewed graph and a `GEMINI_API_KEY`. It takes the approved files whose type is `pyq` or `solution` and whose exam is `midsem`, `endsem` or `quiz`. Scanned or handwritten ones are listed but not split. Each typed paper's text, with `[page N]` markers, goes to Gemini with the topic list, one call per paper. If the service is busy (error 503), the paper is tried again after 20 and then 60 seconds. Gemini returns each smallest marked part with its number, text, solution, marks, type (`numerical`, `derivation`, `theory`, `objective`), topics and page. Our own code then checks every question:

- at least 90% of its words must be in the paper, so nothing is invented;
- its topics must be reviewed topics (others are dropped), and it needs at least one;
- its page must exist;
- the paper's marks must add up to the total printed on it ("Total Marks 70", "Full Marks: 45").

A failed check becomes a note on the question. The questions go to `data/topics/<course>_questions.csv` (not in Git). An existing file is kept unless `--replace` is given, because it may hold your corrections.

**Correcting the questions:** open the file in Excel. Look first at the rows with notes. Fix `marks`, `type` (one of the four above) and `topic_ids` (topic IDs from `scripts.topics check` or the review page, separated by `;`), then write `yes` in `reviewed`. The text and solution can be tidied too. Then run `scripts.topics check`: it stops at the first row with an unknown topic, type or a mark that is not a number, and names the row.

## PYQ weights

```powershell
.\.venv\Scripts\python.exe -m scripts.topics weights --course CE361
```

Prints each topic's share of past-exam marks from the questions file. A question's marks are shared equally between its topics. With few papers the raw share is noisy (one 10-mark numerical can make a topic look big), so it is blended toward an equal share:

    weight = (P × raw share + K × 1/N) / (P + K)

P is the number of papers with marks, N the number of topics and K is `PYQ_BLEND_PAPERS` in `config.py` (4: as if 4 more papers had spread their marks evenly). With 4 papers, the marks and the equal share count half each; with 12 papers the marks would count three quarters. The weights add up to 100%. The raw share, marks, number of questions and number of papers are printed next to each weight, so it is clear what a weight rests on. Questions without marks or topics are left out and counted. Until every question is reviewed, the weights are marked as a draft.

## Coverage

```powershell
.\.venv\Scripts\python.exe -m scripts.topics coverage --course CE361
```

Says how well the material teaches each topic, from the chunk tags. Only chunks the deployed chat can cite count: the command asks Qdrant Cloud which chunks it holds (needs `QDRANT_URL` and `QDRANT_API_KEY` in `.env`). Tagged chunks of scanned or handwritten files are shown as "on the laptop only".

- **covered**: at least `COVERAGE_COVERED_CHUNKS` (3) chunks of slides or lecture notes;
- **partial**: fewer, or only tutorials, solutions, past papers or the handout;
- **missing**: no chunk at all.

The PYQ weight is printed next to each topic, so a topic that exams ask about but the material barely teaches stands out. Coverage works per topic, not per subtopic: a subtopic that is only named in the syllabus inside a covered topic is not caught.

## Publish to Supabase

```powershell
.\.venv\Scripts\python.exe -m scripts.topics publish --course CE361
.\.venv\Scripts\python.exe -m scripts.topics publish --course CE361 --write
```

Writes the reviewed topics (with study order, PYQ weight and coverage) and the questions marked reviewed to the `topics` and `questions` tables, which signed-in students can read but not change. The PYQ weights here count reviewed questions only. Without `--write` it only says what it would write. Rows that are no longer on the laptop are removed, so run it again after every correction. Needs `SUPABASE_SECRET_KEY` in `.env` and the setup in [deploy.md](deploy.md), section 8.

## The Topics page in the app

The sidebar has a **Page** choice: **Doubt chat** or **Topics**. The Topics page shows, for the chosen course, every published topic in study order (or by PYQ weight): its unit, PYQ weight as a bar, past marks and papers, and coverage. Each topic opens to show its description, what to study first, how its PYQ weight was counted, what its coverage means for the chat, and its reviewed past-paper questions with a **Show the solution** switch. A note above the table says when the weights rest on few papers or on none.

Logged-in students read it from Supabase through their own login (read-only). In laptop mode (`PREPPATH_NO_LOGIN=1`) it reads `data/topics/<course>_published.json`, the copy that `publish --write` saves of exactly what it wrote, so the owner sees what students see; the app never holds the secret key. All course text is shown as written, never as Markdown.

## How the checks work

- **Problems** (`preppath/topics/graph.py`): IDs must be lower case words joined by hyphens and unique; every topic needs a name and a unit; prerequisites must be known topics other than the topic itself; and there must be no loop.
- **Loop check**: a depth-first search that marks topics as on the current path or finished. Reaching a topic that is still on the path means the path has come back to it, which is a loop; the loop is named so the owner knows which link to remove. It uses its own stack, not recursion, so long chains are fine.
- **Study order**: Kahn's method. Repeatedly place a topic whose prerequisites are all placed; among ready topics, the one listed first goes first, so the order follows the syllabus where the links allow.
