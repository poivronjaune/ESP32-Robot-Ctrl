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

The server will translate each command into the motor functions provided by `wheels.py`.

## Run it

From your ESP32 board, run:

```python
from robot_socket import start_server
start_server()
```

Or use the `go2.py` script at the ESP32 root to connect to Wi-Fi and then start the server.

## Example client

```python
import socket

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.connect(('192.168.1.50', 5000))
sock.sendall(b'F500,500\n')
print(sock.recv(64))
sock.close()
```
