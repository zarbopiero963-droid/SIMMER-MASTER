"""Small systemd notification bridge; non-systemd hosts need no socket."""
import os
import socket


def signal_manager(text):
    address = os.environ.get("NOTIFY_SOCKET")
    if os.name == "nt" or not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.settimeout(1)
        sock.sendto(text.encode("ascii"), address)
