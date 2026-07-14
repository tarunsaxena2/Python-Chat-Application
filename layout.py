from tkinter import *
import socket
import threading


class ChatWindow:

    def __init__(self, root, title):

        self.root = root
        self.root.title(title)
        self.root.geometry("400x450")

        self.client = socket.socket()

        try:
            self.client.connect(("localhost", 5000))
        except:
            print("Server is not running")

        self.chat = Text(root, width=48, height=22)
        self.chat.pack(pady=10)

        self.msg = Entry(root, width=35)
        self.msg.pack(side=LEFT, padx=10, pady=10)

        self.send = Button(root, text="Send", command=self.send_message)
        self.send.pack(side=RIGHT, padx=10)

        thread = threading.Thread(target=self.receive_message)
        thread.daemon = True
        thread.start()

    def send_message(self):

        message = self.msg.get()

        if message != "":
            self.client.send(message.encode())

            self.chat.insert(END, "You: " + message + "\n")

            self.msg.delete(0, END)

    def receive_message(self):

        while True:

            try:
                message = self.client.recv(1024).decode()

                if message:
                    self.chat.insert(END, "Server: " + message + "\n")

            except:
                break