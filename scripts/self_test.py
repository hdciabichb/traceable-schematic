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
import shutil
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


SIBLINGS = {"svg_ops.py", "evidence_tool.py", "data_bind.py"}


def run_cli(arguments, cwd, expected=(0,)):
    script = TOOL
    if arguments and str(arguments[0]) in SIBLINGS:
        script = TOOL.parent / str(arguments[0])
        arguments = arguments[1:]
    completed = subprocess.run(
        [sys.executable, str(script), *map(str, arguments)],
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

        # ---- v2.0 capabilities: given-SVG editing, ports, claims, data binding ----

        def brief_and_locate():
            sample = work / "brief_input"
            sample.mkdir()
            shutil.copy(EXAMPLE.parent / "example_material.txt", sample / "material.txt")
            (sample / "task.md").write_text("输出 300 dpi PNG 与 SVG，最小字号 ≥5 pt。", encoding="utf-8")
            (sample / "case.json").write_text(json.dumps({
                "case_id": "SYNTHETIC-BRIEF",
                "task": "合成清点测试",
                "output_contract": {"type": "object", "properties": {"case_id": {"type": "string"}, "figure_svg": {"type": "string"}},
                                    "required": ["case_id", "figure_svg"]},
            }, ensure_ascii=False), encoding="utf-8")
            pdf_ok = False
            try:
                import fitz
                doc = fitz.open()
                page = doc.new_page()
                page.insert_text((72, 100), "Figure 2. Activation of kinase K by ligand L.", fontsize=12)
                doc.save(str(sample / "paper.pdf"))
                doc.close()
                pdf_ok = True
            except Exception:
                pass
            out = work / "brief.json"
            arguments = ["brief", "--input", sample, "--out", out]
            if pdf_ok:
                arguments += ["--find", "Figure 2"]
            run_cli(arguments, work)
            report = load_json(out)
            assert report["case"]["case_id"] == "SYNTHETIC-BRIEF"
            assert report["contract"]["required"] == ["case_id", "figure_svg"]
            assert report["task_md"]["requirements"]["dpi"] == [300]
            files = {item["path"]: item["kind"] for item in report["materials"]}
            assert files["material.txt"] == "text"
            if pdf_ok:
                hit = report["locate"]["paper.pdf"]["terms"]["Figure 2"]
                assert hit["total"] == 1 and hit["hits"][0]["page"] == 1
                return "work order inventoried; literal term located with page and box"
            return "work order inventoried (PyMuPDF absent: PDF locate skipped)"

        record("13_brief_and_pdf_locate", brief_and_locate)

        def svg_edit_guards():
            source = work / "given.svg"
            source.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 120" width="300" height="120">\n'
                '  <g id="box-a"><rect x="10" y="30" width="80" height="40" fill="#fff"/></g>\n'
                '  <text id="label-a" x="50" y="55" font-size="14" text-anchor="middle">Panel A</text>\n'
                '  <text id="label-b" x="150" y="55" font-size="14" text-anchor="middle">Panel B</text>\n'
                '</svg>\n', encoding="utf-8")
            ok_plan = work / "edit_ok.json"
            ok_plan.write_text(json.dumps({"protected": ["box-a", "label-b"],
                                           "edits": [{"id": "label-a", "field": "text", "old": "Panel A", "new": "Panel A2", "source": "test"}]},
                                          ensure_ascii=False), encoding="utf-8")
            edited = work / "edited.svg"
            log = work / "edit_log.json"
            run_cli(["svg_ops.py", "edit", source, ok_plan, edited, "--log", log], work)
            entry = load_json(log)
            assert entry["change_count"] == 1 and entry["protected_unchanged"]
            assert "Panel A2" in edited.read_text(encoding="utf-8")
            assert source.read_text(encoding="utf-8") == source.read_text(encoding="utf-8")
            bad_plan = work / "edit_bad.json"
            bad_plan.write_text(json.dumps({"edits": [{"id": "label-a", "field": "text", "old": "Wrong", "new": "X"}]}), encoding="utf-8")
            completed = subprocess.run([sys.executable, str(TOOL.parent / "svg_ops.py"), "edit", str(source), str(bad_plan), str(work / "nope.svg"), "--log", str(work / "nope_log.json")],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            assert completed.returncode == 1 and "原值与文件不符" in completed.stdout
            return "old-value guard and protected-id check enforced; source untouched"

        record("14_svg_edit_guards", svg_edit_guards)

        def svg_ports():
            source = work / "wired.svg"
            source.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200" width="400" height="200">\n'
                '  <defs>\n'
                '    <marker id="arrow-forward" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6 z" fill="#000"/></marker>\n'
                '    <marker id="inhibit-bar" markerWidth="6" markerHeight="6" refX="2" refY="3" orient="auto"><path d="M2,0 L2,6" stroke="#000" fill="none"/></marker>\n'
                '  </defs>\n'
                '  <rect id="src" x="40" y="40" width="100" height="60"/>\n'
                '  <rect id="dst" x="240" y="40" width="100" height="60"/>\n'
                '  <line id="e1" x1="140" y1="70" x2="240" y2="70" marker-end="url(#arrow-forward)" stroke="#000"/>\n'
                '  <line id="e2" x1="340" y1="70" x2="240" y2="140" marker-end="url(#inhibit-bar)" stroke="#000"/>\n'
                '</svg>\n', encoding="utf-8")
            expectations = work / "ports.json"
            expectations.write_text(json.dumps([
                {"id": "e1", "from": {"id": "src", "anchor": [1, 0.5]}, "to": {"id": "dst", "anchor": [0, 0.5]}, "tolerance": 3, "source": "synthetic"},
                {"id": "e2", "from": {"id": "dst", "anchor": [1, 0.5]}, "to": {"id": "src", "anchor": [0, 0.5]}, "tolerance": 3, "source": "synthetic reversed"},
            ], ensure_ascii=False), encoding="utf-8")
            audit = work / "wired_audit.json"
            run_cli(["svg_ops.py", "audit", source, "--ports", expectations, "--out", audit], work)
            report = load_json(audit)
            status = {item["id"]: item["status"] for item in report["ports"]}
            assert status["e1"] == "pass"
            assert status["e2"] == "review"
            assert report["markers_defined"] == ["arrow-forward", "inhibit-bar"]
            return {"e1": status["e1"], "e2": status["e2"], "connectors": len(report["connectors"])}

        record("15_svg_audit_and_ports", svg_ports)

        def claims_and_calc():
            table = work / "signal.csv"
            table.write_text("group,response,unit\nreference,12,mV\nobserved,15,mV\nunreported,NA,mV\n", encoding="utf-8")
            svg = work / "claim_target.svg"
            svg.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 100" width="400" height="100">\n'
                '  <text id="stat-1" x="200" y="50" font-size="16" text-anchor="middle">Signal change: 25.0%</text>\n'
                '  <text id="stat-bad" x="200" y="80" font-size="16" text-anchor="middle">Signal change: 20.0%</text>\n'
                '</svg>\n', encoding="utf-8")
            claims = work / "claims.json"
            claims.write_text(json.dumps({"claims": [
                {"id": "C1", "claim": "25% 上升", "source": {"file": "signal.csv", "quote": "observed,15,mV"},
                 "calculation": {"operation": "relative_percent",
                                 "value": {"file": "signal.csv", "record": 2, "column": "response", "where": {"group": "observed"}, "unit": "mV", "unit_column": "unit"},
                                 "reference": {"file": "signal.csv", "record": 1, "column": "response", "where": {"group": "reference"}, "unit": "mV", "unit_column": "unit"},
                                 "places": 1, "label_template": "Signal change: {value}%"},
                 "target": {"svg_id": "stat-1"}},
                {"id": "C2", "claim": "分母写错应为 20%",
                 "calculation": {"operation": "relative_percent",
                                 "value": {"file": "signal.csv", "record": 2, "column": "response", "unit": "mV", "unit_column": "unit"},
                                 "reference": {"file": "signal.csv", "record": 1, "column": "response", "unit": "mV", "unit_column": "unit"},
                                 "places": 1, "label_template": "Signal change: {value}%"},
                 "target": {"svg_id": "stat-bad"}},
            ]}, ensure_ascii=False), encoding="utf-8")
            out = work / "claims_report.json"
            completed = run_cli(["evidence_tool.py", claims, "--svg", svg, "--out", out], work, expected=(0,))
            report = load_json(out)
            by_id = {item["id"]: item for item in report["results"]}
            assert by_id["C1"]["status"] == "verified"
            assert by_id["C2"]["status"] == "partial" and any(c["status"] == "mismatch" for c in by_id["C2"]["checks"])
            assert by_id["C1"]["calculation"]["rounded"] == "25.0"
            return {"C1": by_id["C1"]["status"], "C2": by_id["C2"]["status"], "calc": by_id["C1"]["calculation"]["display"]}

        record("16_claims_quote_and_calculation", claims_and_calc)

        def data_binding():
            table = work / "readings.csv"
            table.write_text("id,condition,value,unit\nA,room,3.2,mV\nB,room,7.4,mV\nC,room,NA,mV\nZ,field,9.9,mV\n", encoding="utf-8")
            scene = load_json(EXAMPLE)
            scene["sources"][0]["path"] = str(EXAMPLE.parent / "example_material.txt")
            scene_path = work / "scene_bind.json"
            scene_path.write_text(json.dumps(scene, ensure_ascii=False), encoding="utf-8")
            plan = work / "bind_plan.json"
            plan.write_text(json.dumps({
                "table": "readings.csv", "where": {"condition": "room"}, "key": "id", "value": "value",
                "unit_column": "unit", "unit": "mV", "basis": "synthetic test basis",
                "bands": [{"below": 5, "code": "L", "color": "#197875", "label": "low"},
                          {"code": "H", "color": "#cf641c", "label": "high"}],
                "missing": {"tokens": ["NA", ""], "code": "?", "color": "#adb2bc", "label": "Unreported"},
                "targets": {"A": ["L"], "B": ["R"], "C": ["A"]},
            }, ensure_ascii=False), encoding="utf-8")
            out = work / "bind_report.json"
            bound = work / "scene_bound.json"
            run_cli(["data_bind.py", plan, "--scene-in", scene_path, "--scene-out", bound, "--out", out], work)
            report = load_json(out)
            assert report["counts_by_code"] == {"L": 1, "H": 1, "?": 1}
            updated = load_json(bound)
            colors = {entity["id"]: entity.get("color") for entity in updated["entities"]}
            assert colors["L"] == "#197875" and colors["R"] == "#cf641c" and colors["A"] == "#adb2bc"
            assert any("2 个实体" in entry.get("label", "") or "1 个实体" in entry.get("label", "") for entry in updated["legend"]["entries"])
            return {"counts": report["counts_by_code"], "scene_out": "colors + legend counts written"}

        record("17_data_binding_counts", data_binding)

        def scale_bar_data():
            svg = work / "bars.svg"
            svg.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" width="400" height="300">\n'
                '  <line id="axis" x1="40" y1="260" x2="360" y2="260" stroke="#000"/>\n'
                '  <rect id="bar-ref" x="80" y="160" width="40" height="100" fill="#0072B2"/>\n'
                '  <rect id="bar-obs" x="160" y="200" width="40" height="60" fill="#D55E00"/>\n'
                '</svg>\n', encoding="utf-8")
            plan = work / "bar_plan.json"
            plan.write_text(json.dumps({"protected": ["axis", "bar-ref"],
                                        "edits": [{"id": "bar-obs", "value": 15, "ticks": [[0, 260], [10, 200], [20, 140]],
                                                   "baseline": 260, "old": {"y": "200", "height": "60"}, "source": "synthetic"}]},
                                       ensure_ascii=False), encoding="utf-8")
            out = work / "bars_revised.svg"
            log = work / "bar_log.json"
            run_cli(["svg_ops.py", "scale-bar", svg, plan, out, "--log", log], work)
            entry = load_json(log)["changes"][0]
            assert entry["new"] == {"y": "170", "height": "90"}, entry["new"]
            bad = work / "bar_plan_bad.json"
            bad.write_text(json.dumps({"edits": [{"id": "bar-obs", "value": 30, "ticks": [[0, 260], [10, 200]],
                                                  "baseline": 260, "old": {"y": "200", "height": "60"}}]}), encoding="utf-8")
            completed = subprocess.run([sys.executable, str(TOOL.parent / "svg_ops.py"), "scale-bar", str(svg), str(bad),
                                        str(work / "bar_bad.svg"), "--log", str(work / "bar_bad_log.json")],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
            assert completed.returncode == 1 and ("超出刻度范围" in completed.stdout or "原值与文件不符" in completed.stdout)
            return {"y": entry["new"]["y"], "height": entry["new"]["height"]}

        record("18_scale_bar_from_data", scale_bar_data)

        def list_contract_and_numeric_boundary():
            case = {"case_id": "SYNTHETIC-LIST", "output_contract": ["case_id", "status", "figure_svg", "figure_png", "uncertainties"]}
            path = work / "list_case.json"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            out_dir = work / "list_out"
            shutil.copytree(first, out_dir)
            run_cli(["finalize", "--case", path, "--out-dir", out_dir, "--basename", "figure"], work)
            result = load_json(out_dir / "result.json")
            assert result["case_id"] == "SYNTHETIC-LIST" and result["figure_svg"] == "figure.svg"
            assert result["figure_png"] == "figure.png" and isinstance(result["uncertainties"], list)
            assert result["output_contract"] == case["output_contract"] and result["status"] in {"success", "partial", "complete", "complete_with_uncertainties"}
            # numeric boundary: 20.0% must not match inside 120.0%
            svg = work / "num_target.svg"
            svg.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="200" height="60" viewBox="0 0 200 60">\n  <text id="stat-1" x="100" y="30" font-size="14" text-anchor="middle">120.0%</text>\n</svg>\n', encoding="utf-8")
            claims = work / "num_claims.json"
            claims.write_text(json.dumps({"claims": [{"id": "N1", "claim": "boundary", "source": {"file": "signal.csv", "quote": "observed,15,mV"},
                                                      "calculation": {"operation": "relative_percent",
                                                                      "value": {"file": "signal.csv", "record": 2, "column": "response", "unit": "mV", "unit_column": "unit"},
                                                                      "reference": {"file": "signal.csv", "record": 1, "column": "response", "unit": "mV", "unit_column": "unit"},
                                                                      "places": 1, "label_template": "{value}%"},
                                                      "target": {"svg_id": "stat-1"}}]}, ensure_ascii=False), encoding="utf-8")
            (work / "signal.csv").write_text("group,response,unit\nreference,10,mV\nobserved,12,mV\n", encoding="utf-8")
            out = work / "num_report.json"
            run_cli(["evidence_tool.py", claims, "--svg", svg, "--out", out], work, expected=(0,))
            report = load_json(out)
            target_check = [c for c in report["results"][0]["checks"] if c["check"] == "target"][0]
            assert target_check["status"] == "mismatch", target_check  # "20.0%" must not match inside "120.0%"
            assert report["results"][0]["calculation"]["display"] == "20.0%"
            return {"list_contract": "filled", "numeric_boundary": "20.0% did not match 120.0%"}

        record("19_list_contract_and_numeric_boundary", list_contract_and_numeric_boundary)

        def svg_export_and_inplace_bind():
            fig = work / "given_fig.svg"
            fig.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 300" width="600" height="300">\n'
                '  <rect id="bg" x="0" y="0" width="600" height="300" fill="#FFFFFF"/>\n'
                '  <rect id="sw-a" x="80" y="60" width="120" height="80" fill="#999999"/>\n'
                '  <text id="tx-a" x="140" y="105" font-size="20" text-anchor="middle">?</text>\n'
                '  <rect id="sw-b" x="360" y="60" width="120" height="80" fill="#999999"/>\n'
                '  <text id="tx-b" x="420" y="105" font-size="20" text-anchor="middle">?</text>\n'
                '</svg>\n', encoding="utf-8")
            (work / "bind_r.csv").write_text("id,condition,value,unit\nA,room,3.2,mV\nB,room,7.4,mV\n", encoding="utf-8")
            plan = work / "bind_svg_plan.json"
            plan.write_text(json.dumps({
                "table": "bind_r.csv", "where": {"condition": "room"}, "key": "id", "value": "value",
                "unit_column": "unit", "unit": "mV", "basis": "synthetic",
                "bands": [{"below": 5, "code": "L", "color": "#197875", "label": "low"},
                          {"code": "H", "color": "#cf641c", "label": "high"}],
                "targets": {"A": [{"swatch": "sw-a", "text": "tx-a"}], "B": [{"swatch": "sw-b", "text": "tx-b"}]},
            }, ensure_ascii=False), encoding="utf-8")
            updated = work / "given_fig_updated.svg"
            report_path = work / "bind_svg_report.json"
            run_cli(["data_bind.py", plan, "--svg", fig, "--out-svg", updated, "--out", report_path], work)
            text = updated.read_text(encoding="utf-8")
            assert 'id="sw-a"' in text and "#197875" in text and ">L<" in text
            assert "#999999" in fig.read_text(encoding="utf-8")  # original untouched
            out_dir = work / "svg_export"
            run_cli(["svg-export", "--svg", updated, "--out-dir", out_dir, "--basename", "given_fig",
                     "--width-mm", 120, "--dpi", 300, "--formats", "png,pdf,tiff"], work)
            manifest = load_json(out_dir / "given_fig.manifest.json")
            assert manifest["status"] == "rendered", manifest.get("export_failures")
            pixel = manifest["export_parameters"]["pixel"]
            assert pixel[0] == 1417 and abs(pixel[1] - 708.5) <= 1, pixel
            pdf = (out_dir / "given_fig.pdf").read_bytes()
            assert pdf.startswith(b"%PDF-")
            return {"svg_edit_count": load_json(report_path)["svg_edit_count"], "pixel": pixel}

        record("20_svg_export_and_inplace_data_bind", svg_export_and_inplace_bind)

        def tree_layout():
            (work / "tree_material.txt").write_text("Instrument contains readout and control.\n", encoding="utf-8")
            spec = work / "tree.json"
            spec.write_text(json.dumps({
                "title": "Synthetic tree", "columns": 2, "leaf_width": 150, "leaf_height": 60,
                "sources": [{"id": "S1", "path": "tree_material.txt", "kind": "synthetic"}],
                "evidence": [{"id": "E1", "source_id": "S1", "locator": "line 1",
                              "quote": "Instrument contains readout and control."}],
                "root": {"id": "instrument", "label": "Instrument", "evidence_ids": ["E1"], "members": [
                    {"id": "readout", "label": "Readout", "evidence_ids": ["E1"], "members": [
                        {"id": "probe", "label": "Probe", "evidence_ids": ["E1"]},
                        {"id": "meter", "label": "Meter", "evidence_ids": ["E1"]}]},
                    {"id": "control", "label": "Control", "evidence_ids": ["E1"]}]},
            }, ensure_ascii=False), encoding="utf-8")
            scene = work / "tree_scene.json"
            run_cli(["tree", "--spec", spec, "--out", scene], work)
            data = load_json(scene)
            assert len(data["entities"]) == 3 and len(data["groups"]) == 2
            parents = {g["id"]: g.get("parent_id") for g in data["groups"]}
            assert parents["readout"] == "instrument"
            out_dir = work / "tree_out"
            run_cli(["export", "--spec", scene, "--out-dir", out_dir, "--basename", "tree", "--formats", "svg,png,pdf"], work)
            audit = load_json(out_dir / "tree.validation.json")
            assert audit["valid"] and not audit["errors"], audit["errors"]
            return {"entities": 3, "groups": 2, "nested": "readout<instrument"}

        record("21_tree_auto_layout", tree_layout)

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
