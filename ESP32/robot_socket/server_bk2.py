import select
import socket
from time import ticks_add, ticks_diff, ticks_ms

from .wheels import backward, forward, left, right, stop

DEFAULT_SPEED = 500
COMMAND_TIMEOUT_MS = 1000
MAX_COMMAND_BYTES = 128


def _parse_numbers(text):
    values = []
    for token in text.replace(',', ' ').replace(';', ' ').split():
        try:
            values.append(int(token))
        except ValueError:
            pass
    return values


def _move(direction, left_speed=None, right_speed=None):
    left_speed = DEFAULT_SPEED if left_speed is None else left_speed
    right_speed = DEFAULT_SPEED if right_speed is None else right_speed

    if direction == 'F':
        forward(left_speed, right_speed)
    elif direction == 'B':
        backward(left_speed, right_speed)
    elif direction == 'L':
        left(left_speed, right_speed)
    elif direction == 'R':
        right(left_speed, right_speed)
    elif direction == 'S':
        stop()
    else:
        raise ValueError('Unknown direction: %s' % direction)


def handle_command(raw):
    if isinstance(raw, bytes):
        text = raw.decode('utf-8', 'ignore').strip()
    else:
        text = str(raw).strip()

    if not text:
        return 'OK'

    command = text.upper()
    parts = text.split()
    key = parts[0].upper() if parts else ''

    if key in ('F', 'FORWARD'):
        values = _parse_numbers(text[1:]) if len(text) > 1 else []
        left = values[0] if len(values) >= 1 else DEFAULT_SPEED
        right = values[1] if len(values) >= 2 else left
        _move('F', left, right)
        return 'OK'

    if key in ('B', 'BACKWARD'):
        values = _parse_numbers(text[1:]) if len(text) > 1 else []
        left = values[0] if len(values) >= 1 else DEFAULT_SPEED
        right = values[1] if len(values) >= 2 else left
        _move('B', left, right)
        return 'OK'

    if key in ('L', 'LEFT'):
        values = _parse_numbers(text[1:]) if len(text) > 1 else []
        left = values[0] if len(values) >= 1 else DEFAULT_SPEED
        right = values[1] if len(values) >= 2 else left
        _move('L', left, right)
        return 'OK'

    if key in ('R', 'RIGHT'):
        values = _parse_numbers(text[1:]) if len(text) > 1 else []
        left = values[0] if len(values) >= 1 else DEFAULT_SPEED
        right = values[1] if len(values) >= 2 else left
        _move('R', left, right)
        return 'OK'

    if key in ('S', 'STOP'):
        stop()
        return 'OK'

    # Accept a compact format such as: F700,600 or B400
    if command and command[0] in ('F', 'B', 'L', 'R', 'S'):
        direction = command[0]
        values = _parse_numbers(command[1:])
        if direction == 'S':
            stop()
            return 'OK'
        left = values[0] if len(values) >= 1 else DEFAULT_SPEED
        right = values[1] if len(values) >= 2 else left
        _move(direction, left, right)
        return 'OK'

    raise ValueError('Unsupported command: %s' % text)


def _serve_client(conn):
    # Bound socket I/O even if a client stops reading replies.
    conn.settimeout(0.1)
    poller = select.poll()
    poller.register(conn, select.POLLIN)
    buffer = b''
    deadline = None

    while True:
        wait_ms = -1
        if deadline is not None:
            wait_ms = ticks_diff(deadline, ticks_ms())
            if wait_ms <= 0:
                stop()
                deadline = None
                wait_ms = -1

        newline = buffer.find(b'\n')
        if newline == -1:
            if len(buffer) > MAX_COMMAND_BYTES:
                return
            events = poller.poll(wait_ms)
            if not events:
                continue
            if events[0][1] & (select.POLLERR | select.POLLHUP):
                return
            chunk = conn.recv(64)
            if not chunk:
                return
            buffer += chunk.replace(b'\r', b'\n')
            continue

        if newline > MAX_COMMAND_BYTES:
            return
        message = buffer[:newline].strip()
        buffer = buffer[newline + 1:]
        if not message:
            continue
        try:
            handle_command(message)
        except Exception as exc:
            # A motor command may have failed after changing some outputs.
            stop()
            deadline = None
            conn.sendall(('ERR:%s\n' % exc).encode('utf-8'))
        else:
            deadline = ticks_add(ticks_ms(), COMMAND_TIMEOUT_MS)
            conn.sendall(b'OK\n')


def start_server(host='0.0.0.0', port=5000, backlog=5):
    stop()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((host, port))
        server.listen(backlog)

        print('🤖 Robot socket server listening on %s:%s' % (host, port))

        while True:
            try:
                conn, addr = server.accept()
            except OSError:
                continue

            try:
                print('Client connected:', addr)
                _serve_client(conn)
            except OSError:
                pass
            finally:
                try:
                    stop()
                finally:
                    conn.close()
    finally:
        try:
            stop()
        finally:
            try:
                server.close()
            except OSError:
                pass
