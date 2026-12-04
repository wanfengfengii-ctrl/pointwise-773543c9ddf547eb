import argparse
import signal
from contextlib import ExitStack
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread

from editor.server import DEFAULT_SAMPLE, build_desk_server, build_editor_server, initialize_local_state


def start_desk(stack, state, seat, key):
    server = stack.enter_context(build_desk_server(state / f'{seat}.sqlite3', seat, key))
    worker = Thread(target=server.serve_forever, name=f'desk-{seat}', daemon=True)
    worker.start()
    stack.callback(worker.join)
    stack.callback(server.shutdown)
    return f'http://127.0.0.1:{server.server_port}'


def serve(state, host, port, key):
    state.mkdir(parents=True, exist_ok=True)
    path = state / 'editor.sqlite3'
    initialize_local_state(path, sample=DEFAULT_SAMPLE)
    with ExitStack() as stack:
        left = start_desk(stack, state, 'L', key)
        right = start_desk(stack, state, 'R', key)
        staff = stack.enter_context(build_editor_server(path, left, right, key, (host, port)))
        print(f'甲席 {left}  乙席 {right}', flush=True)
        print(f'READY http://{host}:{staff.server_port}', flush=True)
        staff.serve_forever()


def stop_on_term(_signum, _frame):
    raise SystemExit(0)


def main():
    parser = argparse.ArgumentParser(description='启动科学馆合讲网页及本机两席')
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--state', type=Path)
    parser.add_argument('--key')
    args = parser.parse_args()
    key = args.key or token_urlsafe(24)
    signal.signal(signal.SIGTERM, stop_on_term)
    try:
        if args.state is None:
            with TemporaryDirectory(prefix='museum-web-') as root:
                serve(Path(root), args.host, args.port, key)
        else:
            serve(args.state, args.host, args.port, key)
    except KeyboardInterrupt:
        return


if __name__ == '__main__':
    main()
