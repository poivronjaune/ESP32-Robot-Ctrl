# Robot socket control

This folder contains a small Wi-Fi socket server for direct robot control.

## Supported commands

- `F` or `FORWARD`
- `B` or `BACKWARD`
- `L` or `LEFT`
- `R` or `RIGHT`
- `S` or `STOP`

You can also send speed values:

- `F500`
- `F500,300`
- `B400,400`
- `L200`

Speeds must be integers from `0` to `1023`, and stop commands take no speeds.
The server checks each command before calling the motor functions in `wheels.py`.

## Run it

From your ESP32 board, run:

```python
from robot_socket import start_server
start_server()
```

Or use the `go2.py` script at the ESP32 root to connect to Wi-Fi and then start the server.

## Failsafe

The ESP32 stops the wheels when it detects a client disconnect or when no valid
command arrives for `COMMAND_TIMEOUT_MS` (one second by default). The connection
stays open until `CLIENT_IDLE_TIMEOUT_MS` (30 seconds by default), when the
server disconnects it to free the client slot. Invalid commands stop the wheels
and do not renew either deadline.

## Example client

```python
import socket

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.connect(('192.168.1.50', 5000))
sock.sendall(b'F500,500\n')
print(sock.recv(64))
sock.close()
```
