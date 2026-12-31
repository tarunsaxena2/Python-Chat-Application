import base64
import hashlib
import hmac
import json
import os
import re
import socket
import sqlite3
import ssl
import sys
import threading
import time
from datetime import datetime

import bot

PORT = 5000
MAX_FILE = 2 * 1024 * 1024  # 2 MB
MAX_LINE = 3_000_000  # room for a 2 MB file as base64
clients = {}  # socket -> name
rooms = {}  # socket -> room
last_question = {}  # user name -> time of the last @bot question
# set on the server, for example CHAT_ADMINS=Tarun,Ravi
ADMINS = {n.strip().lower() for n in os.environ.get("CHAT_ADMINS", "").split(",") if n.strip()}
MAX_USERS = int(os.environ.get("CHAT_MAX_USERS", "50"))
# also counts people who are still logging in, so idle connections cannot pile up
slots = threading.BoundedSemaphore(MAX_USERS * 2)
BOT_WAIT = 10  # seconds, to control the API bill
lock = threading.Lock()

FOLDER = os.path.dirname(os.path.abspath(__file__))
tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
DB_FILE = os.path.join(FOLDER, "chat.db")
db = sqlite3.connect(DB_FILE, check_same_thread=False)  # always used under lock
db.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, line TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS users (key TEXT PRIMARY KEY, name TEXT, salt BLOB, hash BLOB)")
if "room" not in [column[1] for column in db.execute("PRAGMA table_info(messages)")]:
    db.execute("ALTER TABLE messages ADD COLUMN room TEXT DEFAULT 'general'")  # keeps old history
if "user" not in [column[1] for column in db.execute("PRAGMA table_info(messages)")]:
    db.execute("ALTER TABLE messages ADD COLUMN user TEXT")  # older messages have no owner
for column in ("fullname", "phone", "email"):  # profile details
    if column not in [c[1] for c in db.execute("PRAGMA table_info(users)")]:
        db.execute(f"ALTER TABLE users ADD COLUMN {column} TEXT DEFAULT ''")
db.execute("CREATE TABLE IF NOT EXISTS reactions (message_id INTEGER, user TEXT, emoji TEXT, "
           "PRIMARY KEY (message_id, user, emoji))")
db.execute("CREATE TABLE IF NOT EXISTS banned (key TEXT PRIMARY KEY)")
if "day" not in [column[1] for column in db.execute("PRAGMA table_info(messages)")]:
    db.execute("ALTER TABLE messages ADD COLUMN day TEXT")  # date is unknown for older messages
db.commit()


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def authenticate(request):
    """Sign up or log in. Returns the user name, or raises ValueError."""
    try:
        data = json.loads(request)
        action, name, password = data["action"], data["name"].strip(), data["password"]
        key = name.lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError("Bad request. Update your client.")

    if action == "signup":
        if not 3 <= len(name) <= 20 or not name.isprintable() or ":" in name:
            raise ValueError("Name must be 3 to 20 characters, without ':'")
        if name.isdigit():
            raise ValueError("Username cannot be only numbers")
        full, phone, email = (str(data.get(k, "")).strip()[:60] for k in ("fullname", "phone", "email"))
        phone = phone.replace(" ", "")
        if phone and not re.fullmatch(r"\+?\d{10,15}", phone):
            raise ValueError("Enter a valid mobile number")
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Enter a valid email")
        if len(password) < 6:
            raise ValueError("Password must be at least 6 characters")
        if key == "bot":
            raise ValueError("This name is reserved")
        salt = os.urandom(16)
        hashed = hash_password(password, salt)
        with lock:
            if phone and db.execute("SELECT 1 FROM users WHERE phone = ?", (phone,)).fetchone():
                raise ValueError("This mobile number is already registered")
            try:
                db.execute("INSERT INTO users (key, name, salt, hash, fullname, phone, email) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)", (key, name, salt, hashed, full, phone, email))
                db.commit()
            except sqlite3.IntegrityError:
                raise ValueError("Name is already registered. Log in instead.")
        return name

    with lock:
        row = db.execute("SELECT name, salt, hash FROM users WHERE key = ? OR phone = ?",
                         (key, name.replace(" ", ""))).fetchone()  # username or mobile number
    if not row or not hmac.compare_digest(row[2], hash_password(password, row[1])):
        raise ValueError("Wrong name or password")
    with lock:
        if db.execute("SELECT 1 FROM banned WHERE key = ?", (row[0].lower(),)).fetchone():
            raise ValueError("You are banned from this server")
    return row[0]


