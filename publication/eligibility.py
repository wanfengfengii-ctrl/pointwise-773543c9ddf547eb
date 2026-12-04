from itertools import product


SEATS = ('L', 'R')


def effective_options(menu, choice):
    return (choice,) if choice is not None else tuple(menu)


def menus_are_compatible(review, menus, choices=(None, None)):
    first, second = (effective_options(menus[i], choices[i]) for i in range(2))
    return bool(first and second) and all(review.allows(left, right) for left, right in product(first, second))


def target_conflicts_with_choice(targets, choices):
    return any(choice is not None and choice not in targets[i] for i, choice in enumerate(choices))
