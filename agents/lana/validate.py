#!/usr/bin/env python3
"""lana validator — gates handover of the four iPLAID CSVs.

Runs iPLAID's REAL loaders/validators (not reimplementations) plus the
experiment-design invariants (balance, replicate uniformity, well budget).
Exits non-zero with a precise message on the first failure; prints
"ALL CHECKS PASSED" only when every check holds.

Must run with the repo importable (PYTHONPATH=/repo, e.g. the iplaid-test
image), because it imports backend.app.preview and src.iplaid.loaders.

Usage:
    python agents/lana/validate.py --runspec runspec.json --outdir <dir>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from backend.app.preview import validate_source_layout_upload
from src.iplaid.loaders import normalize_meta_df


def fail(msg: str) -> "None":
    sys.exit(f"[lana:validate] FAIL: {msg}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runspec", required=True)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()

    spec = json.loads(Path(args.runspec).read_text())
    out = Path(args.outdir)
    o = spec["outputs"]
    n_per_moa = int(spec["n_per_moa"])
    replicates = int(spec["replicates"])
    dmso = spec["dmso"]

    src_path = out / o["source_layout"]
    meta_path = out / o["meta"]
    feed_path = out / o["feeder"]
    raw_path = out / o["raw_meta"]
    for p in (src_path, meta_path, feed_path, raw_path):
        if not p.exists():
            fail(f"missing output file: {p.name}")

    # 1) source layout via the real iPLAID validator
    try:
        info = validate_source_layout_upload(src_path.name, src_path.read_bytes())
    except Exception as exc:
        fail(f"source layout rejected by iPLAID validator: {exc}")

    # 2) meta via the real iPLAID normalizer (checks solvent-control rules, dup names, etc.)
    meta = pd.read_csv(meta_path)
    try:
        normalize_meta_df(meta.copy())
    except Exception as exc:
        fail(f"meta rejected by iPLAID normalizer: {exc}")

    # 3) feeder schema
    feed = pd.read_csv(feed_path)
    need = {"compound_name", "concentration_uM", "replicate_number", "role"}
    if not need.issubset(feed.columns):
        fail(f"feeder missing columns: {sorted(need - set(feed.columns))}")
    if not feed["role"].str.lower().isin({"treatment", "solvent"}).all():
        fail(f"feeder has invalid role(s): {sorted(set(feed['role']) - {'treatment','solvent'})}")
    if (feed["replicate_number"].astype(int) < 1).any():
        fail("feeder replicate_number must be >= 1")

    src = pd.read_csv(src_path)
    dmso_name = str(dmso["name"]).strip()

    # 4) cross-file name identity (the join key)
    s_names = set(src.loc[src.cmpdname.str.strip() != dmso_name, "cmpdname"].str.strip())
    m_names = set(meta.loc[meta.cmpdname.str.strip() != dmso_name, "cmpdname"].str.strip())
    treat = feed[feed.role.str.lower() == "treatment"]
    f_names = set(treat.compound_name.str.strip())
    if not (s_names == m_names == f_names):
        fail("compound names differ across source/meta/feeder: "
             f"src^meta={s_names ^ m_names or 'none'}, meta^feeder={m_names ^ f_names or 'none'}")

    # 5) DMSO present and correct in all three
    d = src[src.cmpdname.str.strip() == dmso_name]
    if len(d) != 1 or float(d.iloc[0]["conc_mM"]) != 0:
        fail("source layout DMSO row missing or conc_mM != 0")
    if dmso_name not in set(meta.cmpdname.str.strip()):
        fail("meta missing DMSO control row")
    sol = feed[feed.role.str.lower() == "solvent"]
    if len(sol) != 1 or sol.iloc[0].compound_name.strip() != dmso_name:
        fail("feeder missing/!= one DMSO solvent row")

    # 6) replicate uniformity
    bad = treat[treat.replicate_number.astype(int) != replicates]
    if len(bad):
        fail(f"treatment rows not all replicate_number={replicates}: {bad.compound_name.tolist()}")
    if int(sol.iloc[0].replicate_number) != int(dmso["replicates"]):
        fail(f"DMSO replicate_number != {dmso['replicates']}")

    # 7) balance per MoA (via raw_meta name->moa)
    raw = pd.read_csv(raw_path)
    name2moa = dict(zip(raw["canonical_name"].astype(str).str.strip(), raw["moa"]))
    moa_counts: dict[str, int] = {}
    for nm in f_names:
        moa = name2moa.get(nm)
        if moa is None:
            fail(f"selected compound {nm!r} not found in raw_meta")
        moa_counts[moa] = moa_counts.get(moa, 0) + 1
    off = {m: c for m, c in moa_counts.items() if c != n_per_moa}
    if off:
        fail(f"MoA balance broken (expected {n_per_moa} each): {off}")

    # 8) well budget
    total = len(f_names) * replicates + int(dmso["replicates"])
    usable = spec.get("usable_wells")
    if usable is not None and total != int(usable):
        fail(f"well budget {len(f_names)}x{replicates}+{dmso['replicates']}={total} != {usable}")

    print("ALL CHECKS PASSED")
    print(json.dumps({
        "source_layout_rows": info["rowCount"],
        "compounds": len(f_names),
        "moa_counts": moa_counts,
        "replicates": replicates,
        "dmso_replicates": int(dmso["replicates"]),
        "total_wells": total,
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
