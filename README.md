<div align="center">

<img src="docs/banner.svg" alt="Python Chat Application" width="100%">

![Python](https://img.shields.io/badge/Python-3.9+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-database-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![TLS](https://img.shields.io/badge/TLS-encrypted-12B5A5?style=for-the-badge)
![WebSocket](https://img.shields.io/badge/WebSocket-web_app-5746D9?style=for-the-badge)
![Tests](https://img.shields.io/badge/pytest-11_tests-FF6B5E?style=for-the-badge&logo=pytest&logoColor=white)

[Screenshots](#-screenshots) • [Features](#-features) • [Architecture](#-architecture) • [Quick start](#-quick-start) • [Commands](#-chat-commands) • [Security](#-security)

</div>

---

## 📖 About

A multi-user chat application written in Python. A threaded socket server connects a Tkinter desktop app, a terminal client and a web app, so everyone shares the same rooms whichever one they use. It started as a basic two-way socket chat and grew to include accounts, encryption, saved history, file sharing and moderation.

## 📸 Screenshots

### 🏠 Home page
<img src="docs/screenshots/home.png" alt="Home page" width="100%">

### 💬 Web dashboard
<img src="docs/screenshots/web-chat.png" alt="Web chat dashboard with rooms sidebar" width="100%">

| 📱 Mobile view | 🔐 Sign up | 🖥️ Desktop app |
|:---:|:---:|:---:|
| <img src="docs/screenshots/mobile.png" alt="Chat on a phone screen" width="220"> | <img src="docs/screenshots/signup.png" alt="Sign up screen" width="300"> | <img src="docs/screenshots/desktop.png" alt="Desktop app in dark mode" width="300"> |

## ✨ Features

| | Feature | Details |
|:---:|---|---|
| 🔐 | **Accounts** | Sign up with profile details, log in with mobile number and password (web); passwords are stored as salted PBKDF2 hashes |
| 🛡️ | **Encryption** | TLS between clients and server, HTTPS when the web app is opened from other devices |
| 💬 | **Chat rooms** | Everyone starts in `general` and can create or switch rooms |
| 🤫 | **Private messages** | Send a message to one person |
| 👍 | **Reactions** | Click a message in the web app to react with an emoji |
| ✏️ | **Edit and delete** | Change or remove your last message in a room |
| 🕘 | **History** | Last 20 messages per room, grouped by date |
| 🟢 | **Live status** | Online users list and typing indicator |
| 🔔 | **Notifications** | Unread count in the window or tab title |
| 📎 | **File sharing** | Send files up to 2 MB from desktop or web; photos preview in the web app |
| 🌙 | **Emoji and dark mode** | Emoji picker and light/dark theme button on desktop |
| 🤖 | **AI assistant** | Ask `@bot` a question (optional, needs an Anthropic API key) |
| 👮 | **Moderation** | Admins can kick, ban and unban |
| 🎨 | **Web dashboard** | Purple glass design with a rooms sidebar, works on phones too |
| 🚦 | **Limits** | Login rate limit and a cap on online users |

## 🏗 Architecture

```mermaid
flowchart LR
    D["🖥️ Desktop app<br/>main.py"] -- TLS --> S
    T["⌨️ Terminal<br/>client.py"] -- TLS --> S
    B["🌐 Browser"] -- HTTPS / WebSocket --> W["web.py"]
    W -- TLS --> S["⚙️ server.py<br/>port 5000"]
    S --> DB[("🗄️ chat.db")]
    S -. "@bot" .-> AI["🤖 bot.py → Anthropic API"]
```

The server runs one thread per connected client. Messages are newline-terminated lines of text, so two quick messages never merge.

## 🚀 Quick start

**1. Clone and install**

```bash
git clone https://github.com/tarunsaxena2/Python-Chat-Application.git
cd Python-Chat-Application
pip install cryptography aiohttp
```

The desktop app uses Tkinter. On Linux you may need `sudo apt install python3-tk`.

**2. Create the certificate (once)**

```bash
python make_cert.py
```

> [!TIP]
> Run `python start.py` to create the certificate, start the server and web app, and open the browser in one step. On Windows you can double-click `start.bat`.

Or start each part yourself:

**3. Start the server**

```bash
python server.py
```

**4. Open a client in another terminal**

| Client | Command |
|---|---|
| Desktop | `python main.py` |
| Terminal | `python client.py` |
| Web | `python web.py`, then open `http://localhost:8443` |

> [!NOTE]
> On your own computer the web app uses plain `http`, so there is no warning. Other devices use `https`, and the browser warns because you created the certificate yourself.

<details>
<summary><b>🌍 Connect from other devices</b></summary>

1. Run `python make_cert.py <server-ip>` on the server computer.
2. Start `python server.py 0.0.0.0` (and `python web.py 0.0.0.0` for browsers).
3. Desktop users need the project and **only** `cert.pem`, then run `python main.py <server-ip>`.
4. Browser users open `https://<server-ip>:8443`.

Never share `key.pem`.
</details>

<details>
<summary><b>⚙️ Optional settings</b></summary>

| Variable | Purpose | Default |
|---|---|---|
| `CHAT_ADMINS` | Comma-separated admin names (sign up with them first) | none |
| `CHAT_MAX_USERS` | Maximum users online | 50 |
| `ANTHROPIC_API_KEY` | Enables `@bot` (also `pip install anthropic`) | none |

```bash
export CHAT_ADMINS=YourName          # macOS / Linux
$env:CHAT_ADMINS="YourName"          # Windows PowerShell
```
</details>

## 🌐 Using the web app

| To do this | Do this |
|---|---|
| Switch room | Click a room in the sidebar, or type `/join <room>` |
| React to a message | Click the message and pick an emoji; pick it again to remove it |
| Send a file or photo | Click 📎 (up to 2 MB); photos preview in the chat |

Files and photos are not saved in history.

## ⌨️ Chat commands

| Command | What it does |
|---|---|
| `/join <room>` | Switch to another room |
| `/msg <name> <text>` | Send a private message |
| `/edit <text>` | Edit your last message |
| `/delete` | Delete your last message |
| `@bot <question>` | Ask the AI assistant |
| `/kick <name>` | Disconnect a user (admin) |
| `/ban <name>` / `/unban <name>` | Block or unblock a user (admin) |
| `exit` | Leave the chat |

## 📂 Project structure

```text
├── start.py          # starts server and web app together
├── server.py         # chat server
├── connection.py     # login shared by the clients
├── main.py           # starts the desktop app
├── layout.py         # Tkinter window
├── client.py         # terminal client
├── web.py            # web server and WebSocket bridge
├── web/              # home page, chat dashboard, images
├── bot.py            # @bot assistant
├── make_cert.py      # creates the TLS certificate
├── tests/            # pytest tests
└── docs/             # banner and screenshots
```

## 🧪 Tests

```bash
pip install pytest
python -m pytest
```

Stop your running server first, because the tests use port 5000.

## 🔒 Security

- Passwords are never stored in plain text.
- After 5 failed logins or new signups from one IP address, it must wait 5 minutes.
- Messages are **not** end-to-end encrypted: the server can read them and `chat.db` stores them as plain text.
- Questions to `@bot` are sent to the Anthropic API.
- This is a learning project. Use a self-made certificate only with people you trust.

## 👨‍💻 Author

<div align="center">

<img src="web/tarun.webp" alt="Author photo" width="120">

**Tarun Saxena**

[![GitHub](https://img.shields.io/badge/GitHub-tarunsaxena2-181717?style=for-the-badge&logo=github)](https://github.com/tarunsaxena2)
[![Email](https://img.shields.io/badge/Email-contact-EA4335?style=for-the-badge&logo=gmail&logoColor=white)](mailto:tarunsaxena923@gmail.com)

⭐ If you like this project, give it a star.
</div>
