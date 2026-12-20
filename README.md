# ESP32 Robot Controller

This project contains:

- `ESP32/`: MicroPython firmware for an ESP32 robot controller. It connects to
  Wi-Fi and starts a small HTTP server for controlling the motors.
- `robot_client.py`: A Windows console client that sends movement commands to
  the ESP32 over HTTP.

The robot server is configured to use the hostname:

```text
http://robot-ctrl/
```

The ESP32 also prints its IP address when it connects to Wi-Fi. Use that
address instead if the `robot-ctrl` hostname cannot be resolved.

## Configure and run the ESP32

1. Open `ESP32/robot_server/config.py`.
2. Set `SSID` and `PASSWORD` to the robot's Wi-Fi network credentials.
3. Copy the contents of `ESP32/` to the ESP32 running MicroPython. Ensure
   `main.py` is on the board so it starts automatically.
4. Reset the ESP32 and wait for the console output showing that it is
   connected and the server has started.

The server exposes these endpoints:

| Action | Endpoint |
| --- | --- |
| Stop | `/api/stop` |
| Forward | `/api/forward` |
| Backward | `/api/backward` |
| Left | `/api/left` |
| Right | `/api/right` |

## Create the Python virtual environment

From the project root on Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

If PowerShell prevents activation, either allow scripts for the current user
with `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or activate from
Command Prompt instead:

```bat
.venv\Scripts\activate.bat
```

Only the `requests` package is required by the console client. The ESP32
firmware uses MicroPython's built-in modules and does not use this virtual
environment.

## Run the robot client

With the virtual environment activated and the ESP32 server running:

```powershell
python robot_client.py
```

Use the following keys:

- `W` — move forward
- `S` — move backward
- `A` — turn left
- `D` — turn right
- `Space` — stop
- `Q` or `Esc` — quit

The client prints each key pressed and the HTTP response returned by the
robot server. Keep the stop key readily available when testing the motors.
