"""Governance drift checks for AGENTS.md (FU-AGENTS-03, issue #88).

Deterministic checks only. They detect removed sections or key phrases, an
unacknowledged change to AGENTS.md, certification vocabulary drift and
inventory counts that no longer match the evidence files. They cannot prove
that a change was authorized by the owner or that a rule was not weakened in
meaning: AGENTS.md par. 21.1 leaves those to the independent review.
"""
from pathlib import Path
import csv
import hashlib
import json
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RULES = json.loads((ROOT / "tests" / "governance_rules.json").read_text(encoding="utf-8"))
SECTION = re.compile(r"^## (\d+)\. (.+)$", re.M)


def sections(text):
    """Map section number -> (title, body) for the top-level '## N.' headings."""
    marks = list(SECTION.finditer(text))
    out = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out[int(m.group(1))] = (m.group(2).strip(), text[m.start():end])
    return out


def violations(text, rules):
    """Return every deterministic governance violation found in `text`."""
    found = []
    parsed = sections(text)
    expected = [(s["number"], s["title"]) for s in rules["sections"]]
    actual = [(n, parsed[n][0]) for n in sorted(parsed)]
    if actual != expected:
        found.append(("SECTIONS", f"expected {expected}, found {actual}"))
    for number, phrases in rules["key_phrases"].items():
        body = parsed.get(int(number), ("", ""))[1]
        for phrase in phrases:
            if phrase not in body:
                found.append(("KEY_PHRASE", f"par. {number}: {phrase!r}"))
    return found


def agents_text():
    return (ROOT / "AGENTS.md").read_text(encoding="utf-8")


