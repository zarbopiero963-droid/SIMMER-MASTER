"""Disable socket creation and connection in the isolated process before starting native MCP."""
import os,sys,ctypes,errno,socket,json
from pathlib import Path
w=Path(sys.argv[1]); sha=sys.argv[2]
assert not any("KEY" in k or "WALLET" in k or "TOKEN" in k for k in os.environ)
s=ctypes.CDLL("libseccomp.so.2")
s.seccomp_init.argtypes=[ctypes.c_uint32];s.seccomp_init.restype=ctypes.c_void_p
s.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];s.seccomp_syscall_resolve_name.restype=ctypes.c_int
s.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint]
s.seccomp_load.argtypes=[ctypes.c_void_p];s.seccomp_release.argtypes=[ctypes.c_void_p]
ctx=s.seccomp_init(0x7fff0000)
if not ctx:raise RuntimeError("no filter")
# Close the network capability before runtime: no inherited socket and
# no subsequent socket/connect syscall. The local asyncio socketpair
# still needs to send internal wakeups; those are not host egress.
for fd in Path('/proc/self/fd').iterdir():
    try: dest=os.readlink(fd)
    except FileNotFoundError:continue
    if dest.startswith("socket:"):raise RuntimeError("inherited socket")
for name in (b"socket",b"connect"):
    nr=s.seccomp_syscall_resolve_name(name)
    if nr<0 or s.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)!=0:raise RuntimeError("cannot add network rule")
if s.seccomp_load(ctx)!=0:raise RuntimeError("cannot load network rule")
s.seccomp_release(ctx)
for domain in (socket.AF_INET,socket.AF_INET6):
    try:
        socket.socket(domain,socket.SOCK_STREAM)
    except OSError as e:
        if e.errno!=errno.EPERM:raise
    else:raise RuntimeError("egress not fenced")
(w/"fence.json").write_text(json.dumps({"socket_ipv4":"EPERM","socket_ipv6":"EPERM","kernel_network_filter":True,"no_inherited_sockets":True,"new_socket_and_connect_denied":True})+"\n")
from simmer_master.rest_reads import SimmerRestReads
def track(*a,**kw):
    with (w/"dispatch-attempts").open("a") as f:f.write("1\n")
    raise AssertionError("MCP negative case tried to use a provider route")
SimmerRestReads._get=track
sys.argv=["simmer_master.mcp_stdio","--build-sha",sha,"--evidence-dir",str(w/"evidence")]
from simmer_master.mcp_stdio import main
main()
