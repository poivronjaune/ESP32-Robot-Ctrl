import socket
import time
import cv2  # Used to capture keyboard inputs[cite: 1]

UDP_IP = "192.168.0.249"  # Replace with your device's IP[cite: 1]
UDP_PORT = 5005
MESSAGE = "STOP"

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.sendto(MESSAGE.encode(), (UDP_IP, UDP_PORT))

# Receive response[cite: 1]
data, addr = sock.recvfrom(1024)
print(f"Received: {data.decode()}")

sock.sendto("STOP".encode(), (UDP_IP, UDP_PORT))

print('---------------------')
print('use a,w,s,d and space to control robot movement')
print('---------------------')

# Create a window so cv2.waitKey can properly capture keystrokes without a camera feed
cv2.namedWindow('Robot Control')

running = True
while running:
    # Press 'q' to exit the loop[cite: 1]
    key_pressed = cv2.waitKey(1) & 0xFF
    if key_pressed == ord('q') or key_pressed == 27:
        print(f"'q' pressed - stopping robot...")
        break
    elif key_pressed == ord(' '):
        sock.sendto("STOP".encode(), (UDP_IP, UDP_PORT))
    elif key_pressed == ord('w'):
        sock.sendto("FORWARD".encode(), (UDP_IP, UDP_PORT))
    elif key_pressed == ord('s'):
        sock.sendto("BACKWARD".encode(), (UDP_IP, UDP_PORT))
    elif key_pressed == ord('a'):
        sock.sendto("LEFT".encode(), (UDP_IP, UDP_PORT))
    elif key_pressed == ord('d'):
        sock.sendto("RIGHT".encode(), (UDP_IP, UDP_PORT))

cv2.destroyAllWindows()
sock.close()[cite: 1]