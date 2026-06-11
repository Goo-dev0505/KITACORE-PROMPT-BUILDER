#!/usr/bin/env python3
"""
KITAcore Prompt Builder v2.0 — デッキCSVバリデータ

v1.0 の検査（必須カラム / 非空 / idユニーク / 日付形式 / フォーミュラ
インジェクション / BOM）を継承しつつ、v2.0 の形式に対応:

  - 任意のデッキCSV（1本化デッキ含む）を引数で検査できる
  - cat_label / slot / cat_order / deck カラム対応（slot は 1-20 or 9）
  - categories.csv の検査（cat ユニーク・slot 範囲・孤児カテゴリ検出）
  - cat=params 行は フォーミュラ検査をスキップ（--ar 等のため）

使い方:
  python3 tools/validate_csv.py deck.csv [deck2.csv ...]
  python3 tools/validate_csv.py data/            # ディレクトリ一括
  python3 tools/validate_csv.py sample/sample-deck.csv

Exit code: 0=ALL PASS / 1=ERROR / 2=WARNINGのみ
"""

from __future__ import annotations
import sys
import csv
import re
from pathlib import Path
from datetime import datetime

REQUIRED_COLS = ["id", "cat", "name", "term"]
REQUIRED_NON_EMPTY = ["id", "cat", "name", "term"]
CATEGORIES_COLS = ["cat", "label", "slot"]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ID_RE = re.compile(r"^[A-Za-z0-9_\-]+$")
FORMULA_PREFIXES = ("=", "+", "@")  # '-' はMJフラグ(--ar)で正常


class Report:
    def __init__(self):
        self.errors, self.warnings, self.passes = [], [], []

    def error(self, msg): self.errors.append(msg); print(f"  \033[31m✗ ERROR\033[0m  {msg}")
    def warn(self, msg):  self.warnings.append(msg); print(f"  \033[33m⚠ WARN\033[0m   {msg}")
    def ok(self, msg):    self.passes.append(msg); print(f"  \033[32m✓ PASS\033[0m   {msg}")


def detect_bom(path: Path) -> bool:
    with path.open("rb") as f:
        return f.read(3) == b"\xef\xbb\xbf"


