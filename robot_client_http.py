"""Console client for controlling the ESP32 robot server."""

import msvcrt
import time
from urllib.parse import urljoin

import requests


ROBOT_SERVER = "http://robot-ctrl/"
COMMAND_ENDPOINTS = {
    " ": "api/stop",
    "w": "api/forward",
    "s": "api/backward",
    "a": "api/left",
    "d": "api/right",
}


def send_command(command: str) -> None:
    """Send a command to the robot server and print its response."""
    endpoint = urljoin(ROBOT_SERVER, COMMAND_ENDPOINTS[command])

    try:
        response = requests.get(endpoint, timeout=2)
        try:
            response_body = response.json()
        except ValueError:
            response_body = response.text.strip()
        print(f"  Response ({response.status_code}): {response_body}")
    except requests.RequestException as error:
        print(f"  Response: unable to reach robot server ({error})")


def main() -> None:
    print("Robot controller")
    print(f"Server: {ROBOT_SERVER}")
    print("Controls: W forward | S backward | A left | D right | Space stop")
    print("Press Q or Esc to quit.")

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
            send_command(normalized_key)
        else:
            print("  Unknown key. Use W, A, S, D, Space, or Q.")


if __name__ == "__main__":
    main()
