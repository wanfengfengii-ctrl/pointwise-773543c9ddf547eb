from dataclasses import dataclass

from catalog.revisions import DraftRevision
from desk.receipts import ChoiceReceipt


class EvidenceRejected(ValueError):
    pass


@dataclass(frozen=True)
class BriefEvidence:
    lesson: str
    review: int
    receipts: tuple[ChoiceReceipt, ChoiceReceipt]
    revisions: tuple[DraftRevision, DraftRevision]


def verify_pair(lesson, review, receipts, fetch_revision):
    if review.lesson != lesson or len(receipts) != 2 or any(receipt is None for receipt in receipts):
        raise EvidenceRejected('缺少本课两席的实际选题')
    if tuple(receipt.seat for receipt in receipts) != ('L', 'R') or any(
            receipt.lesson != lesson for receipt in receipts):
        raise EvidenceRejected('实选课次或席别不符')
    if any(receipt.retired for receipt in receipts):
        raise EvidenceRejected('原选题号已经退号，不能签存')
    if not review.allows(receipts[0].ref, receipts[1].ref):
        raise EvidenceRejected('两席实际选题未通过冻结配对校对')
    revisions = tuple(fetch_revision(lesson, receipt.ref) for receipt in receipts)
    for receipt, revision in zip(receipts, revisions):
        if revision is None or revision.seat != receipt.seat or revision != review.references.get(receipt.ref):
            raise EvidenceRejected('实选的冻结原稿修订无法查证')
    return BriefEvidence(lesson, review.number, tuple(receipts), revisions)


def collect_evidence(lesson, review, link, fetch_revision, numbers):
    if len(numbers) != 2 or not all(numbers):
        raise EvidenceRejected('缺少本课两席的实际选题号')
    raw = [link.read_receipt(seat, lesson, number) for seat, number in zip(('L', 'R'), numbers)]
    receipts = tuple(ChoiceReceipt(**receipt) if receipt is not None else None for receipt in raw)
    return verify_pair(lesson, review, receipts, fetch_revision)


def retire_conflict(db, evidence):
    """True when a live retirement lock forbids sealing with this left receipt."""
    (left,) = evidence.receipts[:1]
    row = db.execute("SELECT status FROM retires WHERE lesson=? AND choice=?",
                     (evidence.lesson, left.number)).fetchone()
    return row is not None and row[0] in ('pending', 'retired')
