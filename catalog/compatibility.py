from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewedPair:
    left: int
    right: int


def normalize_exclusions(rows, revisions):
    if not isinstance(rows, (list, tuple)):
        raise ValueError('互斥说明须为题对列表')
    qualified = {(draft.seat, draft.topic) for draft in revisions}

    def resolve(token):
        if not isinstance(token, str):
            raise ValueError('互斥题号须为文本')
        if ':' in token:
            seat, topic = token.split(':', 1)
            choices = [(seat, topic)] if (seat, topic) in qualified else []
        else:
            choices = [(seat, topic) for seat, topic in qualified if topic == token]
        if len(choices) != 1:
            raise ValueError('互斥题号未知或有歧义：' + token)
        return choices[0]

    normalized = set()
    for pair in rows:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError('每条互斥说明须指向两席各一题')
        first, second = sorted(resolve(token) for token in pair)
        if first[0] == second[0]:
            raise ValueError('互斥说明须跨席')
        normalized.add((first[1], second[1]))
    return frozenset(normalized)


def calculate_pairs(outline, revisions, exclusions):
    blocked = normalize_exclusions(exclusions, revisions)
    required = set(outline.required)
    left = sorted((draft for draft in revisions if draft.seat == 'L'), key=lambda draft: draft.topic)
    right = sorted((draft for draft in revisions if draft.seat == 'R'), key=lambda draft: draft.topic)
    return tuple(ReviewedPair(a.revision, b.revision) for a in left for b in right
                 if (a.topic, b.topic) not in blocked and required <= set(a.topics).union(b.topics))
