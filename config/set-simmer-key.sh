#!/bin/bash
# Legacy local secret storage. Does not launch any service or contact a provider.
set +x
set -eu
umask 077

# The program text, never the entered value, is passed as an argument.
exec python3 -I -c '
import getpass
import os
import secrets
import shlex
import stat
import sys
import warnings

MAX_INPUT = 8192
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
NAME = "secrets.env"


def read_value():
    if sys.stdin.isatty():
        # Never accept getpass fallback to echoed input.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass("Inserisci la tua chiave Simmer: ")
        raw = value.encode("utf-8")
    else:
        raw = sys.stdin.buffer.read(MAX_INPUT + 2)
        if raw.endswith(b"\n"):
            raw = raw[:-1]
    if not raw or len(raw) > MAX_INPUT or any(b < 32 or b == 127 for b in raw):
        raise ValueError("input")
    return raw.decode("utf-8")


def open_home():
    home = os.environ.get("HOME", "")
    if not home.startswith("/") or home == "/":
        raise ValueError("home")
    parts = home.split("/")[1:]
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError("home")
    fd = os.open("/", DIR_FLAGS)
    try:
        for part in parts:
            child = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o022:
            raise ValueError("home")
        return fd
    except BaseException:
        os.close(fd)
        raise


def check_target(directory):
    try:
        info = os.stat(NAME, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
        raise ValueError("file")


def save_local(value):
    home = open_home()
    try:
        try:
            os.mkdir(".simmer", mode=0o700, dir_fd=home)
        except FileExistsError:
            pass
        directory = os.open(".simmer", DIR_FLAGS, dir_fd=home)
        try:
            info = os.fstat(directory)
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
                raise ValueError("directory")
            check_target(directory)
            temp = ".secrets.env." + secrets.token_hex(16) + ".tmp"
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
            try:
                # The fixed disabled flag and a shell-literal value preserve the
                # legacy file format without evaluating user input.
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    stream.write("SIMMER_API_KEY=" + shlex.quote(value) + "\n")
                    stream.write("SIMMER_MCP_ALLOW_LIVE=false\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                check_target(directory)
                os.replace(temp, NAME, src_dir_fd=directory, dst_dir_fd=directory)
                os.fsync(directory)
            finally:
                try:
                    os.unlink(temp, dir_fd=directory)
                except FileNotFoundError:
                    pass
        finally:
            os.close(directory)
    finally:
        os.close(home)


try:
    save_local(read_value())
except (OSError, EOFError, ValueError, UnicodeError, getpass.GetPassWarning, KeyboardInterrupt):
    # No exception details or secret values are printed.
    print("ERRORE: input o percorso privato non valido; nessun avvio di servizi.",
          file=sys.stderr)
    sys.exit(1)

print("Chiave salvata nel file privato. LIVE disabilitato; nessun servizio avviato.")
'
