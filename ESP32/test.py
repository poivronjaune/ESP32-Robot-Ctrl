from robot_socket import wheels
from robot_socket import server
from time import sleep_ms

sleep_ms(500)
print("Slept for 500 ms")

#wheels.forward()
sleep_ms(500)
wheels.stop()
print("Wheels command: Forward for 500 miliseconds")

sleep_ms(1000)

SPEED = 1000
#server._move('F', left_speed=SPEED, right_speed=SPEED)
sleep_ms(500)
wheels.stop()
print("Socket command: Forward for 500 miliseconds")

sleep_ms(1000)

print("Handle command F:",server.handle_command(b'F'))
sleep_ms(500)
print("Handle command S:",server.handle_command(b'S'))

print("Handle command B:",server.handle_command(b'B'))
sleep_ms(500)
print("Handle command S:",server.handle_command(b'S'))
