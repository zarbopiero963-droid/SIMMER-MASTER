#!/usr/bin/env bash
# Disposable GitHub-hosted runner only. Uses synthetic credentials and loopback.
set -Eeuo pipefail
diagnose() {
  printf 'U-98 proof failed at script line %s\n' "$1" >&2
  sudo systemctl show simmer-mcp.service nginx.service \
    -p ActiveState -p SubState -p Result -p ExecMainCode -p ExecMainStatus -p MainPID >&2 || true
  sudo journalctl -u simmer-mcp.service -b --no-pager -o cat | \
    grep -oE '^Configurazione OAuth/TLS MCP non valida: (CONFIG_SCHEMA|CREDENTIAL_NOT_PRIVATE|CREDENTIAL_FORMAT|OAUTH_CONFIG|RESOURCE_CONFIG|INPUT_UNAVAILABLE|STARTUP_REJECTED)$' >&2 || true
  curl --noproxy '*' --silent --max-time 2 --output /dev/null \
    --write-out 'Backend metadata HTTP %{http_code}\n' -H 'Host: 127.0.0.1:8765' \
    http://127.0.0.1:8765/.well-known/oauth-protected-resource/mcp >&2 || true
  if [[ -n "${stage:-}" && -f "$stage/cert" ]]; then
    curl --noproxy '*' --silent --max-time 2 --cacert "$stage/cert" --output /dev/null \
      --write-out 'Frontend metadata HTTP %{http_code}; TLS verification %{ssl_verify_result}\n' \
      https://127.0.0.1/.well-known/oauth-protected-resource/mcp >&2 || true
  fi
}
trap 'diagnose "$LINENO"' ERR
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "$(ps -p 1 -o comm=)" = systemd
test ! -e /opt/simmer-mcp
test ! -e /etc/simmer-mcp
stage=$(mktemp -d)
fixture_pid=
cleanup() {
  test -z "$fixture_pid" || kill "$fixture_pid" 2>/dev/null || true
  sudo systemctl stop simmer-mcp.service || true
}
trap cleanup EXIT
mkdir -p "$stage/bundle/wheels"
python -m pip wheel . --wheel-dir "$stage/bundle/wheels"
python ops/portable/seal.py "$stage/bundle"
expected=$(sha256sum "$stage/bundle/manifest.json" | cut -d' ' -f1)
sudo install -d -m 700 /opt/simmer-mcp  # the installer refuses an open parent
sudo "$(command -v python)" ops/portable/install.py "$stage/bundle" "$expected" /opt/simmer-mcp/release
# Only after the install: the dynamic user must reach the tree, root alone writes it.
sudo chmod 755 /opt/simmer-mcp
sudo chmod -R a+rX /opt/simmer-mcp/release
sudo install -m 644 ops/mcp-vps/gateway.py /opt/simmer-mcp/gateway.py
sudo install -d -m 700 /etc/simmer-mcp /etc/simmer-mcp/tls
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=127.0.0.1 \
 -addext subjectAltName=IP:127.0.0.1 -keyout "$stage/key" -out "$stage/cert" 2>/dev/null
