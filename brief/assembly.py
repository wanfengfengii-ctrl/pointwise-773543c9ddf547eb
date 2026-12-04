from dataclasses import dataclass


@dataclass(frozen=True)
class BriefDocument:
    lesson: str
    review: int
    entries: tuple[dict, ...]


def order_cues(revision):
    return tuple(revision.cues)


def assemble_brief(evidence):
    by_seat = {receipt.seat: (receipt, draft) for receipt, draft in zip(evidence.receipts, evidence.revisions)}
    entries = []
    for seat in ('L', 'R'):
        receipt, draft = by_seat[seat]
        entries.append({'seat': seat, 'choice': receipt.number, 'topic': draft.topic,
                        'revision': draft.revision, 'title': draft.title, 'cues': list(order_cues(draft))})
    return BriefDocument(evidence.lesson, evidence.review, tuple(entries))
