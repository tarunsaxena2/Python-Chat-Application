import getpass
import json
import os
import sys
import threading

from connection import open_chat


def receive(reader):
    try:
        with reader:
            for line in reader:
                line = line.rstrip("\n")
                if line.startswith("/typing "):
                    continue
                if line.startswith(("/chat ", "/history ")):
                    print(line.split(" ", 2)[2])
                elif line.startswith("/react "):
                    continue  # reactions are shown in the web app
                elif line.startswith("/update "):
                    print("(changed)", line.split(" ", 2)[2])
                elif line.startswith("/file "):
                    print("(Open the GUI to save files)")
                elif line.startswith("/room "):
                    print(f"--- Room: {line[6:]} ---")
                elif line.startswith("/users "):
                    print("Online:", ", ".join(json.loads(line[7:])))
                else:
                    print(line)
    except OSError:
        pass
    print("Disconnected")
    os._exit(0)  # stop the waiting input()


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    answer = input("Do you have an account? (y/n): ")
    action = "login" if answer.strip().lower() == "y" else "signup"
    name = input("Name: ")
    password = getpass.getpass("Password: ")
    try:
        conn, reader, _ = open_chat(host, action, name, password)
    except ValueError as error:
        print(error)
        return
    except OSError:
        print("Server is not running")
        return
    threading.Thread(target=receive, args=(reader,), daemon=True).start()
    try:
        while True:
            message = input()
            conn.sendall((message + "\n").encode())
            if message == "exit":
                break
    except (OSError, EOFError, KeyboardInterrupt):
        pass
    finally:
        conn.close()


if __name__ == "__main__":
    main()