sudo install -m 600 "$stage/key" /etc/simmer-mcp/tls/key.pem
sudo install -m 644 "$stage/cert" /etc/simmer-mcp/tls/fullchain.pem
# Supply the ephemeral fixture trust anchor inside this disposable installed copy only.
bundle=$(/opt/simmer-mcp/release/venv/bin/python -c 'import certifi; print(certifi.where())')
sudo tee -a "$bundle" < "$stage/cert" >/dev/null
umask 077
cat > "$stage/oauth.json" <<'JSON'
{"resource":"https://127.0.0.1/mcp","issuer":"https://127.0.0.1:9444","introspection_url":"https://127.0.0.1:9444/introspect","client_id":"test-client","subject":"test-subject"}
JSON
printf '%s\n' fixture-private-introspection > "$stage/secret"
sudo install -m 600 "$stage/oauth.json" /etc/simmer-mcp/oauth.json
sudo install -m 600 "$stage/secret" /etc/simmer-mcp/introspection-secret
sudo install -m 644 ops/mcp-vps/simmer-mcp.service /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/simmer-mcp.service
sudo systemctl daemon-reload
python - "$stage" <<'PY' &
import base64, json, ssl, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def do_POST(self):
        params = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        auth = "Basic " + base64.b64encode(b"test-client:fixture-private-introspection").decode()
        good = self.path == "/introspect" and self.headers.get("Authorization") == auth and params.get("token") == ["fixture-private-valid-token"]
        body = json.dumps(dict(active=good, iss="https://127.0.0.1:9444", sub="test-subject", aud="https://127.0.0.1/mcp", exp=int(time.time())+60, scope="simmer:read")).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(body)
server = HTTPServer(("127.0.0.1",9444),Handler)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(sys.argv[1]+"/cert",sys.argv[1]+"/key")
server.socket = ctx.wrap_socket(server.socket,server_side=True)
server.serve_forever()
PY
fixture_pid=$!
sudo systemctl start simmer-mcp.service
sed 's/listen 443 ssl;/listen 127.0.0.1:443 ssl;/; s/mcp.example.test/127.0.0.1/g' ops/mcp-vps/nginx-mcp.conf.example | sudo tee /etc/nginx/conf.d/simmer-mcp-fixture.conf >/dev/null
sudo nginx -t
sudo systemctl restart nginx
for phase in before-restart after-restart; do
  python - "$stage/cert" <<'PY'
import json,ssl,sys,time,urllib.request,urllib.error
base="https://127.0.0.1"
ctx=ssl.create_default_context(cafile=sys.argv[1])
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
def request(path,token=None):
    data=None; headers={}
    if path == "/mcp":
        headers={"Accept":"application/json, text/event-stream","Content-Type":"application/json"}
        data=b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
    if token: headers["Authorization"]="Bearer "+token
    try:
        with opener.open(urllib.request.Request(base+path,data,headers),timeout=10) as res:
            return res.status,res.read()
    except urllib.error.HTTPError as error:
        return error.code,error.read()
# The Debian proof runs on an emulated CPU, where starting Python alone takes seconds.
started=time.monotonic()
while time.monotonic()-started < 60:
    try:
        status,body=request("/.well-known/oauth-protected-resource/mcp")
        if status==200: break
    except OSError: pass
    time.sleep(.2)
else: raise RuntimeError("HTTPS readiness failed")
print(f"HTTPS ready after {time.monotonic()-started:.1f} s")
assert json.loads(body)["resource"]==base+"/mcp"
assert request("/mcp")[0]==401
assert request("/mcp","fixture-invalid")[0]==401
status,body=request("/mcp","fixture-private-valid-token")
assert status==200, status
assert [x["name"] for x in json.loads(body)["result"]["tools"]]==["sm_capabilities"]
try:
    opener.open("http://127.0.0.1:443/mcp",timeout=2)
except (urllib.error.HTTPError, OSError) as exc:
    if isinstance(exc,urllib.error.HTTPError):
        assert exc.code==400
else: raise RuntimeError("plaintext accepted")
PY
  current=$(sudo systemctl show -p MainPID --value simmer-mcp.service)
  test "$current" -gt 0
  if [[ "$phase" == before-restart ]]; then
    original=$current
    sudo systemctl restart simmer-mcp.service
  else
    test "$original" != "$current"
  fi
done
sudo journalctl -u simmer-mcp.service -u nginx --no-pager > "$stage/journal"
if grep -qE 'fixture-private-(introspection|valid-token)' "$stage/journal"; then
  echo 'Synthetic credential detected in journal' >&2
  exit 1
fi
printf 'PASS sealed install, HTTPS auth/denial, restart and log scan; fixture trust only; manifest=%s\n' "$expected"
