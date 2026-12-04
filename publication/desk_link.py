import json
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


class DeskUnavailable(Exception):
    pass


@dataclass(frozen=True)
class DeskObservation:
    lesson: str
    seat: str
    revision: int
    options: tuple[int, ...]
    choice: dict | None


class DeskLink:
    def __init__(self, left, right, key, timeout=8):
        self.addresses = {'L': left.rstrip('/'), 'R': right.rstrip('/')}
        self.key = key
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({}))

    def _request(self, seat, path, query=None, payload=None, missing=False):
        url = self.addresses[seat] + '/internal/' + path
        if query:
            url += '?' + urlencode(query)
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
        request = Request(url, data=body, headers={'X-Desk-Key': self.key, 'Content-Type': 'application/json'})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                data = json.load(response)
        except HTTPError as error:
            try:
                if missing and error.code == 404:
                    return None
                raise DeskUnavailable(f'{seat} 席未返回可核实的业务结果') from error
            finally:
                error.close()
        except (URLError, OSError, HTTPException, ValueError) as error:
            raise DeskUnavailable(f'{seat} 席应答缺失或不可读') from error
        context = query if query is not None else payload
        if not isinstance(data, dict) or data.get('seat') != seat or data.get('lesson') != context['lesson']:
            raise DeskUnavailable(f'{seat} 席应答的课次或席别不符')
        return data

    def apply_menu(self, seat, lesson, order, step, expected, cards):
        data = self._request(seat, 'apply', payload={'lesson': lesson, 'order': order, 'step': step,
                                                    'expected': expected, 'cards': cards})
        return self._check_effect(data, order, step)

    def retire_choice(self, seat, lesson, order, step, expected, cards, number):
        data = self._request(seat, 'retire', payload={'lesson': lesson, 'order': order, 'step': step,
                                                      'expected': expected, 'cards': cards, 'number': number})
        return self._check_effect(data, order, step)

    def read_state(self, seat, lesson):
        data = self._request(seat, 'state', {'lesson': lesson})
        return DeskObservation(lesson, seat, data['revision'], tuple(data['options']), data['choice'])

    def read_effect(self, seat, lesson, order, step):
        data = self._request(seat, 'effect', {'lesson': lesson, 'order': order, 'step': step}, missing=True)
        return self._check_effect(data, order, step) if data is not None else None

    def read_receipt(self, seat, lesson, number):
        data = self._request(seat, 'receipt', {'lesson': lesson, 'number': number}, missing=True)
        if data is not None and data.get('number') != number:
            raise DeskUnavailable(f'{seat} 席应答的原选题号不符')
        return data

    @staticmethod
    def _check_effect(data, order, step):
        if data.get('order') != order or data.get('step') != step:
            raise DeskUnavailable('生效记录与待核步骤不符')
        return data
