import time
import network
import machine

from robot_socket.config import SSID, PASSWORD, HOSTNAME
from robot_socket.server import start_server


# Connect to Wi‑Fi as a client on the local network.
wifi = network.WLAN(network.STA_IF)
wifi.active(True)
time.sleep(1)

# Set a host name that may be visible on the local network.
# This is useful for naming the board, but socket clients typically still
# connect by IP unless mDNS/DNS resolution is available.
wifi.config(dhcp_hostname=HOSTNAME)

print('📡 Connecting to Wi‑Fi...')
wifi.connect(SSID, PASSWORD)

while not wifi.isconnected():
    time.sleep(1)

ip_address = wifi.ifconfig()[0]
print('✅ Wi‑Fi connected')
print('IP:', ip_address)
print('Hostname:', HOSTNAME)

start_server(host='0.0.0.0', port=5000)

# Keep the board alive in case the server exits unexpectedly.
machine.reset()
