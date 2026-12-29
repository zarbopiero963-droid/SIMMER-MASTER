"""Non-mutating preflight for a clean Linux VPS, never contacts an issuer."""
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import sys


def report():
    try:
        distro = platform.freedesktop_os_release().get("ID") if sys.platform == "linux" else None
    except (OSError, UnicodeError):
        distro = None
    try:
        systemd_pid1 = Path("/proc/1/comm").read_text().strip() == "systemd"
    except (OSError, UnicodeError):
        systemd_pid1 = None
    ports = {}
    for host, port in (("127.0.0.1", 8765), ("0.0.0.0", 443)):
        try:
            with socket.socket() as sock:
                sock.bind((host, port))
        except OSError as exc:
            ports[f"{host}:{port}"] = f"BLOCKED_ERRNO_{exc.errno}"
        else:
            ports[f"{host}:{port}"] = "BIND_AVAILABLE_AT_CHECK"
    return {
        "os": distro,
        "architecture": platform.machine(),
        "target_family": distro in {"debian", "ubuntu"} and platform.machine() == "x86_64",
        "python_ok": sys.version_info >= (3, 11),
        "nginx_installed": shutil.which("nginx") is not None,
        "systemd_pid1": systemd_pid1,
        "disk_free_bytes": shutil.disk_usage(".").free,
        "ram_bytes": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") if sys.platform == "linux" else None,
        "ports": ports,
        "dns_tls_external": "NOT_RUN",
    }


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True))
