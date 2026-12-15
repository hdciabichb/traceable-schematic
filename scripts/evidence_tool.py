#!/usr/bin/env python3
"""Verify a case-specific claim ledger against original sources and the final figure.

Each claim names where its evidence lives (PDF page, CSV record, JSON pointer),
optionally asks to recompute a displayed number from raw operands, and names
the target object in the final SVG (element id or scene entity) that must show it.

Standard library + PyMuPDF (optional, for page-level PDF checks).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from decimal import Decimal, DecimalException, ROUND_HALF_UP
from pathlib import Path
from xml.etree import ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"


def norm(text):
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff]", "", value)
    value = re.sub(r"\u00ad\s*\n\s*", "", value)
    value = re.sub(r"-\s*\n\s*", "-", value)
    return re.sub(r"\s+", " ", value).strip()


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_table(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".csv", ".tsv"}:
        delimiter = "\t" if suffix == ".tsv" else ","
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle, delimiter=delimiter))
        return {"kind": "table", "rows": rows, "text": path.read_text(encoding="utf-8", errors="replace")}
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"kind": "json", "data": data, "text": path.read_text(encoding="utf-8")}
    if suffix == ".pdf":
        try:
            import fitz
        except ImportError:
            return {"kind": "pdf", "pages": None, "error": "pymupdf_unavailable"}
        with fitz.open(str(path)) as doc:
            pages = [page.get_text("text") for page in doc]
        return {"kind": "pdf", "pages": pages, "text": "\n\f\n".join(pages)}
    return {"kind": "text", "text": path.read_text(encoding="utf-8", errors="replace")}


def json_pointer(data, pointer):
    if not pointer:
        return data
    current = data
    for token in pointer.lstrip("/").split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        current = current[int(token)] if isinstance(current, list) else current[token]
    return current


def row_matches(row, where):
    for key, expected in (where or {}).items():
        if str(row.get(key, "")).strip() != str(expected).strip():
            return False
    return True


def read_operand(spec, root):
    """Read one real scalar and its unit from a table/json/text source."""
    path = (root / spec["file"]).resolve()
    loaded = load_table(path)
    unit = spec.get("unit")
    if loaded["kind"] == "table":
        rows = loaded["rows"]
        record = spec.get("record")
        if record is None:
            matched = [row for row in rows if row_matches(row, spec.get("where", {}))]
            if len(matched) != 1:
                raise ValueError(f"{spec['file']}: where 条件匹配到 {len(matched)} 行，需给出 record")
            row = matched[0]
        else:
            # record is the 1-based data row in the whole table; `where` is then
            # a verification of that row's condition, not a pre-filter.
            index = int(record) - 1
            if index < 0 or index >= len(rows):
                raise ValueError(f"{spec['file']}: record {record} 越界（共 {len(rows)} 行）")
            row = rows[index]
            if spec.get("where") and not row_matches(row, spec["where"]):
                raise ValueError(f"{spec['file']}: record {record} 与 where 条件不一致：{ {k: row.get(k) for k in spec['where']} }")
        column = spec.get("column")
        if column not in row:
            raise ValueError(f"{spec['file']}: 缺少列 {column}")
        raw = row[column]
        unit_column = spec.get("unit_column")
        if unit_column:
            if unit_column not in row:
                raise ValueError(f"{spec['file']}: 缺少单位列 {unit_column}")
            unit = row[unit_column]
        return {"value": raw, "unit": unit, "row": row, "file": spec["file"], "record": record}
    if loaded["kind"] == "json":
        value = json_pointer(loaded["data"], spec.get("pointer", ""))
        unit_pointer = spec.get("unit_pointer")
        if unit_pointer:
            unit = json_pointer(loaded["data"], unit_pointer)
        return {"value": value, "unit": unit, "file": spec["file"], "pointer": spec.get("pointer", "")}
    raise ValueError(f"{spec['file']}: 计算操作数只支持 CSV/TSV/JSON 表格")


def to_decimal(value):
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace(",", "")
    if not text or text.lower() in {"na", "n/a", "nan", "none", "null"}:
        raise ValueError(f"非数值：{value!r}")
    return Decimal(text)


def compute(calculation, root):
    operation = calculation.get("operation")
    left = read_operand(calculation["value"], root)
    right = read_operand(calculation["reference"], root) if "reference" in calculation else None
    a = to_decimal(left["value"])
    if right is None:
        result = a
    else:
        if left.get("unit") != right.get("unit"):
            raise ValueError(f"单位不一致：{left.get('unit')!r} vs {right.get('unit')!r}")
        b = to_decimal(right["value"])
        if operation == "difference":
            result = a - b
        elif operation == "ratio":
            if b == 0:
                raise ValueError("参照为零，无法计算 ratio")
            result = a / b
        elif operation == "relative_percent":
            if b == 0:
                raise ValueError("参照为零，无法计算相对变化")
            result = (a - b) / b * Decimal(100)
        elif operation == "relative_decrease_percent":
            if b == 0:
                raise ValueError("参照为零，无法计算降幅")
            result = (b - a) / b * Decimal(100)
        elif operation == "percentage_points":
            result = a - b
        else:
            raise ValueError(f"未知 operation：{operation}")
    places = int(calculation.get("places", 1))
    quantum = Decimal(1).scaleb(-places)
    rounded = result.quantize(quantum, rounding=ROUND_HALF_UP)
    template = calculation.get("label_template", "{value}")
    return {
        "operation": operation,
        "operands": {"value": left, "reference": right},
        "raw_result": str(result),
        "rounded": str(rounded),
        "places": places,
        "display": template.replace("{value}", str(rounded)),
    }


def contains_token(haystack, needle):
    """Substring match that respects numeric boundaries for numeric needles.

    "20.0%" must not be found inside "120.0%", and "4" must not be found inside
    "40", "-4" or "4.09".
    """
    n = norm(needle)
    h = norm(haystack)
    if not n:
        return False
    numeric_start = n[0].isdigit() or n[0] in ".-\u2212"
    numeric_end = n[-1].isdigit() or n[-1] == "%"
    if not (numeric_start or numeric_end):
        return n in h
    start = 0
    while True:
        index = h.find(n, start)
        if index < 0:
            return False
        before = h[index - 1] if index > 0 else ""
        after = h[index + len(n)] if index + len(n) < len(h) else ""
        ok_before = not numeric_start or not (bool(before) and (before.isdigit() or before in ".-\u2212"))
        ok_after = not numeric_end or not (bool(after) and (after.isdigit() or after in ".-"))
        if ok_before and ok_after:
            return True
        start = index + 1


def svg_text_by_id(svg_path, element_id=None):
    tree = ET.parse(str(svg_path))
    root = tree.getroot()
    texts = []
    for node in root.iter():
        tag = node.tag.split("}")[-1]
        if tag != "text":
            continue
        if element_id and node.get("id") != element_id:
            continue
        texts.append("".join(node.itertext()))
    return texts


def scene_text_by_id(scene, element_id=None):
    if not element_id:
        return []
    texts = []
    for entity in scene.get("entities", []):
        if entity.get("id") == element_id:
            texts.append(str(entity.get("label", "")))
    for relation in scene.get("relations", []):
        if relation.get("id") == element_id:
            texts.append(str(relation.get("label", "")))
    return texts


def check_claim(claim, root, context):
    result = {"id": claim.get("id"), "claim": claim.get("claim", ""), "checks": []}
    source = claim.get("source") or {}
    source_file = (root / source["file"]).resolve() if source.get("file") else None
    if source_file is None and claim.get("calculation"):
        source = {}  # calculation-only claim: operands carry their own files
    elif source_file is None or not source_file.is_file():
        result["status"] = "source_missing"
        result["detail"] = f"来源文件不存在：{source.get('file')}"
        return result
    loaded = context.setdefault(str(source_file), load_table(source_file)) if source_file else None
    quote = source.get("quote")
    if quote and loaded:
        page = source.get("page")
        if loaded["kind"] == "pdf":
            if loaded.get("pages") is None:
                result["checks"].append({"check": "quote", "status": "not_checked", "detail": loaded.get("error", "")})
            else:
                target_text = loaded["pages"][int(page) - 1] if page else loaded["text"]
                if page and (int(page) < 1 or int(page) > len(loaded["pages"])):
                    result["checks"].append({"check": "quote", "status": "page_out_of_range", "detail": f"page {page} 超出 1..{len(loaded['pages'])}"})
                elif norm(quote) in norm(target_text):
                    result["checks"].append({"check": "quote", "status": "verified", "page": page})
                else:
                    result["checks"].append({"check": "quote", "status": "mismatch", "page": page, "detail": "该页未找到连续原文"})
        elif loaded["kind"] == "table":
            scope = [f"{k}={v}" for k, v in (source.get("where") or {}).items()]
            if norm(quote) in norm(loaded["text"]):
                result["checks"].append({"check": "quote", "status": "verified", "scope": scope})
            else:
                result["checks"].append({"check": "quote", "status": "mismatch"})
        else:
            if norm(quote) in norm(loaded["text"]):
                result["checks"].append({"check": "quote", "status": "verified"})
            else:
                result["checks"].append({"check": "quote", "status": "mismatch"})
    expected_display = None
    if claim.get("calculation"):
        try:
            computed = compute(claim["calculation"], root)
            expected_display = computed["display"]
            result["calculation"] = computed
            result["checks"].append({"check": "calculation", "status": "recomputed", "display": expected_display})
        except (ValueError, KeyError, DecimalException) as exc:
            result["checks"].append({"check": "calculation", "status": "unverified", "detail": str(exc)})
    target = claim.get("target") or {}
    if target:
        texts = []
        if context.get("svg") and (target.get("svg_id") or target.get("text")):
            texts = svg_text_by_id(context["svg"], target.get("svg_id"))
        elif context.get("scene") and target.get("scene_id"):
            texts = scene_text_by_id(context["scene"], target["scene_id"])
        elif target.get("text") and context.get("all_text"):
            texts = [context["all_text"]]
        needle = target.get("text") or expected_display
        if not texts:
            result["checks"].append({"check": "target", "status": "target_missing", "detail": "未找到目标对象或未提供最终文件"})
        elif needle is None:
            result["checks"].append({"check": "target", "status": "needs_expectation", "detail": "未提供计算或 target.text，无法比对显示值"})
        elif contains_token(" ".join(texts), needle):
            result["checks"].append({"check": "target", "status": "verified", "observed": norm(" ".join(texts))[:120]})
        else:
            result["checks"].append({"check": "target", "status": "mismatch", "expected": needle, "observed": norm(" ".join(texts))[:120]})
    failures = [c for c in result["checks"] if c["status"] not in {"verified", "recomputed"}]
    result["status"] = "verified" if result["checks"] and not failures else ("partial" if result["checks"] else "empty")
    if failures:
        result["review"] = failures
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("claims")
    parser.add_argument("--svg")
    parser.add_argument("--scene")
    parser.add_argument("--root", help="来源文件相对目录，默认 claims 所在目录")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    claims_path = Path(args.claims)
    root = Path(args.root) if args.root else claims_path.parent
    payload = json.loads(claims_path.read_text(encoding="utf-8"))
    claims = payload.get("claims", payload if isinstance(payload, list) else [])
    context = {}
    if args.svg:
        context["svg"] = args.svg
        try:
            tree = ET.parse(args.svg)
            context["all_text"] = " ".join(
                "".join(node.itertext()) for node in tree.getroot().iter() if node.tag.split("}")[-1] == "text"
            )
        except (ET.ParseError, OSError):
            context["svg"] = None
    if args.scene and Path(args.scene).is_file():
        context["scene"] = json.loads(Path(args.scene).read_text(encoding="utf-8"))
    results = [check_claim(claim, root, context) for claim in claims]
    summary = {"verified": 0, "partial": 0, "other": 0}
    for item in results:
        if item["status"] == "verified":
            summary["verified"] += 1
        elif item["status"] == "partial":
            summary["partial"] += 1
        else:
            summary["other"] += 1
    report = {
        "schema_version": "1.0",
        "claims_file": str(claims_path),
        "claims_sha256": sha256(claims_path),
        "checked_against": {"svg": args.svg, "scene": args.scene},
        "summary": summary,
        "results": results,
        "note": "引文/复算只证明来源与成品文字一致，不替代统计显著性与科学解释。",
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "out": args.out}, ensure_ascii=False))
    return 0 if summary["other"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
