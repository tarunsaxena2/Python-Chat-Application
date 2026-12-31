import base64
import json
import os
import queue
import re
import sys
import threading
import time
from tkinter import *
from tkinter import filedialog, messagebox, simpledialog

from connection import open_chat

MAX_FILE = 2 * 1024 * 1024  # same limit as the server

EMOJIS = ["😀", "😂", "😊", "😍", "😎", "😢", "😡", "👍", "👎", "🙏", "🎉", "🔥", "❤", "✅"]

THEMES = {
    "light": {"bg": "#f0f0f0", "box": "#ffffff", "text": "#000000", "me": "#0000cc",
              "other": "#006400", "private": "#800080", "system": "#707070"},
    "dark": {"bg": "#1e1e1e", "box": "#2b2b2b", "text": "#eeeeee", "me": "#6cb6ff",
             "other": "#7ee787", "private": "#d2a8ff", "system": "#9e9e9e"},
}



def message_tag(line, my_name):
    """Return "private", "me", "other" or "system" for a line received from the server."""
    if re.match(r"\[\d\d:\d\d\] \(private\) ", line):
        return "private"
    match = re.match(r"\[\d\d:\d\d\] (.+?): ", line)
    if not match:
        return "system"
    return "me" if match.group(1) == my_name else "other"


def should_notify(line, my_name):
    """True for chat or private messages sent by someone else."""
    tag = message_tag(line, my_name)
    if tag == "private":
        return f"(private) {my_name} -> " not in line
    return tag == "other"


