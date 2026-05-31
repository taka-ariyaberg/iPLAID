#!/usr/bin/env python3
"""lana generator — normalized intermediates -> the four iPLAID CSVs.

Deterministic and exact. The fuzzy parsing of provider/target files into the
normalized intermediates is done upstream by the lana agent; this script must
not improvise. See agents/lana/references/schemas.md for the contract.

Usage:
    python agents/lana/generate.py \
        --runspec runspec.json \
        --library library_normalized.csv \
        --targets targets_normalized.csv \
        --outdir <dir>

On any contract violation it exits non-zero with a precise message and writes
nothing. Run validate.py afterwards to gate handover.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

LIB_REQUIRED = ["source_plate", "source_well", "provider_name", "cas",
                "inchikey", "stock_mM", "stock_uL", "solvent"]
TGT_REQUIRED = ["name", "cas", "inchikey", "moa", "target_uM"]


def die(msg: str) -> "None":
    sys.exit(f"[lana:generate] ERROR: {msg}")


def norm_cas(s) -> str:
    s = str(s).strip().upper()
    return "" if s in ("", "NAN", "NONE") else s


def skel(s) -> str:
    s = str(s).strip().upper()
    return s[:14] if s and s not in ("NAN", "NONE") else ""


def name_key(s) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())


def canon_name(name: str) -> str:
    n = str(name).split(" (")[0].strip()
    n = n.replace(",", " ")
    return re.sub(r"\s+", " ", n).strip()


def load_required(path: str, required: list[str], label: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = [c for c in required if c not in df.columns]
    if missing:
        die(f"{label} ({path}) missing required column(s): {missing}")
    return df


def join_targets(lib: pd.DataFrame, tgt: pd.DataFrame) -> pd.DataFrame:
    by_cas: dict[str, dict] = {}
    by_skel: dict[str, dict] = {}
    by_name: dict[str, dict] = {}
    for _, r in tgt.iterrows():
        rec = {"moa": r["moa"], "target_uM": r["target_uM"], "target_name": r["name"]}
        c = norm_cas(r["cas"])
        if c:
            by_cas.setdefault(c, rec)
        k = skel(r["inchikey"])
        if k:
            by_skel.setdefault(k, rec)
        by_name.setdefault(name_key(r["name"]), rec)

    moa, tuM, tname, method = [], [], [], []
    for _, r in lib.iterrows():
        rec = by_cas.get(norm_cas(r["cas"]))
        how = "cas"
        if rec is None:
            rec = by_skel.get(skel(r["inchikey"]))
            how = "inchikey"
        if rec is None:
            rec = by_name.get(name_key(r["provider_name"]))
            how = "name"
        if rec is None:
            moa.append(None); tuM.append(None); tname.append(None); method.append(None)
        else:
            moa.append(rec["moa"]); tuM.append(rec["target_uM"])
            tname.append(rec["target_name"]); method.append(how)
    out = lib.copy()
    out["moa"] = moa
    out["target_uM"] = tuM
    out["target_name"] = tname
    out["canonical_name"] = [canon_name(n) if n is not None else None for n in tname]
    out["_match"] = method
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runspec", required=True)
    ap.add_argument("--library", required=True)
    ap.add_argument("--targets", required=True)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()

    spec = json.loads(Path(args.runspec).read_text())
    n_per_moa = int(spec["n_per_moa"])
    replicates = int(spec["replicates"])
    dmso = spec["dmso"]
    outputs = spec["outputs"]
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    lib = load_required(args.library, LIB_REQUIRED, "library_normalized")
    tgt = load_required(args.targets, TGT_REQUIRED, "targets_normalized")

    joined = join_targets(lib, tgt)

    # ---- raw_meta = ALL library rows (every column) + join columns ----
    raw_meta = joined.drop(columns=["_match"]).copy()

    # ---- report unmatched library rows (excluded from the screen) ----
    unmatched = joined[joined["moa"].isna()]
    report = {"unmatched_library_rows": [
        {"source_well": r["source_well"], "provider_name": r["provider_name"], "cas": r["cas"]}
        for _, r in unmatched.iterrows()
    ]}

    pool = joined[joined["moa"].notna()].copy()

    # ---- stock filter (choose a tier) ----
    sf = spec.get("stock_filter")
    if sf:
        col, val = sf["column"], sf["value"]
        if col not in pool.columns:
            die(f"stock_filter column {col!r} not in library columns")
        before = len(pool)
        pool = pool[pool[col].astype(str).str.strip() == str(val).strip()].copy()
        report["stock_filter"] = {"column": col, "value": val, "kept": len(pool), "of": before}

    # ---- selection: first N per MoA in fill order ----
    if spec.get("selection_rule", "first_n_per_moa_fill_order") != "first_n_per_moa_fill_order":
        die(f"unsupported selection_rule {spec.get('selection_rule')!r}")
    pool = pool.reset_index(drop=True)
    pool["_rank"] = pool.groupby("moa").cumcount() + 1

    moa_order = spec.get("moa_order") or sorted(pool["moa"].dropna().unique())
    avail = pool.groupby("moa").size().to_dict()
    short = {m: avail.get(m, 0) for m in moa_order if avail.get(m, 0) < n_per_moa}
    if short:
        die(f"MoA(s) with fewer than n_per_moa={n_per_moa} eligible: {short}")

    sel = pool[pool["_rank"] <= n_per_moa].copy()
    sel["_mo"] = sel["moa"].map({m: i for i, m in enumerate(moa_order)})
    sel = sel.sort_values(["_mo", "_rank"]).reset_index(drop=True)

    deferred = pool[pool["_rank"] > n_per_moa]
    report["deferred"] = {m: deferred[deferred["moa"] == m]["canonical_name"].tolist()
                          for m in moa_order}

    # ---- integrity guards ----
    names = sel["canonical_name"].tolist()
    if any("," in str(n) for n in names):
        die(f"comma in compound name(s): {[n for n in names if ',' in str(n)]}")
    dup = sel["canonical_name"].str.lower()
    if dup.duplicated().any():
        die(f"duplicate canonical name(s): {sel['canonical_name'][dup.duplicated()].tolist()}")
    if sel["source_well"].duplicated().any():
        die(f"duplicate source well(s): {sel['source_well'][sel['source_well'].duplicated()].tolist()}")

    usable = spec.get("usable_wells")
    n_cpd = n_per_moa * len(moa_order)
    total = n_cpd * replicates + int(dmso["replicates"])
    if usable is not None and total != int(usable):
        die(f"well budget {n_cpd}x{replicates}+{dmso['replicates']}={total} != usable_wells={usable}")

    dmso_name = dmso["name"]
    dmso_solv = dmso["solvent"]

    # ===================== source layout =====================
    src_rows = [{
        "source_plate": r["source_plate"], "source_well": r["source_well"],
        "cmpdname": r["canonical_name"], "solvent": r["solvent"],
        "conc_mM": r["stock_mM"], "volume_uL": r["stock_uL"],
    } for _, r in sel.iterrows()]
    src_rows.append({
        "source_plate": sel.iloc[0]["source_plate"], "source_well": dmso["well"],
        "cmpdname": dmso_name, "solvent": dmso_solv, "conc_mM": 0, "volume_uL": dmso["volume_uL"],
    })
    src_df = pd.DataFrame(src_rows, columns=["source_plate", "source_well", "cmpdname",
                                             "solvent", "conc_mM", "volume_uL"])

    # ===================== meta =====================
    meta_rows = [{"cmpdname": r["canonical_name"], "highest_stock_mM": r["stock_mM"],
                  "solvent": r["solvent"]} for _, r in sel.iterrows()]
    meta_rows.append({"cmpdname": dmso_name, "highest_stock_mM": 0, "solvent": dmso_solv})
    meta_df = pd.DataFrame(meta_rows, columns=["cmpdname", "highest_stock_mM", "solvent"])

    # ===================== feeder =====================
    feed_rows = [{"compound_name": r["canonical_name"], "concentration_uM": r["target_uM"],
                  "replicate_number": replicates, "role": "treatment"} for _, r in sel.iterrows()]
    feed_rows.append({"compound_name": dmso_name, "concentration_uM": 0,
                      "replicate_number": int(dmso["replicates"]), "role": "solvent"})
    feed_df = pd.DataFrame(feed_rows, columns=["compound_name", "concentration_uM",
                                               "replicate_number", "role"])

    # ---- write ----
    src_df.to_csv(outdir / outputs["source_layout"], index=False)
    meta_df.to_csv(outdir / outputs["meta"], index=False)
    feed_df.to_csv(outdir / outputs["feeder"], index=False)
    raw_meta.to_csv(outdir / outputs["raw_meta"], index=False)

    report["selected_per_moa"] = {m: int((sel["moa"] == m).sum()) for m in moa_order}
    report["counts"] = {"compounds": int(n_cpd), "replicates": replicates,
                        "dmso_replicates": int(dmso["replicates"]), "total_wells": total}
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
