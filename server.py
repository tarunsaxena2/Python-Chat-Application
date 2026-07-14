import socket

server = socket.socket()

server.bind(("localhost", 5000))
server.listen(1)

print("Server started")
print("Waiting for client...")

client, address = server.accept()

print("Client connected")

while True:

    message = client.recv(1024).decode()

    if message == "exit":
        break

    print("Client:", message)

    reply = input("Server: ")

    client.send(reply.encode())

    if reply == "exit":
        break

client.close()
server.close()