class ChatWindow:

    def __init__(self, root, title):
        self.root = root
        self.root.title(title)
        self.app_title = title
        self.title = title
        self.unread = 0
        self.root.bind("<FocusIn>", self.clear_unread)
        self.root.geometry("520x450")
        self.client = None
        self.name = "Guest"
        self.inbox = queue.Queue()  # network thread -> GUI thread

        bottom = Frame(root)
        bottom.pack(side=BOTTOM, fill=X, padx=10, pady=10)
        self.send = Button(bottom, text="Send", command=self.send_message)
        self.send.pack(side=RIGHT)
        self.attach = Button(bottom, text="File", command=self.send_file)
        self.attach.pack(side=RIGHT, padx=(0, 5))
        self.file_count = 0
        self.theme = "light"
        self.theme_button = Button(bottom, text="Dark", width=5, command=self.toggle_theme)
        self.theme_button.pack(side=RIGHT, padx=(0, 5))
        self.emoji = Menubutton(bottom, text="😊", relief=RAISED)
        menu = Menu(self.emoji, tearoff=False)
        for i, emoji in enumerate(EMOJIS):
            menu.add_command(label=emoji, columnbreak=(i % 7 == 0),
                             command=lambda e=emoji: self.add_emoji(e))
        self.emoji.config(menu=menu)
        self.emoji.pack(side=RIGHT, padx=(0, 5))
        self.msg = Entry(bottom)
        self.msg.pack(side=LEFT, fill=X, expand=True, padx=(0, 10))
        self.msg.bind("<Return>", lambda event: self.send_message())
        self.msg.bind("<KeyRelease>", self.typing)
        self.last_typing = 0
        self.typing_timer = None
        self.typing_label = Label(root, anchor=W, fg="gray")
        self.typing_label.pack(side=BOTTOM, fill=X, padx=10)

        top = Frame(root)
        top.pack(fill=BOTH, expand=True, padx=10, pady=(10, 0))
        self.users = Listbox(top, width=16)
        self.users.pack(side=RIGHT, fill=Y, padx=(10, 0))
        scroll = Scrollbar(top)
        scroll.pack(side=RIGHT, fill=Y)
        self.chat = Text(top, wrap=WORD, state=DISABLED, yscrollcommand=scroll.set)
        self.chat.pack(side=LEFT, fill=BOTH, expand=True)
        scroll.config(command=self.chat.yview)
        self.chat.tag_config("me", foreground="blue")
        self.chat.tag_config("other", foreground="darkgreen")
        self.chat.tag_config("private", foreground="purple")
        self.chat.tag_config("system", foreground="gray")

        self.apply_theme()
        self.connect()

    def connect(self):
        host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
        while True:
            has_account = messagebox.askyesnocancel(
                "Login", "Do you have an account?\n(No = sign up)", parent=self.root)
            if has_account is None:
                break
            name = simpledialog.askstring("Name", "Your name:", parent=self.root)
            if name is None:
                break
            password = simpledialog.askstring(
                "Password", "Password:", show="*", parent=self.root)
            if password is None:
                break
            try:
                self.client, reader, self.name = open_chat(
                    host, "login" if has_account else "signup", name, password)
            except ValueError as error:
                messagebox.showerror("Error", str(error), parent=self.root)
                continue
            except OSError:
                messagebox.showerror("Error", "Server is not running. Start server.py first.")
                self.disconnected("Not connected")
                return
            threading.Thread(target=self.receive_message, args=(reader,), daemon=True).start()
            self.poll()
            return
        self.root.destroy()  # cancelled

    def show(self, text, tag="system", message_id=None):
        self.chat.config(state=NORMAL)
        tags = (tag, f"msg{message_id}") if message_id else (tag,)
        self.chat.insert(END, text + "\n", tags)
        self.chat.config(state=DISABLED)
        self.chat.see(END)

    def notify(self):
        if self.root.focus_displayof() is None:  # window is not active
            self.unread += 1
            self.root.title(f"({self.unread}) {self.title}")
            self.root.bell()

    def clear_unread(self, event=None):
        self.unread = 0
        self.root.title(self.title)

    def send_file(self):
        path = filedialog.askopenfilename(parent=self.root)
        if not path or not self.client:
            return
        try:
            if os.path.getsize(path) > MAX_FILE:
                messagebox.showerror("Error", "File must be 2 MB or smaller")
                return
            with open(path, "rb") as f:
                data = base64.b64encode(f.read()).decode()
        except OSError as error:
            messagebox.showerror("Error", str(error))
            return
        packet = json.dumps({"name": os.path.basename(path), "data": data})
        try:
            self.client.sendall(("/file " + packet + "\n").encode())
        except OSError:
            self.disconnected("Disconnected from server")

    def offer_file(self, packet):
        """Show a link. Nothing is written to disk until the user clicks it."""
        self.file_count += 1
        tag = f"file{self.file_count}"
        self.chat.tag_config(tag, foreground=THEMES[self.theme]["me"], underline=True)
        self.chat.tag_bind(tag, "<Button-1>", lambda event: self.save_file(packet))
        self.show(f"Click to save {packet['name']} (from {packet['from']})", tag)

    def save_file(self, packet):
        name = os.path.basename(packet["name"].replace("\\", "/"))
        path = filedialog.asksaveasfilename(parent=self.root, initialfile=name)
        if not path:
            return
        try:
            with open(path, "wb") as f:
                f.write(base64.b64decode(packet["data"]))
        except OSError as error:
            messagebox.showerror("Error", str(error))

    def update_message(self, message_id, text):
        """Replace an edited or deleted message where it is on screen."""
        ranges = self.chat.tag_ranges(f"msg{message_id}")
        if not ranges:
            return
        start = str(ranges[0])
        self.chat.config(state=NORMAL)
        self.chat.delete(start, ranges[1])
        self.chat.insert(start, text + "\n", (message_tag(text, self.name), f"msg{message_id}"))
        self.chat.config(state=DISABLED)

    def add_emoji(self, emoji):
        if str(self.msg["state"]) != DISABLED:
            self.msg.insert(INSERT, emoji)
            self.msg.focus_set()

    def toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        self.theme_button.config(text="Light" if self.theme == "dark" else "Dark")
        self.apply_theme()

    def apply_theme(self):
        colors = THEMES[self.theme]
        widgets = [self.root]
        while widgets:  # walk through every widget in the window
            widget = widgets.pop()
            widgets.extend(widget.winfo_children())
            if isinstance(widget, (Tk, Frame)):
                widget.config(bg=colors["bg"])
            elif isinstance(widget, (Text, Listbox, Entry)):
                widget.config(bg=colors["box"], fg=colors["text"])
                if isinstance(widget, (Text, Entry)):
                    widget.config(insertbackground=colors["text"])
                if isinstance(widget, Entry):
                    widget.config(disabledbackground=colors["box"])
            elif isinstance(widget, (Button, Menubutton, Menu)):
                widget.config(bg=colors["bg"], fg=colors["text"])
            elif isinstance(widget, Label):
                widget.config(bg=colors["bg"], fg=colors["system"])
        for tag in ("me", "other", "private", "system"):
            self.chat.tag_config(tag, foreground=colors[tag])
        for i in range(1, self.file_count + 1):
            self.chat.tag_config(f"file{i}", foreground=colors["me"])

    def change_room(self, room):
        self.chat.config(state=NORMAL)
        self.chat.delete("1.0", END)
        self.chat.config(state=DISABLED)
        self.hide_typing()
        self.title = f"{self.app_title} - #{room}"
        self.clear_unread()
        self.show(f"Room: {room}   (type /join <room> to switch)")

    def show_users(self, names):
        self.users.delete(0, END)
        for name in names:
            self.users.insert(END, name)

    def disconnected(self, text):
        self.users.delete(0, END)
        self.show(text)
        self.send.config(state=DISABLED)
        self.attach.config(state=DISABLED)
        self.msg.config(state=DISABLED)
        if self.client:
            self.client.close()
            self.client = None

    def send_message(self):
        message = self.msg.get().strip()
        if not message or not self.client:
            return
        try:
            self.client.sendall((message + "\n").encode())
        except OSError:
            self.disconnected("Disconnected from server")
            return
        self.msg.delete(0, END)
        if message == "exit":
            self.root.destroy()

    def typing(self, event=None):
        """Tell others we are typing, at most once every 2 seconds."""
        text = self.msg.get()
        if not self.client or not text or text.startswith("/"):
            return
        if time.time() - self.last_typing < 2:
            return
        self.last_typing = time.time()
        try:
            self.client.sendall(b"/typing\n")
        except OSError:
            self.disconnected("Disconnected from server")

    def show_typing(self, name):
        if self.typing_timer:
            self.root.after_cancel(self.typing_timer)
        self.typing_label.config(text=f"{name} is typing...")
        self.typing_timer = self.root.after(3000, self.hide_typing)

    def hide_typing(self):
        self.typing_label.config(text="")

    def receive_message(self, reader):
        try:
            with reader:
                for line in reader:
                    self.inbox.put(line.rstrip("\n"))
        except OSError:
            pass
        self.inbox.put(None)  # connection closed

    def poll(self):
        while not self.inbox.empty():
            line = self.inbox.get()
            if line is None:
                self.disconnected("Disconnected from server")
                return
            if line.startswith("/history "):
                # old messages: show them, but no notification
                _, message_id, old = line.split(" ", 2)
                self.show(old, message_tag(old, self.name), message_id)
            elif line.startswith("/chat "):
                _, message_id, text = line.split(" ", 2)
                self.show(text, message_tag(text, self.name), message_id)
                if should_notify(text, self.name):
                    self.hide_typing()
                    self.notify()
            elif line.startswith("/react "):
                pass  # reactions are shown in the web app
            elif line.startswith("/update "):
                _, message_id, text = line.split(" ", 2)
                self.update_message(message_id, text)
            elif line.startswith("/file "):
                self.offer_file(json.loads(line[6:]))
                self.notify()
            elif line.startswith("/room "):
                self.change_room(line[6:])
            elif line.startswith("/typing "):
                self.show_typing(line[8:])
            elif line.startswith("/users "):
                self.show_users(json.loads(line[7:]))
            else:
                self.show(line, message_tag(line, self.name))
                if should_notify(line, self.name):
                    self.hide_typing()
                    self.notify()
        self.root.after(100, self.poll)
