# Python Chat Application

## Description
This project is a simple chat application developed using Python Socket Programming.

## Features
- Client and Server communication
- Two-way message exchange
- Simple GUI using Tkinter
- Socket Programming

## Files
- server.py
- client.py
- layout.py
- main.py

## How to Run

Create the certificate once (needs `pip install cryptography`):

```
python make_cert.py
```

For other computers use `python make_cert.py <server-ip>` and copy only
`cert.pem` to them. Never share `key.pem`.

Run the server first:

```
python server.py
```

Then start as many clients as you like, GUI or terminal:

```
python main.py
python client.py
```

The first time, sign up with a name and a password (6+ characters).
Everyone starts in the `general` room. Switch with `/join <room>`.
Use the File button to send a file or photo (up to 2 MB) to your room.
Type `@bot <question>` to ask the AI assistant. On the server, run
`pip install anthropic` and set the `ANTHROPIC_API_KEY` environment variable.
The question is sent to the Anthropic API.
`/edit <new message>` changes your last message in the room, `/delete` removes it.
Admins can use `/kick <name>`, `/ban <name>` and `/unban <name>`. Set
`CHAT_ADMINS=YourName` before starting the server, after you have signed up
that name.
At most 50 users can be online. Change it with the `CHAT_MAX_USERS`
environment variable.
Type `exit` to leave. For other computers on the same network, run
`python server.py 0.0.0.0` and `python main.py <server-ip>`.
Traffic is encrypted with TLS. After 5 failed logins or signups, an IP address
must wait 5 minutes.

## Web version

With the server running, `pip install aiohttp`, then `python web.py` and open
https://localhost:8443. The browser warns about the self-made certificate.

## Author

Tarun Saxena