class TestGovernanceDrift(unittest.TestCase):
    def test_agents_md_change_is_acknowledged_in_the_registry(self):
        # A change to AGENTS.md must update this fingerprint in the same PR,
        # which makes the change explicit for the independent review.
        digest = hashlib.sha256((ROOT / "AGENTS.md").read_bytes()).hexdigest()
        self.assertEqual(digest, RULES["agents_md_sha256"],
                         "AGENTS.md changed: update tests/governance_rules.json "
                         "only in a PR authorized under AGENTS.md par. 20")

    def test_permanent_sections_and_key_phrases_are_present(self):
        self.assertEqual(violations(agents_text(), RULES), [])

    def test_registry_covers_every_section_from_0_to_21(self):
        self.assertEqual([s["number"] for s in RULES["sections"]], list(range(22)))

    def test_detector_catches_removed_moved_and_renamed_rules(self):
        text = agents_text()
        phrase = RULES["key_phrases"]["10"][0]
        removed = text.replace(phrase, "", 1)
        self.assertIn(("KEY_PHRASE", f"par. 10: {phrase!r}"), violations(removed, RULES))
        # A phrase moved to another section is not accepted as present.
        moved = removed.replace("## 19. ", phrase + "\n\n## 19. ", 1)
        self.assertIn(("KEY_PHRASE", f"par. 10: {phrase!r}"), violations(moved, RULES))
        renamed = re.sub(r"^## 11\. .+$", "## 11. Ordini", text, count=1, flags=re.M)
        self.assertEqual(violations(renamed, RULES)[0][0], "SECTIONS")
        dropped = re.sub(r"^## 21\. .+$", "### 21. rimossa", text, count=1, flags=re.M)
        self.assertEqual(violations(dropped, RULES)[0][0], "SECTIONS")

    def test_collaborative_governance_guardrails_are_individually_detectable(self):
        # The detection is textual, not a proof of compliance or owner approval.
        text = agents_text()
        required = {
            "4": (
                "Una sola PR in lavorazione alla volta.",
                "**al massimo due PR attive indipendenti, una per autore**",
                "**Una sola attività su VPS o provider alla volta**",
                "**merge sequenziali**",
                "Escludere dalla concorrenza attività che condividono qualsiasi file",
                "Nessuna modifica concorrente dello stesso artefatto, anche se generato.",
                "Dichiarare in #181 l’ordine di integrazione e il responsabile unico del singolo passaggio",
                "Registrare e verificare in #181 ogni cambio di ordine o subentro prima del merge.",
                "Attendere CI post-merge verde prima della successiva integrazione.",
                "I commenti documentano lo stato, non concedono nuovi permessi.",
                "se lo stato è ambiguo, non modificare in parallelo.",
                "solo dopo il merge della PR documentale dedicata e la sua CI post-merge verde",
                "Fino a quel momento resta ammessa **una sola PR applicativa**",
                "Dot e Claude Code sono sviluppatori operativi alla pari, esclusivamente nel perimetro già autorizzato",
                "**due PR applicative contemporanee al massimo, una per sviluppatore**",
                "Nessun nuovo permesso operativo sui provider, nessuna delega o aggiramento delle operazioni riservate al titolare",
                "Roadmap, attività sospese e mandato restano invariati; LIVE OFF, MAINNET WRITE OFF, budget reale 0 €.",
                "nessuna interruzione, riavvio, modifica o carico concorrente VPS, soglia RAM 1,5 GiB invariata",
                "Dopo ogni merge, la seconda PR eventualmente aperta va riallineata a `main`",
                "ripetere test, CI e revisione indipendente in sessione separata sul nuovo SHA esatto",
                "Codex coordina entrambi gli sviluppatori, verifica stato e codice",
                "#181 è il registro condiviso obbligatorio per assegnazioni, avanzamenti, blocchi e consegne.",
                "l'esito del coordinamento non sostituisce i controlli o il revisore indipendente",
                "Un agente indisponibile non blocca il lavoro indipendente e consentito dell'altro",
            ),
            "7": (
                "chi ha implementato una modifica o scritto i test inclusi in quel candidato non ne è revisore indipendente.",
            ),
            "17": (
                "44 PR residue stimate (36 base + 8 riserva, #246 già inclusa)",
                "Codex aggiorna il saldo dopo ogni integrazione verificata dalla CI post-merge",
                "Ogni cinque integrazioni riconciliare stime, sovrapposizioni e riserve",
            ),
            "18": (
                "Nessuna seconda integrazione prima della verifica CI post-merge verde",
            ),
        }
        for number, phrases in required.items():
            for phrase in phrases:
                with self.subTest(section=number, phrase=phrase):
                    self.assertIn(phrase, RULES["key_phrases"][number])
                    self.assertIn(("KEY_PHRASE", f"par. {number}: {phrase!r}"),
                                  violations(text.replace(phrase, "", 1), RULES))

    def test_certification_vocabulary_matches_par_9(self):
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            from provider_certification import catalog
        finally:
            sys.path.remove(str(ROOT / "tests"))
        body = sections(agents_text())[9][1]
        states = set(re.findall(r"^- (PASS|FAIL|BLOCKED|NOT_VERIFIABLE|NOT_RUN|NOT_APPLICABLE)\b", body, re.M))
        self.assertTrue(set(catalog.RESULTS) <= states, (catalog.RESULTS, states))
        for mode in catalog.MODES:
            label = {"READ_ONLY": "READ_ONLY autentico", "SIM_WRITE": "SIM_WRITE autentico"}.get(mode, mode)
            self.assertIn(label, body)

    def test_inventory_counts_in_par_9_match_the_evidence(self):
        body = sections(agents_text())[9][1]
        api = json.loads((ROOT / "API_INVENTORY.json").read_text(encoding="utf-8"))
        ev = ROOT / "evidence" / "provider-coverage-20261209"
        with open(ev / "MCP_137_QUALIFICATION.csv", encoding="utf-8") as f:
            mcp = len(list(csv.DictReader(f)))
        with open(ev / "HARD_REAL_24_QUALIFICATION.csv", encoding="utf-8") as f:
            gates = len(list(csv.DictReader(f)))
        self.assertIn(f"- {api['operations_total']} operazioni REST;", body)
        self.assertIn(f"- {mcp} [contratti MCP canonici]", body)
        self.assertIn(f"- {gates} gate HARD REAL.", body)
        self.assertIn("- 505 voci del registro di riconciliazione;", body)
        report = (ROOT / "MASTER_RECONCILIATION_REPORT.md").read_text(encoding="utf-8")
        self.assertIn("505", report)

    def test_relative_links_resolve(self):
        for target in re.findall(r"\]\((?!https?://)([^)#]+)(?:#[^)]*)?\)", agents_text()):
            self.assertTrue((ROOT / target).exists(), target)

    def test_master_control_is_the_operational_reference(self):
        body = sections(agents_text())[0][1]
        self.assertIn("https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88", body)


if __name__ == "__main__":
    unittest.main()