def read_csv(path: Path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def is_categories_csv(path: Path, header: list[str]) -> bool:
    if path.name.lower() == "categories.csv":
        return True
    return all(c in header for c in CATEGORIES_COLS) and "term" not in header


def validate_slot(val: str) -> bool:
    if not val:
        return True
    try:
        s = int(val)
    except ValueError:
        return False
    return 1 <= s <= 20


def validate_categories(path: Path, header, rows, rep: Report) -> set[str]:
    missing = [c for c in CATEGORIES_COLS if c not in header]
    if missing:
        rep.error(f"categories: 必須カラム欠落 {missing}")
        return set()
    rep.ok("categories: 必須カラムOK")
    seen, errs = {}, 0
    for idx, r in enumerate(rows, start=2):
        cat = (r.get("cat") or "").strip()
        if not cat:
            rep.error(f"L{idx}: cat が空"); errs += 1; continue
        if cat in seen:
            rep.error(f"L{idx}: cat 重複 '{cat}'（先出 L{seen[cat]}）"); errs += 1
        seen[cat] = idx
        if not validate_slot((r.get("slot") or "").strip()):
            rep.error(f"L{idx}: slot が 1-20 の整数でない: '{r.get('slot')}'（cat='{cat}'）"); errs += 1
    if errs == 0:
        rep.ok(f"categories: 全 {len(rows)} 行 OK（cat ユニーク・slot 範囲）")
    return set(seen)


def validate_deck(path: Path, header, rows, rep: Report) -> set[str]:
    missing = [c for c in REQUIRED_COLS if c not in header]
    if missing:
        rep.error(f"必須カラム欠落: {missing}")
        return set()
    rep.ok(f"必須 {len(REQUIRED_COLS)} カラムが揃っている（{len(header)} カラム検出）")

    seen_ids: dict[str, int] = {}
    cats: set[str] = set()
    counts = {"empty": 0, "date": 0, "formula": 0, "slot": 0, "idfmt": 0}

    for idx, row in enumerate(rows, start=2):
        rid = (row.get("id") or "").strip()
        cat = (row.get("cat") or "").strip()
        is_params = cat == "params"

        for col in REQUIRED_NON_EMPTY:
            if not (row.get(col) or "").strip():
                rep.error(f"L{idx}: 必須フィールド '{col}' が空（id='{rid or '?'}'）")
                counts["empty"] += 1

        if rid:
            if not ID_RE.match(rid):
                rep.warn(f"L{idx}: id に推奨外の文字: '{rid}'")
                counts["idfmt"] += 1
            if rid in seen_ids:
                rep.error(f"L{idx}: id 重複 '{rid}'（先出: L{seen_ids[rid]}）")
            else:
                seen_ids[rid] = idx

        if cat:
            cats.add(cat)

        ua = (row.get("updated_at") or "").strip()
        if ua:
            if not DATE_RE.match(ua):
                rep.error(f"L{idx}: updated_at が YYYY-MM-DD でない: '{ua}'")
                counts["date"] += 1
            else:
                try:
                    datetime.strptime(ua, "%Y-%m-%d")
                except ValueError:
                    rep.error(f"L{idx}: updated_at が不正な日付: '{ua}'")
                    counts["date"] += 1

        if "slot" in header and not validate_slot((row.get("slot") or "").strip()):
            rep.error(f"L{idx}: slot が 1-20 の整数でない: '{row.get('slot')}'（id='{rid}'）")
            counts["slot"] += 1

        if not is_params:
            term = (row.get("term") or "").strip()
            if term and term[0] in FORMULA_PREFIXES:
                rep.warn(f"L{idx}: term がフォーミュラ文字で始まる: '{term[:24]}...'（id='{rid}'）")
                counts["formula"] += 1

    print(f"  -- 行数: {len(rows)} / カテゴリ: {len(cats)}")
    if counts["empty"] == 0: rep.ok("必須フィールド非空: OK")
    if len(seen_ids) == len([r for r in rows if (r.get('id') or '').strip()]): rep.ok("id ユニーク: 重複なし")
    if counts["date"] == 0: rep.ok("updated_at 形式: OK")
    if counts["slot"] == 0 and "slot" in header: rep.ok("slot 範囲: OK")
    if counts["formula"] == 0: rep.ok("フォーミュラインジェクション: 検出なし")
    return cats


def main() -> int:
    args = sys.argv[1:]
    if not args:
        # 引数なし: 親ディレクトリの data/（v1互換）→ sample/
        root = Path(__file__).resolve().parent.parent
        for cand in (root / "data", root / "sample"):
            if cand.exists() and list(cand.glob("*.csv")):
                args = [str(cand)]
                break
        if not args:
            print("usage: validate_csv.py <deck.csv | dir> ...")
            return 1

    files: list[Path] = []
    for a in args:
        p = Path(a)
        if p.is_dir():
            files.extend(sorted(p.glob("*.csv")))
        elif p.exists():
            files.append(p)
        else:
            print(f"ERROR: 見つかりません: {p}")
            return 1

    print("=" * 60)
    print(" KITAcore Prompt Builder v2.0 — Deck Validator")
    print("=" * 60)

    rep = Report()
    defined_cats: set[str] = set()
    used_cats: set[str] = set()
    has_categories = False

    for path in files:
        print(f"\n[file] {path}")
        if detect_bom(path):
            rep.warn(f"{path.name} に BOM（ビルダー側で吸収されるが BOMなし推奨）")
        header, rows = read_csv(path)
        if is_categories_csv(path, header):
            has_categories = True
            defined_cats |= validate_categories(path, header, rows, rep)
        else:
            used_cats |= validate_deck(path, header, rows, rep)

    # 孤児カテゴリ検出（categories.csv がある場合のみ）
    if has_categories:
        orphans = {c for c in used_cats if c not in defined_cats
                   and c != "params" and not c.startswith("neg")}
        if orphans:
            rep.warn(f"categories.csv に未定義のカテゴリ（slot 8 フォールバック扱い）: {sorted(orphans)}")
        else:
            rep.ok("孤児カテゴリ: なし（全カテゴリが categories.csv に定義済み）")

    print("\n" + "=" * 60)
    print(f"  PASS : {len(rep.passes)} / WARN : {len(rep.warnings)} / ERROR: {len(rep.errors)}")
    if rep.errors:
        print("\033[31m  FAIL — エラーを修正してください\033[0m")
        return 1
    if rep.warnings:
        print("\033[33m  PASS with WARNINGS\033[0m")
        return 2
    print("\033[32m  ALL PASS\033[0m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
