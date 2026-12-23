"""What hostd says of the connection (GET /v1/network): "link internet"."""

import json
import os
import socket

s = socket.socket(socket.AF_UNIX)
s.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], "hostd.sock"))
s.sendall(b"GET /v1/network HTTP/1.0\r\nHost: hostd\r\n\r\n")
answer = b"".join(iter(lambda: s.recv(4096), b""))
network = json.loads(answer.split(b"\r\n\r\n", 1)[1])
print(network["link"], network["internet"])
