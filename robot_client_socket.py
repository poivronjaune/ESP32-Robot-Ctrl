import socket
import msvcrt
import time

HOSTNAME = 'robot-ctrl'
FALLBACK_IP = '192.168.1.27'
PORT = 5000

COMMAND_ENDPOINTS = {
    " ": "S",
    "w": "F1000,1000",
    "s": "B1000,1000",
    "a": "L1000,1000",
    "d": "R1000,1000",
}

def connect_to_robot():
    for host in (HOSTNAME, FALLBACK_IP):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(3)
            sock.connect((host, PORT))
        except OSError:
            sock.close()
            continue
        print('Connected to robot at:', host)
        return sock
    raise OSError('Could not connect to robot on %s or %s' % (HOSTNAME, FALLBACK_IP))


def send_command(sock, responses, normalized_key_pressed):
    command = COMMAND_ENDPOINTS[normalized_key_pressed]
    sock.sendall((command + '\n').encode('utf-8'))
    response = responses.readline()
    if not response.endswith(b'\n'):
        raise ConnectionError('Robot disconnected before sending a complete response')
    print('Command:', command)
    print('Response:', response.decode('utf-8', 'ignore').strip())


def main() -> None:
    print("Robot controller")
    print(f"Server: {HOSTNAME}:{PORT}")
    print("Controls: W forward | S backward | A left | D right | Space stop")
    print("Press Q or Esc to quit.")

    with connect_to_robot() as sock, sock.makefile('rb') as responses:
        while True:
            if not msvcrt.kbhit():
                time.sleep(0.05)
                continue

            key = msvcrt.getwch()
            normalized_key = key.lower()
            displayed_key = "Space" if key == " " else repr(key)
            print(f"Key pressed: {displayed_key}")

            if normalized_key == "q" or ord(key) == 27:
                print("Stopping robot controller.")
                break

            if normalized_key in COMMAND_ENDPOINTS:
                send_command(sock, responses, normalized_key)
            else:
                print("  Unknown key. Use W, A, S, D, Space, or Q.")


if __name__ == '__main__':
    main()
