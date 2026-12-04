from dataclasses import dataclass

from publication.desk_link import DeskUnavailable
from publication.eligibility import SEATS, target_conflicts_with_choice


@dataclass(frozen=True)
class ConfirmedSeat:
    seat: str
    revision: int
    options: tuple[int, ...]
    choice: dict | None

    @property
    def selected(self):
        return self.choice['ref'] if self.choice else None


def reconcile_step(link, lesson, order, pending):
    effect = link.read_effect(pending['seat'], lesson, order, pending['number'])
    if effect is None:
        return None
    if (effect.get('expected') != pending['expected'] or
            effect.get('requested') != list(pending['options']) or type(effect.get('applied')) is not bool):
        raise DeskUnavailable('席端生效记录与原请求不符')
    if effect['applied'] and (effect.get('revision') != pending['expected'] + 1 or
                              effect.get('options') != list(pending['options'])):
        raise DeskUnavailable('席端未证实原步骤的菜单已生效')
    return effect


def read_confirmed_seats(link, lesson):
    seats = []
    for seat in SEATS:
        observation = link.read_state(seat, lesson)
        seats.append(ConfirmedSeat(seat, observation.revision, observation.options, observation.choice))
    return tuple(seats)


def targets_are_effective(seats, targets):
    return (tuple(seat.options for seat in seats) == targets and
            not target_conflicts_with_choice(targets, tuple(seat.selected for seat in seats)))
