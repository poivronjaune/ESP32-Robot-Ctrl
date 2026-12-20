import select
import socket
from time import ticks_add, ticks_diff, ticks_ms

from .wheels import backward, forward, left, right, stop

DEFAULT_SPEED = 500
MAX_SPEED = 1023
COMMAND_TIMEOUT_MS = 1000
CLIENT_IDLE_TIMEOUT_MS = 30_000
MAX_COMMAND_BYTES = 128
DIRECTION_ALIASES = {
    'FORWARD': 'F',
    'BACKWARD': 'B',
    'LEFT': 'L',
    'RIGHT': 'R',
    'STOP': 'S',
}


def _parse_speeds(text):
    if not text:
        return []

    # Spaces, commas, and semicolons separate speeds; a missing value is an error.
    speeds = []
    for field in text.replace(';', ',').split(','):
        tokens = field.split()
        if not tokens:
            raise ValueError('Missing speed')
        for token in tokens:
            if len(speeds) == 2:
                raise ValueError('Expected at most two speeds')
            speed = int(token) if token.isdigit() else -1
            if not 0 <= speed <= MAX_SPEED:
                raise ValueError('Speed must be an integer from 0 to %d' % MAX_SPEED)
            speeds.append(speed)
    return speeds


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
    """Validate a complete command line before changing any motor output."""
    if isinstance(raw, bytes):
        raw = raw.decode()
    if not isinstance(raw, str):
        raise TypeError('Expected a command string or bytes')

    text = raw.strip()
    if not text:
        return 'OK'

    key = text.split(None, 1)[0].upper()
    direction = DIRECTION_ALIASES.get(key, key[0])
    if direction not in 'FBLRS':
        raise ValueError('Unsupported command: %s' % text)

    # Skip the full name for aliases, or one character for commands like F300.
    speed_start = len(key) if key in DIRECTION_ALIASES else 1
    speed_text = text[speed_start:].strip()
    if direction == 'S' and speed_text:
        raise ValueError('Stop does not accept speeds')
    speeds = _parse_speeds(speed_text)
    left_speed = speeds[0] if speeds else DEFAULT_SPEED
    right_speed = speeds[1] if len(speeds) > 1 else left_speed
    _move(direction, left_speed, right_speed)
    return 'OK'


def _serve_client(conn):
    # Bound socket I/O even if a client stops reading replies.
    conn.settimeout(0.1)
    poller = select.poll()
    poller.register(conn, select.POLLIN)
    buffer = b''
    motor_deadline = None
    client_deadline = ticks_add(ticks_ms(), CLIENT_IDLE_TIMEOUT_MS)

    while True:
        now = ticks_ms()
        wait_ms = ticks_diff(client_deadline, now)
        if wait_ms <= 0:
            return  # Release the server's only client slot.

        # Stop the wheels before the connection itself expires.
        if motor_deadline is not None:
            motor_wait_ms = ticks_diff(motor_deadline, now)
            if motor_wait_ms <= 0:
                stop()
                motor_deadline = None
            else:
                wait_ms = min(wait_ms, motor_wait_ms)

        # TCP reads may contain a partial line or several complete ones.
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
            motor_deadline = None
            conn.sendall(('ERR:%s\n' % exc).encode('utf-8'))
        else:
            # Only a successfully handled command renews either deadline.
            now = ticks_ms()
            motor_deadline = ticks_add(now, COMMAND_TIMEOUT_MS)
            client_deadline = ticks_add(now, CLIENT_IDLE_TIMEOUT_MS)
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
