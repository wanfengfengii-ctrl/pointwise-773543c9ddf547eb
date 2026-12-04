from collections import deque
from dataclasses import dataclass

from publication.eligibility import SEATS, menus_are_compatible, target_conflicts_with_choice


@dataclass(frozen=True)
class MenuStep:
    seat: str
    options: tuple[int, ...]


def _candidate_menus(review, seat, current, target, keep):
    # Shrinking a compatible menu cannot introduce an incompatible pair. Project
    # each intermediate menu onto its required set, or onto one of its members.
    # This preserves any path between the exact endpoint menus.
    bridges = {tuple(sorted(keep))} if keep else {
        (draft.revision,) for draft in review.revisions if draft.seat == seat
    }
    return tuple(sorted(bridges | {current, target}, key=lambda menu: (len(menu), menu)))


def plan_transition(review, current, target, choices=(None, None), retained=None):
    if target_conflicts_with_choice(target, choices) or not menus_are_compatible(review, target, choices):
        return None
    if not all(current) or not all(target) or not menus_are_compatible(review, current, choices):
        return None
    if retained is None:
        retained = tuple(set(current[i]).intersection(target[i]) for i in range(2))
    keep = tuple({choices[i]} if choices[i] is not None else set(retained[i]) for i in range(2))
    if any(not keep[i].issubset(current[i]) or not keep[i].issubset(target[i]) for i in range(2)):
        return None
    candidates = [_candidate_menus(review, seat, current[i], target[i], keep[i])
                  for i, seat in enumerate(SEATS)]
    queue = deque([current])
    previous = {current: None}
    while queue:
        state = queue.popleft()
        if state == target:
            steps = []
            while previous[state] is not None:
                state, step = previous[state]
                steps.append(step)
            return tuple(reversed(steps))
        for i, seat in enumerate(SEATS):
            for menu in candidates[i]:
                next_state = (menu, state[1]) if i == 0 else (state[0], menu)
                if next_state in previous or not menus_are_compatible(review, next_state, choices):
                    continue
                previous[next_state] = (state, MenuStep(seat, menu))
                queue.append(next_state)
    return None
