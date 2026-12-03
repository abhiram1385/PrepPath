"""PYQ weight: how much of past exams each topic takes (our own code, no LLM).

A question's marks are shared equally between its topics. A topic's raw share is
its marks over all marks. With only a few papers the raw share is noisy (one long
numerical can make a topic look huge), so it is blended toward an equal share:

    weight = (P * raw_share + K * 1/N) / (P + K)

P is the number of papers with marks, N the number of topics and K
(config.PYQ_BLEND_PAPERS) says how many papers' worth of "every topic equal" to
mix in. More papers, less blending. The raw marks, question and paper counts are
always shown next to the weight, so a student can see what it rests on.
"""

from dataclasses import dataclass

from preppath import config
from preppath.topics.graph import TopicGraph
from preppath.topics.papers import Question


@dataclass
class TopicWeight:
    topic_id: str
    marks: float  # marks of its questions, shared between each question's topics
    questions: int  # questions that test it
    papers: int  # papers with at least one such question
    raw_share: float  # marks / all marks
    weight: float  # raw share blended toward equal


@dataclass
class WeightReport:
    weights: list[TopicWeight]  # in the graph's order; weights add up to 1
    papers: int  # papers with marks
    questions: int  # questions used
    total_marks: float
    reviewed: int  # of the questions used, how many the owner reviewed
    left_out: int  # questions without marks or topics


def pyq_weights(questions: list[Question], topic_graph: TopicGraph,
                blend: float | None = None) -> WeightReport:
    blend = config.PYQ_BLEND_PAPERS if blend is None else blend
    ids = [t.topic_id for t in topic_graph.topics]
    marks = dict.fromkeys(ids, 0.0)
    counts = dict.fromkeys(ids, 0)
    papers = {tid: set() for tid in ids}
    used = [q for q in questions if q.marks and q.topic_ids and all(t in marks for t in q.topic_ids)]
    for q in used:
        for tid in q.topic_ids:
            marks[tid] += q.marks / len(q.topic_ids)
            counts[tid] += 1
            papers[tid].add(q.drive_id)
    total = sum(q.marks for q in used)
    paper_count = len({q.drive_id for q in used})
    equal = 1 / len(ids) if ids else 0.0
    weights = []
    for tid in ids:
        raw = marks[tid] / total if total else 0.0
        mixed = ((paper_count * raw + blend * equal) / (paper_count + blend)
                 if paper_count + blend else equal)
        weights.append(TopicWeight(tid, round(marks[tid], 3), counts[tid], len(papers[tid]),
                                   raw, mixed))
    return WeightReport(weights, paper_count, len(used), total,
                        sum(q.reviewed for q in used), len(questions) - len(used))
