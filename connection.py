"""Connecting and logging in, shared by the GUI and the terminal client."""
import json
import os
import socket
import ssl

PORT = 5000
CERT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cert.pem")


def open_chat(host, action, name, password):
    """action is "login" or "signup". Returns (socket, reader, name).

    Raises ValueError if the server refuses, OSError if it cannot be reached.
    """
    if not os.path.exists(CERT):
        raise ValueError("cert.pem not found. Copy it from the server.")
    context = ssl.create_default_context(cafile=CERT)  # trust only our server
    sock = socket.create_connection((host, PORT), timeout=10)
    try:
        sock = context.wrap_socket(sock, server_hostname=host)
        request = {"action": action, "name": name, "password": password}
        sock.sendall((json.dumps(request) + "\n").encode())
        reader = sock.makefile("r", encoding="utf-8", errors="replace")
        reply = reader.readline().rstrip("\n")
        if not reply.startswith("/ok "):
            raise ValueError(reply.removeprefix("/error ") or "Server closed the connection")
        sock.settimeout(None)
        return sock, reader, reply[4:]
    except BaseException:
        sock.close()
        raise
