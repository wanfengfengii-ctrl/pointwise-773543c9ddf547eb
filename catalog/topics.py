from dataclasses import dataclass


@dataclass(frozen=True)
class TopicOutline:
    topics: tuple[str, ...]
    required: tuple[str, ...]


def identifier(value):
    if not isinstance(value, str) or not value or not all(c.isalnum() or c in '-_' for c in value):
        raise ValueError('标识须由字母、数字、连字符或下划线组成')
    return value


def resolve_topics(values, known):
    if not isinstance(values, (list, tuple)) or any(not isinstance(item, str) for item in values):
        raise ValueError('主题须为具名列表')
    unknown = set(values).difference(known)
    if unknown:
        raise ValueError('未知主题：' + '、'.join(sorted(unknown)))
    return tuple(sorted(set(values)))


def make_outline(topics, required):
    if not isinstance(topics, (list, tuple)):
        raise ValueError('课次主题须为列表')
    names = tuple(sorted({identifier(item) for item in topics}))
    return TopicOutline(names, resolve_topics(required, names))
