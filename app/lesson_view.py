"""Shows one lesson (Phase 6): on the owner's review page and on the Topics page.

The lesson is the checked JSON from preppath.lessons.lesson. Its text came from
the LLM, so it is shown as plain text, never as Markdown; citations are passage
numbers like [2], listed under "Sources" with the file, page and a Drive link.
Answers to the quick check are hidden behind a toggle (the Topics page shows a
lesson inside an expander, and Streamlit does not allow expanders in expanders).
"""

import streamlit as st

from app.chat_page import SAFE_ID, plain


def show(content: dict, passages: list[dict], key: str) -> None:
    """`key` keeps the toggles of different lessons apart."""
    if not content:
        st.info("No lesson: the course material has too little on this topic.")
        return
    numbers = {p["number"] for p in passages}
    used: set[int] = set()

    def cited(text: str, cites) -> str:
        marks = [c for c in cites or [] if c in numbers]
        used.update(marks)
        return plain(text) + "".join(rf" \[{c}\]" for c in marks)

    def bullets(title: str, points: list[dict]) -> None:
        if points:
            st.markdown(f"**{title}**")
            st.markdown("\n".join("- " + cited(p.get("text", ""), p.get("cites")) for p in points))

    bullets("Why it matters", content.get("why_it_matters", []))
    bullets("Explanation", content.get("explanation", []))
    if content.get("formulas"):
        st.markdown("**Formulas**")
    for formula in content.get("formulas", []):
        st.code(formula.get("formula", ""), language=None, wrap_lines=True)
        lines = [plain(f"{label}: {formula[name]}")
                 for label, name in (("Symbols", "symbols"), ("Assumptions", "assumptions"))
                 if formula.get(name, "").strip()]
        lines.append("Source:" + cited("", formula.get("cites")))
        st.markdown("  \n".join(lines))
    example = content.get("solved_example")
    if example:
        st.markdown("**Solved example**")
        st.markdown(cited(example.get("problem", ""), example.get("cites")))
        st.markdown("\n".join(f"{n}. " + cited(s.get("text", ""), s.get("cites"))
                              for n, s in enumerate(example.get("steps", []), start=1)))
        st.markdown("**Answer:** " + plain(example.get("answer", "")))
    checks = content.get("quick_check", [])
    if checks:
        st.markdown("**Quick check**")
        answers = st.toggle("Show the answers", key=f"answers_{key}")
        for n, item in enumerate(checks, start=1):
            line = f"{n}. " + plain(item.get("question", ""))
            if answers:
                line += "  \n" + cited("Answer: " + item.get("answer", ""), item.get("cites"))
            st.markdown(line)
    bullets("Where the sources differ", content.get("sources_differ", []))
    if content.get("not_covered", "").strip():
        st.markdown("**Not in the course material:** " + plain(content["not_covered"]))
    sources = [p for p in passages if p["number"] in used]
    if sources:
        st.markdown("**Sources**  \n" + "  \n".join(source(p) for p in sources))


def source(passage: dict) -> str:
    kind = passage.get("doc_type", "").replace("_", " ")
    line = (rf"\[{passage['number']}\] " +
            plain(f"{passage['file_name']}, page {passage['page']} "
                  f"({kind}, {passage.get('year') or 'year unknown'})"))
    if SAFE_ID.fullmatch(passage.get("drive_id") or ""):
        line += f" · [open in Drive](https://drive.google.com/file/d/{passage['drive_id']}/view)"
    return line