REACTIONS = ("👍", "❤️", "😂", "😮", "😢", "🎉")


def reaction_line(message_id):
    """For example: /react 5 {"👍": 2}. Call while holding lock."""
    rows = db.execute("SELECT emoji, COUNT(*) FROM reactions WHERE message_id = ? GROUP BY emoji",
                      (message_id,)).fetchall()
    return f"/react {message_id} {json.dumps(dict(rows))}"


def react(conn, name, rest):
    """Add the reaction, or remove it if this user already gave it."""
    message_id, _, emoji = rest.partition(" ")
    if not message_id.isdecimal() or len(message_id) > 12 or emoji not in REACTIONS:
        return
    message_id = int(message_id)
    with lock:
        room = rooms[conn]
        found = db.execute("SELECT line FROM messages WHERE id = ? AND room = ?",
                           (message_id, room)).fetchone()
        if not found or found[0].endswith(": (message deleted)"):
            return
        key = (message_id, name, emoji)
        removed = db.execute("DELETE FROM reactions WHERE message_id = ? AND user = ? AND emoji = ?",
                             key).rowcount
        if not removed:
            db.execute("INSERT INTO reactions VALUES (?, ?, ?)", key)
        db.commit()
        send_to_room(room, reaction_line(message_id))


def send_history(conn, room):
    """Send the last 20 messages of a room, oldest first. Call while holding lock."""
    rows = db.execute("SELECT id, line, day FROM messages WHERE room = ? ORDER BY id DESC LIMIT 20",
                      (room,)).fetchall()
    last_day = None
    for message_id, line, day in reversed(rows):
        if day and day != last_day:  # one date heading per day
            date = datetime.strptime(day, "%Y-%m-%d")
            conn.sendall(f"--- {date:%d %b %Y} ---\n".encode())
            last_day = day
        conn.sendall(f"/history {message_id} {line}\n".encode())
        counts = reaction_line(message_id)
        if not counts.endswith(" {}"):
            conn.sendall((counts + "\n").encode())


def send_to_room(room, text, skip=None):
    """Call while holding lock."""
    for conn in list(clients):
        if rooms[conn] == room and conn is not skip:
            try:
                conn.sendall((text + "\n").encode())
            except OSError:
                pass  # its own thread will remove it


def broadcast(text, room, save=False, user=None):
    line = f"[{datetime.now():%H:%M}] {text}"
    print(f"#{room} {line}")
    with lock:
        if save:
            day = f"{datetime.now():%Y-%m-%d}"
            cursor = db.execute("INSERT INTO messages (line, room, user, day) VALUES (?, ?, ?, ?)",
                                (line, room, user, day))
            db.commit()
            line = f"/chat {cursor.lastrowid} {line}"  # the id lets clients update it later
        send_to_room(room, line)


def send_user_list(room):
    with lock:
        names = [name for conn, name in clients.items() if rooms[conn] == room]
        send_to_room(room, "/users " + json.dumps(names))


def send_typing(conn, sender):
    with lock:
        send_to_room(rooms[conn], f"/typing {sender}", skip=conn)


def enter_room(conn, name, room):
    with lock:
        rooms[conn] = room
        conn.sendall(f"/room {room}\n".encode())
        send_history(conn, room)
    broadcast(f"{name} joined", room)
    send_user_list(room)


def change_room(conn, name, room):
    old = rooms[conn]
    if not re.fullmatch(r"[a-z0-9_-]{1,20}", room):
        with lock:
            conn.sendall(b"Use: /join <room> (letters, numbers, - and _ only)\n")
    elif room != old:
        enter_room(conn, name, room)
        broadcast(f"{name} left", old)
        send_user_list(old)


def private_message(conn, sender, rest):
    """Handle "/msg <name> <text>". Only the sender and the receiver get it."""
    with lock:
        # longest name first, so names with spaces work too
        for other, name in sorted(clients.items(), key=lambda c: -len(c[1])):
            if rest.lower().startswith(name.lower() + " "):
                text = rest[len(name):].strip()
                line = f"[{datetime.now():%H:%M}] (private) {sender} -> {name}: {text}\n"
                targets = {conn, other}
                break
        else:
            line = "User not found. Use: /msg <name> <message>\n"
            targets = {conn}
        for target in targets:
            try:
                target.sendall(line.encode())
            except OSError:
                pass


