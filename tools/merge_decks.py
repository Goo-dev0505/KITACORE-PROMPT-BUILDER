#!/usr/bin/env python3
"""
KITAcore Prompt Builder v2.0 — デッキ1本化スクリプト（RQ-08 方式A）

複数の辞書CSV（characters / styles / quality / neg / params ...）を、
本体がファイル選択1回で読み込める「1本化デッキCSV」に統合する。

- 元ファイル名（拡張子なし）を `deck` カラムとして付与
- categories.csv があれば cat → (cat_label, slot, cat_order) を各行に展開し、
  1本だけで新カテゴリ・新スロットが定義できる自己完結デッキにする
- 出力はUTF-8（BOMなし）

使い方:
  python3 tools/merge_decks.py data/*.csv -o KITAcore-deck.csv
  python3 tools/merge_decks.py data/ -o decks/KITAcore-deck-basic-v1.0.csv
"""

from __future__ import annotations
import argparse
import csv
import sys
from pathlib import Path

BASE_COLS = ["id", "cat", "cat_label", "slot", "cat_order", "name", "term",
             "effect", "tags", "deck", "version", "updated_at"]


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def main() -> int:
    ap = argparse.ArgumentParser(description="複数の辞書CSVを1本化デッキに統合する")
    ap.add_argument("inputs", nargs="+", help="入力CSV（複数可）またはディレクトリ")
    ap.add_argument("-o", "--output", required=True, help="出力CSVパス")
    ap.add_argument("--deck-name", default=None,
                    help="deckカラムに入れる名前（省略時は元ファイル名）")
    args = ap.parse_args()

    # 入力収集
    files: list[Path] = []
    for inp in args.inputs:
        p = Path(inp)
        if p.is_dir():
            files.extend(sorted(p.glob("*.csv")))
        elif p.exists():
            files.append(p)
        else:
            print(f"ERROR: 入力が見つかりません: {p}", file=sys.stderr)
            return 1
    files = [f for f in files if f.resolve() != Path(args.output).resolve()]
    if not files:
        print("ERROR: 入力CSVがありません", file=sys.stderr)
        return 1

    # categories.csv → カテゴリ定義マップ
    cat_defs: dict[str, dict] = {}
    card_files: list[Path] = []
    for f in files:
        if f.name.lower() == "categories.csv":
            _, rows = read_csv(f)
            for r in rows:
                cat = (r.get("cat") or "").strip()
                if cat:
                    cat_defs[cat] = {
                        "cat_label": (r.get("label") or "").strip(),
                        "slot": (r.get("slot") or "").strip(),
                        "cat_order": (r.get("order") or "").strip(),
                    }
            print(f"[categories] {f} → {len(cat_defs)} カテゴリ定義")
        else:
            card_files.append(f)

    # 統合
    out_rows: list[dict] = []
    extra_cols: list[str] = []
    seen_ids: dict[str, str] = {}
    dup = 0

    for f in card_files:
        header, rows = read_csv(f)
        deck = args.deck_name or f.stem
        for h in header:
            if h not in BASE_COLS and h not in extra_cols:
                extra_cols.append(h)
        n = 0
        for r in rows:
            rid = (r.get("id") or "").strip()
            cat = (r.get("cat") or "").strip()
            if not rid or not cat:
                continue
            if rid in seen_ids:
                print(f"  WARN: id重複 '{rid}'（{seen_ids[rid]} と {f.name}）→ 後者を保持", file=sys.stderr)
                dup += 1
            seen_ids[rid] = f.name
            row = dict(r)
            row["deck"] = deck
            d = cat_defs.get(cat)
            if d:
                row.setdefault("cat_label", "")
                row.setdefault("slot", "")
                row.setdefault("cat_order", "")
                if not row.get("cat_label"): row["cat_label"] = d["cat_label"]
                if not row.get("slot"):      row["slot"] = d["slot"]
                if not row.get("cat_order"): row["cat_order"] = d["cat_order"]
            out_rows.append(row)
            n += 1
        print(f"[deck] {f.name} → {n} 枚")

    cols = BASE_COLS + extra_cols
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in out_rows:
            w.writerow({c: r.get(c, "") for c in cols})

    print(f"\nOK: {out} に {len(out_rows)} 枚を統合（重複id警告 {dup} 件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
