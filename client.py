import socket

client = socket.socket()

client.connect(("localhost", 5000))

print("Connected to server")

while True:

    message = input("You: ")

    client.send(message.encode())

    if message == "exit":
        break

    reply = client.recv(1024).decode()

    if reply == "exit":
        print("Server disconnected")
        break

    print("Server:", reply)

client.close()