def send_file(conn, sender, payload):
    """Relay a file to the others in the room. It is not saved on the server."""
    try:
        data = json.loads(payload)
        filename = os.path.basename(data["name"].replace("\\", "/"))[:100]
        content = data["data"]
        size = len(base64.b64decode(content, validate=True))
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    if not filename or not filename.isprintable() or size > MAX_FILE:
        with lock:
            conn.sendall(b"File rejected (bad name or bigger than 2 MB)\n")
        return
    room = rooms[conn]
    packet = json.dumps({"from": sender, "name": filename, "data": content})
    broadcast(f"{sender} sent a file - {filename}", room)
    with lock:
        send_to_room(room, "/file " + packet, skip=conn)


def answer_question(question, room):
    broadcast(f"bot: {bot.ask(question)}", room, save=True)


def ask_bot(conn, name, question):
    if time.time() - last_question.get(name, 0) < BOT_WAIT:
        with lock:
            conn.sendall(f"Wait {BOT_WAIT} seconds between @bot questions\n".encode())
        return
    last_question[name] = time.time()
    # separate thread, so the chat does not stop while the bot is thinking
    threading.Thread(target=answer_question, args=(question[:1000], rooms[conn]), daemon=True).start()


attempts = {}  # IP address -> times of recent failed logins and signups
MAX_ATTEMPTS = 5
WINDOW = 300  # seconds


def login(request, ip):
    """authenticate() with a limit on tries from one IP address."""
    if ip in ("127.0.0.1", "::1"):  # web.py runs here and tells us the visitor's IP
        try:
            ip = str(json.loads(request).get("ip", ip))
        except (ValueError, AttributeError):
            pass
    with lock:
        recent = [t for t in attempts.get(ip, []) if time.time() - t < WINDOW]
        if len(recent) >= MAX_ATTEMPTS:
            raise ValueError("Too many attempts. Wait 5 minutes.")
        stamp = time.time()
        attempts[ip] = recent + [stamp]  # counted first, so parallel tries cannot slip in
    name = authenticate(request)
    if '"signup"' not in request:  # a successful login does not count
        with lock:
            if stamp in attempts[ip]:
                attempts[ip].remove(stamp)
    return name


def change_last_message(conn, name, new_text):
    """Edit the sender's last message in this room. new_text None deletes it."""
    with lock:
        room = rooms[conn]
        row = db.execute("SELECT id, line FROM messages WHERE user = ? AND room = ? "
                         "ORDER BY id DESC LIMIT 1", (name, room)).fetchone()
        if not row:
            conn.sendall(b"You have no message to change in this room\n")
            return
        message_id, old = row
        body = "(message deleted)" if new_text is None else f"{new_text} (edited)"
        line = f"{old[:8]}{name}: {body}"  # old[:8] is the original "[HH:MM] "
        owner = None if new_text is None else name  # a deleted message stays deleted
        db.execute("UPDATE messages SET line = ?, user = ? WHERE id = ?", (line, owner, message_id))
        db.commit()
        send_to_room(room, f"/update {message_id} {line}")
        if new_text is None:
            db.execute("DELETE FROM reactions WHERE message_id = ?", (message_id,))
            db.commit()
            send_to_room(room, reaction_line(message_id))


def admin_command(conn, admin, command, target):
    """/kick, /ban and /unban, only for the names in CHAT_ADMINS."""
    key = target.lower()
    reply = None
    with lock:
        online = next((c for c, n in clients.items() if n.lower() == key), None)
        if admin.lower() not in ADMINS:
            reply = "Only an admin can do that"
        elif not db.execute("SELECT 1 FROM users WHERE key = ?", (key,)).fetchone():
            reply = f"No such user. Use: {command} <name>"
        elif command == "/unban":
            db.execute("DELETE FROM banned WHERE key = ?", (key,))
            db.commit()
            reply = f"{target} is unbanned"
        elif key in ADMINS:
            reply = "An admin cannot be kicked or banned"
        elif command == "/kick" and not online:
            reply = f"{target} is not online"
        else:
            if command == "/ban":
                db.execute("INSERT OR IGNORE INTO banned VALUES (?)", (key,))
                db.commit()
                reply = f"{target} is banned"
            else:
                reply = f"{target} is kicked"
            if online:
                try:
                    done = "banned" if command == "/ban" else "kicked"
                    online.sendall(f"You were {done} by {admin}\n".encode())
                    online.shutdown(socket.SHUT_RDWR)  # its own thread cleans up
                except OSError:
                    pass
        conn.sendall((reply + "\n").encode())


