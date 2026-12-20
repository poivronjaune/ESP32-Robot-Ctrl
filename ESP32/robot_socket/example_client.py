import socket

HOSTNAME = 'robot-ctrl'
FALLBACK_IP = '192.168.1.27'
PORT = 5000


def connect_to_robot():
    for host in (HOSTNAME, FALLBACK_IP):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(3)
            sock.connect((host, PORT))
            print('Connected to robot at:', host)
            return sock
        except OSError:
            continue
    raise OSError('Could not connect to robot on %s or %s' % (HOSTNAME, FALLBACK_IP))


def send_command(command):
    sock = connect_to_robot()
    try:
        sock.sendall((command + '\n').encode('utf-8'))
        response = sock.recv(64).decode('utf-8', 'ignore')
        print('Command:', command)
        print('Response:', response.strip())
    finally:
        sock.close()


if __name__ == '__main__':
    send_command('F')
    send_command('F500,500')
    send_command('L300,300')
    send_command('S')
