"""Generate one Colab notebook with separate REST and pinned MCP/SDK sections."""
import csv
import hashlib
import io
import runpy
import json
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
OUT = HERE / "SIMMER_LAB_UNICO.ipynb"
REVIEW = ROOT / "evidence/colab/REST_OPERATION_REVIEW.csv"

SDK_REPORT_DIGESTS = (
    "f8713051aaedde95eba79ac57997422fd54d932a1b32e990f2ad6c791769bc3b",
    "5c4b9da7b0b908868a066aeeb0759b190dd9b081b52378a82d9caf3104a5c82e",
    "c06aa8383abd584a3216b69dfe700da5758990a88ba47bc205a6959647b7e26c",
    "69b129d6731cfa99b0420bd110b3f9c4939017c72433feaf382653d6c28a3960",
)
MCP_REPORT_DIGEST = "081b037e8e2cc17287b2053f3d25e83b60963d5586ded5fa36b1ab63d8f05463"


def inventory_tables():
    sdk_root = ROOT / "evidence/reconciliation-0010/sdk-semantics"
    functions = []
    for i, digest in enumerate(SDK_REPORT_DIGESTS, 1):
        raw = (sdk_root / f"SDK_FAMILIES_{i:02}.tsv").read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Pinned SDK review changed")
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8")), delimiter="\t"):
            if "." not in r["symbol"]:
                functions.append({"inventory_id": r["inventory_id"], "symbol": r["symbol"],
                                  "static_classification": r["desk_classification"],
                                  "authentic_status": "NOT_RUN"})
    if len(functions) != 88 or len({r["inventory_id"] for r in functions}) != 88:
        raise ValueError("SDK function inventory mismatch")
    raw = (ROOT / "evidence/residual-r30/MCP_EVIDENCE_R30.csv").read_bytes()
    if hashlib.sha256(raw).hexdigest() != MCP_REPORT_DIGEST:
        raise ValueError("Pinned MCP review changed")
    mcp = [r for r in csv.DictReader(io.StringIO(raw.decode("utf-8"))) if r["scope"] == "CANONICAL"]
    if len(mcp) != 137 or len({r["tool"] for r in mcp}) != 137:
        raise ValueError("MCP canonical inventory mismatch")
    return {
        "sdk": {"review_digests": list(SDK_REPORT_DIGESTS), "top_level_functions": functions,
                "top_level_function_count": len(functions)},
        "mcp": {"review_digest": MCP_REPORT_DIGEST, "canonical_contract_count": len(mcp),
                "canonical_contracts": [{k: r[k] for k in ("tool", "package", "direct_mcp", "sdk_parity", "hrm")}
                                        for r in mcp]},
    }


