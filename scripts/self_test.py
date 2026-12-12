#!/usr/bin/env python3
"""Offline regression tests for the traceable-schematic helper.

Uses only the bundled synthetic example. No platform case, benchmark score or
scientific validity claim is produced.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "scripts" / "schematic_tool.py"
EXAMPLE = ROOT / "assets" / "example_scene.json"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_tool_module():
    spec = importlib.util.spec_from_file_location("schematic_tool_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_cli(arguments, cwd, expected=(0,)):
    completed = subprocess.run(
        [sys.executable, str(TOOL), *map(str, arguments)],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=120,
        check=False,
    )
    if completed.returncode not in expected:
        raise AssertionError(
            f"CLI exit {completed.returncode}, expected {expected}: {' '.join(map(str, arguments))}\n"
            f"stdout={completed.stdout[-1200:]}\nstderr={completed.stderr[-1200:]}"
        )
    return completed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", help="Optional JSON report path")
    args = parser.parse_args()
    tests = []

    def record(name, function):
        try:
            detail = function()
            tests.append({"name": name, "status": "passed", "detail": detail})
        except Exception as exc:
            tests.append({"name": name, "status": "failed", "detail": f"{type(exc).__name__}: {exc}"})

    with tempfile.TemporaryDirectory(prefix="traceable-self-test-") as temporary:
        work = Path(temporary)
        first, second = work / "run-a", work / "run-b"

        def export_example():
            for directory in (first, second):
                formats = "svg,png,pdf,eps,tiff" if directory == first else "svg,png,pdf"
                run_cli(["export", "--spec", EXAMPLE, "--out-dir", directory, "--basename", "figure", "--formats", formats], work)
            return "required formats exported twice; EPS/TIFF exported in the first run"
        record("01_real_svg_png_pdf_export_twice", export_example)

        def deterministic_svg():
            assert sha256(first / "figure.svg") == sha256(second / "figure.svg")
            assert sha256(first / "figure.scene.json") == sha256(second / "figure.scene.json")
            return {"svg_sha256": sha256(first / "figure.svg")}
        record("02_deterministic_editable_sources", deterministic_svg)

        def evidence_verified():
            audit = load_json(first / "figure.validation.json")
            assert audit["valid"] and not audit["errors"]
            checks = [item["quote_check"] for item in audit["evidence_audit"]]
            assert checks == ["verified"] * 4
            assert audit["counts"] == {"sources": 1, "evidence": 4, "entities": 5, "relations": 3, "groups": 1}
            return "4/4 textual evidence excerpts matched"
        record("03_source_quote_and_count_audit", evidence_verified)

        def editable_semantics():
            root = ET.parse(first / "figure.svg").getroot()
            ns = {"s": "http://www.w3.org/2000/svg", "i": "http://www.inkscape.org/namespaces/inkscape"}
            layers = root.findall(".//s:g[@i:groupmode='layer']", ns)
            assert "Noto Sans CJK SC" in root.attrib.get("font-family", "")
            assert len(layers) >= 6
            assert len(root.findall(".//s:text", ns)) >= 10
            relations = {item.attrib["id"]: item for item in root.findall(".//s:g", ns) if item.attrib.get("id", "").startswith("relation-")}
            activation = [node.attrib for node in relations["relation-R1"].findall(".//s:polygon", ns)]
            inhibition = [node.attrib for node in relations["relation-R3"].findall(".//s:line", ns)]
            assert activation and activation[0].get("data-marker") == "arrow"
            assert inhibition and inhibition[0].get("data-marker") == "bar"
            assert not root.findall(".//s:marker", ns), "symbols must not rely on SVG markers"
            assert root.find(".//s:g[@id='group-C']", ns) is not None
            assert root.find(".//s:g[@id='node-A']", ns) is not None
            return "editable text/layers, explicit activation arrow and inhibition bar, containment group verified"
        record("04_editable_svg_and_relation_symbols", editable_semantics)

        def raster_and_pdf():
            manifest = load_json(first / "figure.manifest.json")
            artifacts = {item["format"]: item for item in manifest["artifacts"]}
            assert (artifacts["png"]["pixel_width"], artifacts["png"]["pixel_height"]) == (2126, 1240)
            assert (first / "figure.pdf").read_bytes().startswith(b"%PDF-")
            assert not manifest["export_failures"]
            return {"png": "2126x1240 at 300 dpi", "pdf_header": True}
        record("05_export_dimensions_and_pdf_signature", raster_and_pdf)

        def optional_formats():
            manifest = load_json(first / "figure.manifest.json")
            artifacts = {item["format"]: item for item in manifest["artifacts"]}
            assert "eps" in artifacts and "tiff" in artifacts
            assert (artifacts["tiff"]["pixel_width"], artifacts["tiff"]["pixel_height"]) == (2126, 1240)
            assert all(abs(value - 300) <= 1 for value in artifacts["tiff"]["dpi"])
            assert not manifest["export_failures"]
            return {"eps": "nonempty", "tiff": "2126x1240 at 300 dpi", "tiff_bytes": artifacts["tiff"]["bytes"]}
        record("05b_optional_eps_tiff_export", optional_formats)

        def missing_evidence_fails():
            scene = load_json(EXAMPLE)
            scene["sources"][0]["path"] = str(EXAMPLE.parent / "example_material.txt")
            del scene["entities"][0]["evidence_ids"]
            path = work / "missing-evidence.json"
            path.write_text(json.dumps(scene, ensure_ascii=False), encoding="utf-8")
            run_cli(["validate", "--spec", path, "--audit", work / "missing-audit.json"], work, expected=(1,))
            audit = load_json(work / "missing-audit.json")
            assert any(item["code"] == "evidence_missing" for item in audit["errors"])
            return "missing evidence produced nonzero validation exit"
        record("06_missing_evidence_failure_case", missing_evidence_fails)

        def quote_mismatch_fails():
            scene = load_json(EXAMPLE)
            scene["sources"][0]["path"] = str(EXAMPLE.parent / "example_material.txt")
            scene["evidence"][0]["quote"] = "这段引文不存在于合成材料。"
            path = work / "wrong-quote.json"
            path.write_text(json.dumps(scene, ensure_ascii=False), encoding="utf-8")
            run_cli(["validate", "--spec", path, "--audit", work / "wrong-quote-audit.json"], work, expected=(1,))
            audit = load_json(work / "wrong-quote-audit.json")
            assert any(item["code"] == "quote_mismatch" for item in audit["errors"])
            return "quote mismatch rejected"
        record("07_quote_mismatch_failure_case", quote_mismatch_fails)

        def edit_diff():
            revised = load_json(EXAMPLE)
            revised["entities"][0]["label"] = "编辑后的配体 L"
            path = work / "revised.json"
            path.write_text(json.dumps(revised, ensure_ascii=False), encoding="utf-8")
            run_cli(["diff", "--before", EXAMPLE, "--after", path, "--out", work / "changes.json"], work)
            report = load_json(work / "changes.json")
            assert report["scientific_content_changed"] and report["requires_scientific_review"]
            assert report["change_count"] == 1
            return "semantic edit generated a reviewable change record"
        record("08_source_preserving_edit_diff", edit_diff)

        def contract_preserved():
            case = {
                "case_id": "SYNTHETIC-EXAMPLE-NOT-A-PLATFORM-CASE",
                "output_contract": {
                    "required_files": ["figure.svg", "figure.png", "figure.pdf"],
                    "nested": {"dpi": 300, "keep_unknown_field": [1, 2, 3]},
                },
            }
            path = work / "case.json"
            path.write_text(json.dumps(case), encoding="utf-8")
            run_cli(["finalize", "--case", path, "--out-dir", first, "--basename", "figure"], work)
            result = load_json(first / "result.json")
            assert result["case_id"] == case["case_id"]
            assert result["output_contract"] == case["output_contract"]
            assert result["status"] == "complete"
            return "case_id and every original output_contract value preserved"
        record("09_result_contract_round_trip", contract_preserved)

        def partial_result_path():
            scene = load_json(EXAMPLE)
            scene["sources"][0]["path"] = str(EXAMPLE.parent / "example_material.txt")
            del scene["relations"][0]["evidence_ids"]
            spec_path = work / "partial-scene.json"
            spec_path.write_text(json.dumps(scene, ensure_ascii=False), encoding="utf-8")
            partial = work / "partial"
            run_cli(["export", "--spec", spec_path, "--out-dir", partial, "--basename", "figure", "--formats", "svg", "--allow-incomplete"], work, expected=(2,))
            case = {"case_id": "SYNTHETIC-PARTIAL", "output_contract": {"formats": ["svg", "png"], "preserve": True}}
            case_path = work / "partial-case.json"
            case_path.write_text(json.dumps(case), encoding="utf-8")
            run_cli(["finalize", "--case", case_path, "--out-dir", partial, "--basename", "figure", "--status", "partial"], work)
            result = load_json(partial / "result.json")
            assert result["status"] == "partial" and result["output_contract"] == case["output_contract"]
            assert "DRAFT" in (partial / "figure.svg").read_text(encoding="utf-8")
            return "source-gap draft and partial result retained without claiming completion"
        record("10_partial_completion_result_path", partial_result_path)

        def nested_groups():
            module = load_tool_module()
            scene = load_json(EXAMPLE)
            scene["groups"].append({"id": "P", "label": "外层包含组", "member_ids": ["L"], "evidence_ids": ["E1"]})
            scene["groups"][0]["parent_id"] = "P"
            layout = module.compute_layout(scene)
            assert not layout["ungrouped_groups"]
            assert layout["group_boxes"]["P"]["w"] > layout["group_boxes"]["C"]["w"]
            assert layout["group_boxes"]["P"]["h"] > layout["group_boxes"]["C"]["h"]
            return "parent geometry contains child group and direct member"
        record("11_nested_containment_layout", nested_groups)

        def preflight():
            completed = run_cli(["preflight"], work)
            report = json.loads(completed.stdout)
            assert any(report["backends"].values())
            return {name: value for name, value in report["backends"].items() if value}
        record("12_environment_preflight", preflight)

    report = {
        "schema_version": "1.0",
        "scope": "bundled synthetic example; not a platform benchmark or scientific validation",
        "utc_time": dt.datetime.now(dt.timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "passed": sum(test["status"] == "passed" for test in tests),
        "failed": sum(test["status"] == "failed" for test in tests),
        "tests": tests,
    }
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
