"""Start everything with one command: python start.py
Add "desktop" to also open the desktop app: python start.py desktop
Press Ctrl+C to stop."""
import os
import socket
import subprocess
import sys
import time
import webbrowser

FOLDER = os.path.dirname(os.path.abspath(__file__))


def run(script):
    return subprocess.Popen([sys.executable, script], cwd=FOLDER)


def port_open(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_for_port(process, port):
    for _ in range(100):
        if process.poll() is not None:
            sys.exit(f"Could not start (port {port}). Read the error above.")
        if port_open(port):
            return
        time.sleep(0.1)
    sys.exit(f"Port {port} did not open in time")


def main():
    if port_open(5000) or port_open(8443):
        sys.exit("The app is already running. Close the old terminal first.")
    certs = [os.path.join(FOLDER, name) for name in ("cert.pem", "key.pem")]
    if not all(os.path.exists(path) for path in certs):
        if run("make_cert.py").wait() != 0:
            sys.exit("Could not create the certificate. Run: pip install cryptography")

    services = []
    try:
        for script, port in (("server.py", 5000), ("web.py", 8443)):
            services.append(run(script))
            wait_for_port(services[-1], port)
        print("\nReady: http://localhost:8443   (Ctrl+C to stop)\n")
        webbrowser.open("http://localhost:8443")
        if "desktop" in sys.argv[1:]:
            run("main.py")
        while all(process.poll() is None for process in services):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for process in services:
            process.terminate()


if __name__ == "__main__":
    main()
