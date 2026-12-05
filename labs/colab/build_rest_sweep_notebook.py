"""Generate the self-contained Colab form from the audited source and inventory."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TARGET = HERE / "SIMMER_SWEEP_REST.ipynb"


def build():
    source = (HERE / "sweep_rest.py").read_text(encoding="utf-8")
    inventory = json.loads((ROOT / "API_INVENTORY.json").read_bytes())
    original = (ROOT / inventory["exact_original_repo_path"]).read_bytes()
    if hashlib.sha256(original).hexdigest() != inventory["sha256"]:
        raise ValueError("Archived OpenAPI digest mismatch")
    routes = tuple(sorted((x["method"], x["path"]) for x in inventory["operations"]))
    material = source + repr(routes)
    runner_digest = hashlib.sha256(material.encode()).hexdigest()
    config = (f"INVENTORY = {routes!r}\nINVENTORY_SHA256 = {inventory['sha256']!r}\n"
              f"RUNNER_SHA256 = {runner_digest!r}\n")
    entry = '''
def colab_run():
    if not conferma_letture:
        print("Nessuna chiamata. Spunta conferma_letture e premi ▶.")
        return
    try:
        from google.colab import files, userdata
        secret = userdata.get("SIMMER_MASTER_READ_API_KEY")
        pin = userdata.get("SIMMER_MASTER_READ_AGENT_ID")
    except Exception:
        print("Abilita l'accesso a entrambi i Segreti esistenti, senza inserirli nel codice.")
        return
    try:
        report = sweep(INVENTORY, secret, pin)
    except ValueError:
        print("Segreti mancanti o non validi: nessun report prodotto.")
        return
    finally:
        del secret, pin

    from tempfile import NamedTemporaryFile
    from pathlib import Path
    report.update(inventory_sha256=INVENTORY_SHA256, runner_source_sha256=RUNNER_SHA256)
    folder = Path("/content")
    with NamedTemporaryFile("w", dir=folder, encoding="utf-8", prefix="simmer-rest-redacted-",
                            suffix=".json", delete=False) as out:
        json.dump(report, out, sort_keys=True, indent=2)
        out.write("\\n")
    print(f"REST: {report['attempted']}/{report['inventory_operations']} tentate. LIVE OFF.")
    for row in report["operations"]:
        if row["attempted"] or row["status"] == "BLOCKED_NO_SAFE_MARKET_ID":
            print(row["method"], row["path_template"], row["status"], row.get("http_status", ""))
    print("Riepilogo:", report["status_counts"])
    print("Il JSON include anche le operazioni bloccate o non eseguite.")
    print("Report nei File di Colab:", Path(out.name).name)
    try:
        files.download(out.name)
    except Exception:
        print("Download automatico non disponibile: usa il pannello File di Colab.")

colab_run()
'''
    intro = """# SIMMER MASTER · Collaudo REST in sola lettura
Consenti a questo notebook di leggere i due Segreti già creati, spunta
**conferma_letture** e premi ▶. Non incollare chiavi nel notebook o in chat.

Classifica l'inventario OpenAPI e tenta soltanto letture nella lista fissa.
Una sola richiesta per rotta, senza paginazione o retry. Nessun ordine,
modifica account, wallet, deposito o uso della modalità LIVE.

Il report contiene solo esiti, tempi e nomi delle rotte. Non è un test
MCP/SDK e non modifica i 24 collaudi formali.
"""
    cell = "# @title Avvia il collaudo REST in sola lettura\nconferma_letture = False # @param {type:\"boolean\"}\n\n"
    nb = {"cells": [{"cell_type": "markdown", "metadata": {}, "source": intro.splitlines(True)},
                    {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
                     "source": (cell + source + "\n" + config + entry).splitlines(True)}],
          "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
          "nbformat": 4, "nbformat_minor": 0}
    return json.dumps(nb, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    TARGET.write_text(build(), encoding="utf-8")
