# ESP32 Robot Controller

Drive a two-wheel ESP32 robot over Wi-Fi from a Windows terminal. The ESP32
runs a MicroPython TCP server on port `5000`. The Windows client sends
forward, backward, turn, and stop commands over one connection.

## What you need

- An ESP32 robot with MicroPython installed and a USB data cable.
- A Windows PC with Python 3.10 or newer and Thonny. In Thonny, select
  **Tools → Options → Interpreter → MicroPython (ESP32)** and choose the board's
  COM port.
- A Wi-Fi network that lets the PC reach the ESP32.

## Install the project

Clone the repository in PowerShell, or download and extract it from GitHub:

```powershell
git clone https://github.com/poivronjaune/ESP32-Robot-Ctrl.git
cd ESP32-Robot-Ctrl
```

The Windows client runs directly from `robot_client_socket.py`. It uses
Python's standard library, so you don't need to install any Python packages.

To install the server on the ESP32:

1. In `ESP32/robot_socket/config.py`, set `SSID` and `PASSWORD` to your
   Wi-Fi credentials.
2. In Thonny, open **View → Files** and upload `ESP32/go2.py` and the entire
   `ESP32/robot_socket/` folder to the root of the ESP32 filesystem. The board
   should have `/go2.py` and `/robot_socket/server.py`.

## Start the server on the ESP32

In Thonny's Shell, press **Ctrl+C** if another program is running. At the
MicroPython `>>>` prompt, run:

```python
import go2
```

Wait for the board to print its IP address and report that the socket server
is listening on port `5000`. Leave it running while using the client.

## Run the Windows client

Connect your PC to the same network as the ESP32. The client tries `HOSTNAME`
(`robot-ctrl` by default) first, then `FALLBACK_IP`. Set `FALLBACK_IP` in
`robot_client_socket.py` to the IP address printed in Thonny.

From the project root in PowerShell, run:

```powershell
py robot_client_socket.py
```

| Key | Action |
| --- | --- |
| `W` | Move forward |
| `S` | Move backward |
| `A` | Turn left |
| `D` | Turn right |
| `Space` | Stop |
| `Q` or `Esc` | Quit |

**Space** stops the wheels immediately. The ESP32 also stops them when it detects
a disconnect or goes one second without a valid command. The connection stays
open so the next keypress can move the robot again. After 30 seconds without a
valid command, the server closes the idle connection so another client can
take over. Restart the Windows client if its connection has expired.

Hold a movement key to keep sending commands through Windows key repeat. To
change either timeout, edit `COMMAND_TIMEOUT_MS` or `CLIENT_IDLE_TIMEOUT_MS` in
`ESP32/robot_socket/server.py` and upload the updated file to the board.

## TCP commands

Send one command per line, ending each with `\n`. The server replies with
`OK` or `ERR:<message>`, also followed by `\n`.

| Command | Action |
| --- | --- |
| `F` | Move forward |
| `B` | Move backward |
| `L` | Turn left |
| `R` | Turn right |
| `S` | Stop |

Movement commands default to `500` on both wheels. Append one speed for both
wheels (`F300`), or specify left and right speeds (`F300,200`).
Speeds must be integers from `0` to `1023`. Stop commands take no speeds.
Invalid commands return an error, stop the wheels, and do not renew either
timeout.
