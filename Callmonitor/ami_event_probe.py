import socket
import getpass
import json

HOST = "127.0.0.1"
PORT = 5039
USERNAME = "callmonitor"

def read_message(reader):
    lines = []
    while True:
        line = reader.readline()
        if not line:
            return None
        line = line.decode("utf-8", errors="replace").rstrip("\r\n")
        if not line:
            break
        lines.append(line)

    result = {}
    for line in lines:
        if ":" in line:
            key, value = line.split(":", 1)
            result[key.strip()] = value.strip()
    return result

password = getpass.getpass("AMI password: ")

sock = socket.create_connection((HOST, PORT), timeout=5)
sock.settimeout(None)
reader = sock.makefile("rb")

print("Banner:", reader.readline().decode(errors="replace").strip())

login = (
    "Action: Login\r\n"
    f"Username: {USERNAME}\r\n"
    f"Secret: {password}\r\n"
    "Events: on"
)
sock.sendall((login + "\r\n\r\n").encode())

while True:
    response = read_message(reader)
    if response is None:
        raise ConnectionError("AMI disconnected")
    if response.get("Response") == "Success":
        print("AMI login successful. Waiting for website calls...")
        break
    if response.get("Response") == "Error":
        raise PermissionError(response)

WATCH = {
    "Newchannel", "Newstate", "DialBegin", "DialEnd",
    "BridgeEnter", "BridgeLeave", "Hangup"
}

try:
    while True:
        event = read_message(reader)
        if event is None:
            break

        if event.get("Event") in WATCH:
            print("\n" + "=" * 70)
            print(json.dumps(event, indent=2, ensure_ascii=False))
except KeyboardInterrupt:
    print("\nStopped.")
finally:
    try:
        sock.sendall(b"Action: Logoff\r\n\r\n")
        sock.close()
    except OSError:
        pass
