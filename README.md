# ESP32 Robot Controller

## 1. Introduction

This project is building a lawn-mowing robot that starts as a manually driven
two-wheel platform and will eventually mow autonomously. Today, the ESP32
controls wheel motors 1 and 2, and a Windows remote sends driving commands over
Wi-Fi. The planned mower adds a third motor for the cutting blade and a
separately configured IP camera. We are building the robot iteratively:

1. **ESP32 controller (available):** Control both wheel motors with Wi-Fi TCP
   socket commands.
2. **Manual remote control (available):** Drive the robot from Windows using
   `robot_client_socket.py`.
3. **Camera and visual remote control (planned):** Add an independent Wi-Fi IP
   camera and a new remote-control app or website that displays its video feed.
4. **Autonomous mowing (planned):** Build a self-driving mower. How to detect
   objects from the camera feed and track the robot's position in the yard are
   open design questions.

## 2. What you need

- An ESP32 robot with MicroPython installed and a USB data cable.
- A Windows PC with Python 3.10 or newer and Thonny. In Thonny, select
  **Tools → Options → Interpreter → MicroPython (ESP32)** and choose the board's
  COM port.
- A Wi-Fi network that lets the PC reach the ESP32.

## 3. Install the project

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
2. In Thonny, open **View → Files** and upload `ESP32/main.py`, `ESP32/go2.py`,
   and the entire `ESP32/robot_socket/` folder to the root of the ESP32
   filesystem. The board should have `/main.py`, `/go2.py`, and
   `/robot_socket/server.py`.

## 4. Start the server on the ESP32

The ESP32 starts the socket server automatically at power-up or after a reset.
Watch Thonny's Shell for the board's IP address and the message that the server
is listening on port `5000`.

The Windows client first tries to connect to `robot-ctrl:5000`. The ESP32
announces `robot-ctrl.local` as its DHCP hostname; whether the short name
`robot-ctrl` resolves depends on your network. If it doesn't, set `FALLBACK_IP`
in `robot_client_socket.py` to the IP address printed in Thonny.

To use the MicroPython REPL instead, connect Thonny to the ESP32 and reset the
board. When the startup message appears, press **Ctrl+C** in Thonny's Shell
within the three-second countdown. This cancels the automatic server launch
and returns you to the `>>>` prompt.

To start the server manually from that prompt, run:

```python
import go2
```

Leave the server running while using the client.

## 5. Manual Remote Control

Connect your PC to the same network as the ESP32.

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

## 6. Target architecture

![Target architecture showing an external app, an independent IP camera, and the robot's motor controls](images/componentsv4.png)

The diagram shows the planned separation between the camera, the robot
controller, and the external application:

1. **ESP32 and motors.** The ESP32 currently drives wheel motors 1 and 2 through
   the wheel motor controller. The target design adds a third motor for the
   cutting blade, with its own motor controller.
2. **Independent IP camera.** The camera is a separate Wi-Fi device with its own
   network address and configuration. The external app or website will receive
   video or still images directly from the camera; the ESP32 is not in the
   video path.
3. **External app and autonomous driving.** The future app or website will
   receive the camera feed and send driving commands separately to the ESP32.
   It will first provide video-assisted manual control. The autonomous version
   will use object detection and yard position tracking to decide where to
   drive and cover the lawn. Those capabilities are still to be designed.
4. **Battery charge level.** A future TCP command will let the external
   application query the ESP32 for the battery's charge level. The command is
   not implemented yet.

The ESP32 exposes a TCP socket on port `5000` for commands over Wi-Fi.

## 7. TCP commands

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
