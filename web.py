"""Browser version. Run server.py first, then: python web.py  ->  http://localhost:8443
Use "python web.py 0.0.0.0" to open it to other devices (then it uses https). Needs: pip install aiohttp"""
import asyncio
import json
import os
import ssl
import sys

from aiohttp import WSMsgType, web

FOLDER = os.path.dirname(os.path.abspath(__file__))
CERT = os.path.join(FOLDER, "cert.pem")
KEY = os.path.join(FOLDER, "key.pem")


def page(filename):
    async def handler(request):
        return web.FileResponse(os.path.join(FOLDER, "web", filename))
    return handler


async def chat(request):
    """One browser WebSocket <-> one connection to the chat server."""
    ws = web.WebSocketResponse(heartbeat=30, max_msg_size=3_000_000)
    await ws.prepare(request)
    writer = None
    try:
        login = await ws.receive_json(timeout=60)
        tls = ssl.create_default_context(cafile=CERT)
        reader, writer = await asyncio.open_connection("127.0.0.1", 5000, ssl=tls, limit=8_000_000)
        first = {key: str(login[key]) for key in ("action", "name", "password")}
        first.update({key: str(login.get(key, "")) for key in ("fullname", "phone", "email")})
        first["register_only"] = first["action"] == "signup"  # then the user logs in
        first["profile"] = True
        first["ip"] = request.remote  # so the server can limit each visitor separately
        writer.write((json.dumps(first) + "\n").encode())

        async def server_to_browser():
            while line := await reader.readline():
                await ws.send_str(line.decode(errors="replace").rstrip("\n"))
            await ws.close()

        task = asyncio.create_task(server_to_browser())
        try:
            async for message in ws:
                if message.type == WSMsgType.TEXT:
                    text = " ".join(message.data.splitlines())
                    if not text.startswith("/file "):
                        text = text[:2000]  # files are size-checked by the chat server
                    writer.write((text + "\n").encode())
                    await writer.drain()
        finally:
            task.cancel()
    except OSError:
        if not ws.closed:
            await ws.send_str("/error Chat server is not running")
    except (ValueError, KeyError, TypeError, asyncio.TimeoutError):
        pass
    finally:
        if writer:
            writer.close()
        await ws.close()
    return ws


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    tls = None  # on this computer only, nothing travels over a network: plain http
    if host not in ("localhost", "127.0.0.1"):
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(CERT, KEY)  # HTTPS, so passwords are not sent in plain text
    app = web.Application()
    app.add_routes([web.get("/", page("home.html")), web.get("/chat", page("index.html")),
                    web.get("/photo", page("tarun.webp")), web.get("/ws", chat),
                    web.static("/img", os.path.join(FOLDER, "web", "img"))])
    web.run_app(app, host=host, port=8443, ssl_context=tls)


if __name__ == "__main__":
    main()
