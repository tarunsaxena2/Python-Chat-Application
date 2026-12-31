"""Run from the project folder with: python -m pytest
Stop your own server first, because the tests use port 5000."""
import importlib.util
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent


def port_open():
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", 5000)) == 0


@pytest.fixture
def chat(tmp_path):
    """A fresh server in a temporary folder, so your chat.db and certificate are safe."""
    assert not port_open(), "Stop the running server first (port 5000 is busy)"
    for file in ("server.py", "bot.py", "connection.py", "make_cert.py"):
        shutil.copy(PROJECT / file, tmp_path)
    subprocess.run([sys.executable, "make_cert.py"], cwd=tmp_path, check=True)
    server = subprocess.Popen([sys.executable, "server.py"], cwd=tmp_path,
                              stdout=subprocess.DEVNULL,
                              env={**os.environ, "CHAT_ADMINS": "Boss", "CHAT_MAX_USERS": "3"})
    for _ in range(50):
        if port_open():
            break
        time.sleep(0.1)

    spec = importlib.util.spec_from_file_location("test_connection", tmp_path / "connection.py")
    connection = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(connection)
    opened = []

    def join(name, action="signup", password="secret1"):
        sock, reader, _ = connection.open_chat("localhost", action, name, password)
        sock.settimeout(5)
        opened.append((sock, reader))
        wait_for(reader, "/users ")  # fully inside the room
        return sock, reader

    yield join

    for sock, reader in opened:
        reader.close()
        sock.close()
    server.terminate()
    server.wait()


def send(user, text):
    user[0].sendall((text + "\n").encode())


def wait_for(reader, text):
    """Return all lines up to the first one containing text."""
    lines = []
    while True:
        line = reader.readline()
        assert line, f"connection closed while waiting for {text!r}"
        lines.append(line)
        if text in line:
            return lines


def test_message_reaches_others(chat):
    ram, sam = chat("Ram"), chat("Sam")
    send(ram, "hello")
    wait_for(sam[1], "Ram: hello")


def test_private_message_is_private(chat):
    ram, sam, tom = chat("Ram"), chat("Sam"), chat("Tom")
    send(ram, "/msg Sam secret-code")
    wait_for(sam[1], "secret-code")
    send(ram, "public")
    assert not any("secret-code" in line for line in wait_for(tom[1], "public"))


def test_rooms_are_separate(chat):
    ram, sam = chat("Ram"), chat("Sam")
    send(sam, "/join college")
    wait_for(sam[1], "/users ")
    send(ram, "only-general")
    wait_for(ram[1], "only-general")
    send(sam, "only-college")
    assert not any("only-general" in line for line in wait_for(sam[1], "only-college"))


def test_new_user_gets_history(chat):
    ram = chat("Ram")
    send(ram, "old news")
    wait_for(ram[1], "old news")
    sam = chat("Sam")
    send(sam, "/join other")
    wait_for(sam[1], "/users ")
    send(sam, "/join general")
    lines = wait_for(sam[1], "/users ")
    assert any(line.startswith("/history ") and "old news" in line for line in lines)
    assert f"--- {datetime.now():%d %b %Y} ---\n" in lines


def test_wrong_password_and_double_login(chat):
    chat("Ram")
    with pytest.raises(ValueError, match="Wrong name or password"):
        chat("Ram", "login", "wrong-password")
    with pytest.raises(ValueError, match="already logged in"):
        chat("Ram", "login")


def test_too_many_attempts(chat):
    for _ in range(5):
        with pytest.raises(ValueError, match="Wrong name"):
            chat("Nobody", "login")
    with pytest.raises(ValueError, match="Too many attempts"):
        chat("Nobody", "login")


def test_edit_and_delete_own_message(chat):
    ram, sam = chat("Ram"), chat("Sam")
    send(ram, "helo")
    wait_for(sam[1], "Ram: helo")
    send(sam, "/delete")  # Sam has no message, so Ram's must stay
    wait_for(sam[1], "no message")
    send(ram, "/edit hello")
    assert wait_for(sam[1], "hello (edited)")[-1].startswith("/update ")
    send(ram, "/delete")
    wait_for(sam[1], "(message deleted)")


def test_admin_can_ban_and_unban(chat):
    boss, sam = chat("Boss"), chat("Sam")
    send(sam, "/ban Boss")
    wait_for(sam[1], "Only an admin")
    send(boss, "/ban Sam")
    wait_for(boss[1], "Sam is banned")
    wait_for(sam[1], "You were banned")
    assert sam[1].readline() == ""  # disconnected
    with pytest.raises(ValueError, match="banned"):
        chat("Sam", "login")
    send(boss, "/unban Sam")
    wait_for(boss[1], "unbanned")
    chat("Sam", "login")


def test_server_full(chat):
    ram, sam, tom = chat("Ram"), chat("Sam"), chat("Tom")
    with pytest.raises(ValueError, match="Server is full"):
        chat("Extra")
    send(tom, "exit")
    wait_for(ram[1], "Tom left")
    chat("Extra")  # a free place again


def test_reaction_toggles(chat):
    ram, sam = chat("Ram"), chat("Sam")
    send(ram, "react to me")
    message_id = wait_for(sam[1], "react to me")[-1].split()[1]
    send(sam, f"/react {message_id} 👍")
    assert '{"\\ud83d\\udc4d": 1}' in wait_for(ram[1], "/react ")[-1]
    send(sam, f"/react {message_id} 👍")  # the same again removes it
    assert wait_for(ram[1], "/react ")[-1].endswith("{}\n")


def test_signup_saves_profile_and_login_by_mobile(chat, tmp_path):
    chat("Boss")  # starts the helpers and proves the server is up
    ctx = ssl.create_default_context(cafile=str(tmp_path / "cert.pem"))

    def ask(**request):
        sock = ctx.wrap_socket(socket.create_connection(("localhost", 5000), 5), server_hostname="localhost")
        sock.sendall((json.dumps(request) + "\n").encode())
        with sock, sock.makefile("r", encoding="utf-8") as reader:
            return reader.readline(), reader.readline()

    first, _ = ask(action="signup", name="Sam", password="secret1", phone="9876543210",
                   email="sam@example.com", fullname="Sam K", register_only=True)
    assert first == "/registered Sam\n"
    ok, profile = ask(action="login", name="9876543210", password="secret1", profile=True)
    assert ok == "/ok Sam\n" and "sam@example.com" in profile