def serve(conn, ip):
    try:
        handle(conn, ip)
    finally:
        slots.release()


def profile_line(name):
    """The user's own details. Call while holding lock."""
    row = db.execute("SELECT name, fullname, phone, email FROM users WHERE key = ?",
                     (name.lower(),)).fetchone()
    return "/profile " + json.dumps(dict(zip(("username", "fullname", "phone", "email"), row)))


def handle(conn, ip):
    name = None
    try:
        conn.settimeout(10)  # for the handshake and login
        conn = tls.wrap_socket(conn, server_side=True)
        with conn.makefile("r", encoding="utf-8", errors="replace") as reader:
            request = reader.readline(1000)
            with lock:
                full = len(clients) >= MAX_USERS
            if full:  # checked first, so a signup is not half done
                conn.sendall(b"/error Server is full. Try again later.\n")
                return
            try:
                name = login(request, ip)
            except ValueError as error:
                conn.sendall(f"/error {error}\n".encode())
                return
            options = json.loads(request)
            if options.get("register_only"):  # sign up only, log in afterwards
                conn.sendall(f"/registered {name}\n".encode())
                name = None
                return
            conn.settimeout(None)
            with lock:
                taken = name.lower() in (n.lower() for n in clients.values())
                full = len(clients) >= MAX_USERS  # someone may have joined meanwhile
                if not taken and not full:
                    conn.sendall(f"/ok {name}\n".encode())
                    if options.get("profile"):
                        conn.sendall((profile_line(name) + "\n").encode())
                    clients[conn] = name
                    rooms[conn] = "general"
            if full and not taken:
                conn.sendall(b"/error Server is full. Try again later.\n")
                name = None
                return
            if taken:
                conn.sendall(b"/error This user is already logged in\n")
                name = None  # so that "left" is not announced
                return
            enter_room(conn, name, "general")
            while True:
                line = reader.readline(MAX_LINE)
                if not line.endswith("\n"):
                    break  # disconnected, or a line that is too long
                message = line.strip()
                if message == "exit":
                    break
                if message.startswith("/file "):
                    send_file(conn, name, message[6:])
                elif message == "/typing":
                    send_typing(conn, name)
                elif message == "/msg" or message.startswith("/msg "):
                    private_message(conn, name, message[5:].strip())
                elif message == "/join" or message.startswith("/join "):
                    change_room(conn, name, message[5:].strip().lower())
                elif message.split(" ")[0] in ("/kick", "/ban", "/unban"):
                    command, _, target = message.partition(" ")
                    admin_command(conn, name, command, target.strip())
                elif message.startswith("/react "):
                    react(conn, name, message[7:])
                elif message == "/delete":
                    change_last_message(conn, name, None)
                elif message == "/edit" or message.startswith("/edit "):
                    if message[6:].strip():
                        change_last_message(conn, name, message[6:].strip())
                    else:
                        with lock:
                            conn.sendall(b"Use: /edit <new message>\n")
                elif message:
                    broadcast(f"{name}: {message}", rooms[conn], save=True, user=name)
                    if message.lower().startswith("@bot "):
                        ask_bot(conn, name, message[5:].strip())
    except OSError:
        pass
    finally:
        with lock:
            clients.pop(conn, None)
            room = rooms.pop(conn, None)
        conn.close()
        if name:
            if room:
                broadcast(f"{name} left", room)
                send_user_list(room)


def main():
    # Use "python server.py 0.0.0.0" to allow other computers on your network
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    try:
        tls.load_cert_chain(os.path.join(FOLDER, "cert.pem"), os.path.join(FOLDER, "key.pem"))
    except FileNotFoundError:
        sys.exit("Certificate not found. Run: python make_cert.py")
    with socket.create_server((host, PORT)) as server:
        server.settimeout(1)  # lets Ctrl+C work on Windows
        print(f"Server started on {host}:{PORT}")
        try:
            while True:
                try:
                    conn, address = server.accept()
                except socket.timeout:
                    continue
                if not slots.acquire(blocking=False):
                    conn.close()
                    continue
                threading.Thread(target=serve, args=(conn, address[0]), daemon=True).start()
        except KeyboardInterrupt:
            print("Server stopped")


if __name__ == "__main__":
    main()