def make(*, csv_output=False):
    source = (HERE / "unified_lab.py").read_text(encoding="utf-8")
    index = json.loads((ROOT / "API_INVENTORY.json").read_bytes())
    original = (ROOT / index["exact_original_repo_path"]).read_bytes()
    if hashlib.sha256(original).hexdigest() != index["sha256"]:
        raise ValueError("Archived schema digest changed")
    old = json.loads((ROOT / "evidence/colab/REST_FIRST_11_REDACTED.json").read_bytes())
    if old["inventory_sha256"] != index["sha256"] or len(old["operations"]) != 11:
        raise ValueError("Historical observation set changed")
    prev = json.loads((ROOT / "evidence/colab/REST_LAB_ROUND_2_REDACTED.json").read_bytes())
    blocked = {(m,p): reason for m,p,reason in prev["blocked_inventory"]}
    if prev["inventory_sha256"] != index["sha256"] or len(blocked) != 60:
        raise ValueError("Second historical observation set changed")
    third_raw = (ROOT / "evidence/colab/REST_LAB_ROUND_3_REDACTED.json").read_bytes()
    if hashlib.sha256(third_raw).hexdigest() != "91f94dbffcda01db5dea67b15e20268d7c66d405c4e4516a29c3079d94a45e7f":
        raise ValueError("Pinned third round digest changed")
    third = json.loads(third_raw)
    expected = {(x["method"], x["path"]) for x in index["operations"]}
    round_3 = {(x["method"], x["path_template"]) for x in third["operations"]}
    if (third["openapi_sha256"] != index["sha256"] or round_3 != expected
            or len(third["operations"]) != len(expected)
            or third["live_enabled"] is not False or third["sim_mutations_enabled"] is not False
            or third["hard_real_mcp_promoted"] != 0):
        raise ValueError("Unexpected third round evidence")
    steps = runpy.run_path(str(HERE/"unified_lab.py"))["STEPS"]
    entry = runpy.run_path(str(HERE/"route_review.py"))["entry"]
    allowed = {template:"FIXED_SAFE_SAMPLE_OR_DOCUMENTED_DEPENDENCY" for _,template,*_ in steps}
    allowed["/api/sdk/agents/me"] = "IDENTITY_GATE_AND_FULL_SCHEMA_CHECK"
    allowed["/api/leaderboard/{venue}"] = "HISTORICAL_FULL_SCHEMA_PASS_NO_REPLAY"
    review = [entry(op, blocked.get((op["method"],op["path"])), allowed)
              for op in index["operations"]]
    if csv_output:
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=list(review[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(review)
        return buffer.getvalue()
    all_openapi = json.loads(original)
    paths = all_openapi["paths"]
    components = all_openapi["components"]["schemas"]

    def document(path):
        schema = paths[path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        if not schema:
            return None
        local = {}
        def include(node):
            if isinstance(node, dict):
                if "$ref" in node:
                    prefix = "#/components/schemas/"
                    ref = node["$ref"]
                    if not ref.startswith(prefix) or ref[len(prefix):] not in components:
                        raise ValueError("Unexpected schema reference")
                    key = ref[len(prefix):]
                    if key not in local:
                        local[key] = components[key]
                        include(components[key])
                for child in node.values():
                    include(child)
            elif isinstance(node, list):
                for child in node:
                    include(child)
        include(schema)
        return {"$schema": "https://json-schema.org/draft/2020-12/schema",
                "components": {"schemas": local}, "allOf": [schema]}

    public_reads = ("/api/sdk/skills", "/api/sdk/skills/featured", "/api/leaderboard/{venue}",
                    "/api/sdk/markets/importable", "/api/sdk/markets", "/api/sdk/agents/me",
                    "/api/leaderboard/all", "/api/leaderboard/sdk-agents",
                    "/api/sdk/markets/{market_id}", "/api/sdk/markets/{market_id}/history")
    rates = {"/api/sdk/markets":[60,180,600], "/api/sdk/markets/importable":[6,18,60],
             "/api/sdk/markets/import":[6,18,60], "/api/sdk/context":[20,60,200],
             "/api/sdk/trade":[60,180,600], "/api/sdk/trades/batch":[2,6,20],
             "/api/sdk/trades":[30,90,300], "/api/sdk/positions":[12,36,120],
             "/api/sdk/portfolio":[6,18,60], "/api/sdk/briefing":[10,30,100],
             "/api/sdk/redeem":[20,60,200], "/api/sdk/skills":[300,300,300]}
    config = {"inventory_sha256":index["sha256"], "history":old, "history_2":prev, "history_3":third, "rates":rates, "review": review,
              "inventory_lanes": inventory_tables(),
              "inventory": sorted((x["method"], x["path"]) for x in index["operations"]),
              "schemas": {k:v for k in public_reads if (v := document(k))}}
    config["fingerprint"] = hashlib.sha256((source+json.dumps(config,sort_keys=True)).encode()).hexdigest()

    intro = """# SIMMER MASTER · Laboratorio unico
Nella prima cella scegli la fase, spunta conferma_letture e premi ▶.
Per REST in sola lettura abilita, se Colab lo chiede, i due Segreti già
configurati: SIMMER_MASTER_READ_API_KEY e SIMMER_MASTER_READ_AGENT_ID.
Le altre fasi della prima cella esportano **solo** lo stato o l'inventario
di verifica: non accedono alla rete, ai Segreti o al checkpoint.

Il report REST include i tre lotti redatti precedenti. Il nuovo giro non ripete
i campioni pubblici con esito già acquisito. L'identità è un controllo di
sicurezza per la sessione e va verificata. Il catalogo mirato chiede al massimo
un mercato per pagina, prima della leaderboard skill: deselezionando le pagine
si salta l'acquisizione di nuovi identificativi dal catalogo. Il report resta
separato dal checkpoint privato; non include chiavi o risposte grezze.

Per riprendere nello stesso runtime riesegui la cella. In un runtime nuovo
puoi ripristinare il checkpoint privato **di questa versione** (non caricarlo
in chat o su GitHub). Le evidenze redatte delle versioni precedenti sono
già incluse; un vecchio checkpoint non è compatibile.
Nessun caricamento su Drive, ordine, modifica account o trading LIVE.
"""
    rest = '''# @title Seleziona fase REST o stato dei collaudi
fase = "rest-letture" # @param ["rest-letture", "private-readiness", "sim-readiness", "websocket-readiness", "sdk-inventory", "mcp-inventory"]
conferma_letture = False # @param {type:"boolean"}
pagine_catalogo = True # @param {type:"boolean"}
ripristina_checkpoint = False # @param {type:"boolean"}
scarica_checkpoint_privato = False # @param {type:"boolean"}

'''
    entry = '''
def colab_rest():
    if not conferma_letture:
        print("Nessuna chiamata. Spunta conferma_letture e premi ▶.")
        return
    if fase in READINESS_PHASES:
        output = readiness_report(CONFIG, fase)
        print(fase, output["readiness"]["status"], "| 0 chiamate | LIVE OFF")
        export_report(output)
        return
    if fase != "rest-letture":
        print("Fase non riconosciuta. Nessuna chiamata.")
        return
    try:
        from google.colab import files, userdata
        key = userdata.get("SIMMER_MASTER_READ_API_KEY")
        pin = userdata.get("SIMMER_MASTER_READ_AGENT_ID")
    except Exception:
        print("Consenti l'accesso ai due Segreti già configurati.")
        return
    import fcntl
    folder = Path("/content/simmer-lab-private-" + CONFIG["fingerprint"][:12])
    folder.mkdir(mode=0o700, exist_ok=True)
    checkpoint = folder / "simmer-checkpoint-privato.json"
    try:
        with (folder / "run.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            restore = None
            if ripristina_checkpoint:
                if checkpoint.exists():
                    print("Il runtime contiene già il checkpoint. Deseleziona il ripristino.")
                    return
                uploads = files.upload()
                if len(uploads) != 1:
                    print("Seleziona un solo checkpoint privato.")
                    return
                restore = next(iter(uploads.values()))
            output = run(CONFIG, key, pin, checkpoint, restore=restore, paginate=pagine_catalogo)
    except BlockingIOError:
        print("C'è già una prova in corso.")
        return
    except ImportError:
        print("Il runtime non dispone di jsonschema. Non sono state inviate richieste Simmer.")
        return
    except (ValueError, RecursionError):
        print("Segreti o checkpoint incompatibili. Non sostituire i segreti.")
        return
    finally:
        del key, pin
    print("REST —", output["status_counts"])
    print("Richieste del lotto, identità inclusa:", output["attempts_this_run_including_gate"])
    print("Identità:", output["identity_gate"])
    if output["resume_not_before_utc_epoch"] > time.time():
        print("Rate limit: riprendi dopo", datetime.fromtimestamp(
            output["resume_not_before_utc_epoch"], tz=timezone.utc).isoformat())
    print("LIVE OFF. Nessuna mutazione. Checkpoint privato nei File di Colab.")
    export_report(output, checkpoint if scarica_checkpoint_privato else None)


def export_report(output, checkpoint=None):
    with tempfile.NamedTemporaryFile("wb", dir="/content", prefix="simmer-lab-redacted-",
                                     suffix=".json", delete=False) as report_file:
        report_file.write(encode(output))
    print("JSON da condividere:", Path(report_file.name).name)
    try:
        from google.colab import files
        files.download(report_file.name)
        if checkpoint is not None:
            files.download(str(checkpoint))
    except Exception:
        print("Download automatico non disponibile: usa il pannello File di Colab.")


colab_rest()
'''
    mcp = json.loads((HERE / "SIMMER_MASTER_MCP_TEST_CENTER.ipynb").read_bytes())
    mcp_help = """## Sezione separata: MCP / SDK
L'esecuzione di queste celle è indipendente dal REST. Lascia disattivata la
conferma se stai facendo il lotto REST. La scelta `offline` controlla i
137 schemi canonici e la discovery locale, non 137 invocazioni autentiche.
`provider-read` è il precedente test di salute e identità, già osservato.
`provider-read-sdk` ha i gate SIM originari e non va usato per aggirarli.
L'ultima cella MCP HTTP è separata e spenta per impostazione predefinita.
Può fare un lotto pubblico fisso con un grant locale effimero, senza
Segreti, ordini o esposizione del server. Non certifica ChatGPT remoto.
WebSocket resta BLOCKED_PROVIDER_CONTRACT; i 24 HRM non si promuovono qui.
"""
    public_src = (HERE / "check_public_http.py").read_text(encoding="utf-8")
    dated_r32 = "e8f5a97f95c961c5c66211f921163943eb514f4c"
    public_cell = '''# @title MCP HTTP locale · Letture pubbliche limitate, senza Segreti
conferma_mcp_pubblico = False # @param {type:"boolean"}
profilo_mcp_pubblico = "core-status" # @param ["core-status", "skills-weather", "leaderboard", "venue-polymarket", "sdk-agents", "featured-weather"]

def valida_report_mcp_pubblico(data, profilo, sha):
    import re
    profili = {"leaderboard": ["sm_leaderboards"], "core-status": ["sm_get_health", "sm_get_version_check"],
               "skills-weather": ["sm_skill_catalog"], "venue-polymarket": ["sm_public_venue_leaderboard"],
               "sdk-agents": ["sm_public_sdk_agent_leaderboard"],
               "featured-weather": ["sm_public_featured_skill_weather"]}
    esiti = {"PROVIDER_READ_OBSERVED", "PROVIDER_OBSERVATION_FAILED", "FAILED_CLOSED"}
    base = {"sha", "mode", "status", "transport", "live_enabled", "sim_mutations_enabled",
            "hard_real_mcp_promoted", "discovered"}
    if (type(data) is not dict or profilo not in profili or data.get("sha") != sha
            or data.get("mode") != "public_mcp_http_read"
            or data.get("transport") != "streamable-http-loopback"
            or data.get("live_enabled") is not False or data.get("sim_mutations_enabled") is not False
            or type(data.get("hard_real_mcp_promoted")) is not int or data["hard_real_mcp_promoted"] != 0
            or data.get("status") not in esiti or type(data.get("discovered")) is not int):
        raise ValueError("Report non riconosciuto.")
    attesi = profili[profilo]
    if data["discovered"] not in (0, len(attesi)) or (
        data["status"] != "FAILED_CLOSED" and data["discovered"] != len(attesi)
    ):
        raise ValueError("Discovery difforme.")
    def verifica_riga(row, tool):
        if type(row) is not dict or row.get("tool") != tool:
            raise ValueError("Strumento inatteso.")
        if row.get("status") == "PROVIDER_READ_OBSERVED":
            return set(row) == {"tool", "status", "receipt_sha256", "projection_sha256"} and all(
                type(row[k]) is str and re.fullmatch("[0-9a-f]{64}", row[k])
                for k in ("receipt_sha256", "projection_sha256")
            )
        return (row.get("status") == "PROVIDER_OBSERVATION_FAILED"
                and set(row) == {"tool", "status", "code"} and type(row["code"]) is str
                and re.fullmatch("[A-Z_]{1,60}", row["code"]))
    if profilo == "leaderboard":
        if data.get("tool") != attesi[0]:
            raise ValueError("Strumento inatteso.")
        if data["status"] == "FAILED_CLOSED":
            if set(data) != base | {"tool"}:
                raise ValueError("Campi inattesi.")
        elif not verifica_riga({k:v for k,v in data.items() if k not in base - {"status"}}, attesi[0]):
            raise ValueError("Ricevuta non riconosciuta.")
    else:
        if set(data) != base | {"profile", "observations"} or data["profile"] != profilo or type(data["observations"]) is not list:
            raise ValueError("Profilo del report inatteso.")
        rows = data["observations"]
        if data["status"] == "FAILED_CLOSED":
            if rows:
                raise ValueError("Righe inattese.")
        elif (len(rows) != len(attesi) or not all(verifica_riga(row, tool) for row,tool in zip(rows, attesi))
                or (data["status"] == "PROVIDER_READ_OBSERVED") !=
                all(row["status"] == "PROVIDER_READ_OBSERVED" for row in rows)):
            raise ValueError("Ricevute non riconosciute.")
    return data


def prova_mcp_pubblico():
    if conferma_mcp_pubblico is not True:
        print("Nessuna chiamata Simmer. Spunta la conferma solo per la prova HTTP pubblica.")
        return
    if profilo_mcp_pubblico not in ("core-status", "skills-weather", "leaderboard", "venue-polymarket", "sdk-agents", "featured-weather"):
        print("Profilo non riconosciuto. Nessuna chiamata Simmer.")
        return
    sha = {"venue-polymarket": VENUE_SHA, "sdk-agents": SDK_AGENTS_SHA,
           "featured-weather": FEATURED_WEATHER_SHA}.get(profilo_mcp_pubblico, R32_SHA)
    import hashlib, json, os, re, subprocess, sys, tempfile
    from pathlib import Path
    from urllib.request import urlopen
    work = Path(tempfile.mkdtemp(prefix="simmer-public-http-"))
    repo = work / "repo"
    env = {k: os.environ[k] for k in ("PATH","SYSTEMROOT","WINDIR","HOME","TMP","TEMP") if k in os.environ}
    env["PIP_CONFIG_FILE"] = os.devnull
    env["SIMMER_MCP_ALLOW_LIVE"] = "false"
    def step(argv, timeout):
        return subprocess.run(argv, env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, check=True, timeout=timeout)
    try:
        step(["git","init","-q",str(repo)], 20)
        step(["git","-C",str(repo),"fetch","--depth=1","--no-tags",
              "https://github.com/zarbopiero963-droid/SIMMER-MASTER.git", sha], 90)
        step(["git","-C",str(repo),"checkout","--detach",sha], 40)
        actual = subprocess.check_output(["git","-C",str(repo),"rev-parse","HEAD"], env=env, text=True).strip()
        if actual != sha:
            raise ValueError("Checkout diverso da quello revisionato.")
        runtime = work / "venv"
        step([sys.executable,"-I","-m","venv","--without-pip",str(runtime)], 30)
        python = str(runtime/"bin"/"python")
        wheel = work / "pip-25.3-py3-none-any.whl"
        with urlopen("https://files.pythonhosted.org/packages/44/3c/"
                     "d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/"
                     "pip-25.3-py3-none-any.whl", timeout=30) as stream:
            raw = stream.read(2*1024*1024+1)
        if hashlib.sha256(raw).hexdigest() != "9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd":
            raise ValueError("Wheel pip non verificato.")
        wheel.write_bytes(raw)
        step([python,"-I","-c","import runpy,sys; p=sys.argv[1]; sys.path.insert(0,p); sys.argv=['pip']+sys.argv[2:]; runpy.run_module('pip',run_name='__main__')",
              str(wheel),"--isolated","--disable-pip-version-check","install","--no-index","--no-deps",str(wheel)], 90)
        pip = [python,"-I","-m","pip","--isolated","--disable-pip-version-check"]
        step(pip+["install",str(repo)], 180)
        step(pip+["check"], 30)
        probe = work / "check_public_http.py"
        probe.write_text(PUBLIC_RUNNER, encoding="utf-8")
        report = work / "simmer-public-http-redacted.json"
        subprocess.run([python,"-I",str(probe),"--repo",str(repo),"--sha",sha,"--report",str(report),"--profile",profilo_mcp_pubblico],
                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45, check=False)
        with report.open("rb") as stream:
            payload = stream.read(8193)
        if len(payload)>8192:
            raise ValueError("Report fuori limite.")
        data=valida_report_mcp_pubblico(json.loads(payload), profilo_mcp_pubblico, sha)
        for row in data.get("observations", []):
            print(row["tool"], row["status"], row.get("code",""))
        print(data["status"], data.get("code",""), "| LIVE OFF | 0/24 HRM promossi")
        from google.colab import files
        with tempfile.NamedTemporaryFile("wb",dir="/content",prefix="simmer-http-redacted-",
                                         suffix=".json",delete=False) as output:
            output.write(payload)
        print("JSON da condividere:", Path(output.name).name)
        try:
            files.download(output.name)
        except Exception:
            print("Il JSON è disponibile nel pannello File.")
    except (ImportError,OSError,ValueError,TypeError,subprocess.SubprocessError):
        print("Prova interrotta. Nessuna evidenza positiva per questo tentativo.")

'''
    public_cell += "\nR32_SHA = " + repr(dated_r32) + "\nVENUE_SHA = " + repr("70acb0e2adf805c1790d570aee723718c542609d") + "\nSDK_AGENTS_SHA = " + repr("456e6e8c0e3a2da1963cd6222385a588da7faddd") + "\nFEATURED_WEATHER_SHA = " + repr("7edbc3d7c579a95b22c875865bea5d389c10130d") + "\nPUBLIC_RUNNER = " + repr(public_src) + "\nprova_mcp_pubblico()\n"
    cells = [{"cell_type":"markdown","metadata":{},"source":intro.splitlines(True)},
             {"cell_type":"code","execution_count":None,"metadata":{},"outputs":[],
              "source":(rest+source+"\nCONFIG = "+repr(config)+"\n"+entry).splitlines(True)},
             {"cell_type":"markdown","metadata":{},"source":mcp_help.splitlines(True)},
             *mcp["cells"][1:],
             {"cell_type":"code","execution_count":None,"metadata":{},"outputs":[],
              "source":public_cell.splitlines(True)}]
    return json.dumps({"cells":cells,"metadata":mcp["metadata"],"nbformat":4,"nbformat_minor":0},
                      ensure_ascii=False,indent=2)+"\n"


if __name__ == "__main__":
    OUT.write_text(make(),encoding="utf-8")
    REVIEW.write_text(make(csv_output=True),encoding="utf-8")
