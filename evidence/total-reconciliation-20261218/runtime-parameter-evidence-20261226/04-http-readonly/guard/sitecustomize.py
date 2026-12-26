import os
import socket
import subprocess
def emit(name):
    with open(os.environ["GATE_LOG"], "a", encoding="ascii") as f:
        f.write(name + "\n")
def deny(*a, **k):
    emit("BLOCKED_ATTEMPT")
    raise RuntimeError("offline guard: operation forbidden")
for target, names in [
    (socket.socket, ("connect", "connect_ex", "bind", "listen", "sendto", "sendmsg")),
    (socket, ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "create_connection")),
    (subprocess.Popen, ("__init__",)),
    (os, ("system", "posix_spawn", "posix_spawnp")),
]:
    for name in names:
        if hasattr(target, name):
            setattr(target, name, deny)
emit("GUARD_ACTIVE")
