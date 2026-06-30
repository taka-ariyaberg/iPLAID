"""Isolated source-of-truth orchestrator. Never shares control flow with the
meta path; reuses only pure leaf functions."""
from __future__ import annotations

import math
from pathlib import Path

# Matches the top-up Liquid Name built by build_compound_and_topup_rows in output.py.
CONTROL_LIQUID_SUFFIX = "][0.0]"

import pandas as pd

from ..io import get_source_plate_spec
from ..download_filenames import build_source_prep_output_path
from ..loaders import (
    load_layout_csv, normalize_layout_df, derive_meta_from_source_layout,
    normalize_meta_df, merge_layout_with_meta,
)
from ..solvents import label_key, clean_label, get_solvent_cap_pct
from ..calculations import remove_leading_zero, make_stock_summary
from ..validators import validate_solvent_normalization
from ..normalization import (
    enforce_solvent_volume_cap, normalize_solvent_topup, apply_dispenser_increment,
)
from ..output import build_compound_and_topup_rows, DISPENSE_SORT_BY, DISPENSE_SORT_ASCENDING
from ..imeta import build_imeta_dataframe
from ..deviations import summarize_rounding_deviations
from ..dispensers import get_dispenser
from .. import source_plate_prep
from .allocation import (
    Constraints, CompoundDemand, SolventTopup,
    parse_provided_stocks, plan_compound_allocation, plan_solvent_allocation,
)
from .preflight import raise_if_infeasible


def run_provided_layout_pipeline(*, root, cfg, layout_path, source_layout_path,
                                 output_paths, include_source_prep=True):
    disp = get_dispenser(cfg.get("dispenser", "idot"))
    specs = disp.load_plate_specs(root)
    source_specs = get_source_plate_spec(specs, cfg["sourceplate_type"])
    final_volume_uL = float(cfg["working_volume_ul"])
    dead_volume_uL = float(source_specs.get("dead_volume_uL_aq_lt", 0.0))
    min_nL = disp.min_dispense_nL(source_specs)
    max_nL = disp.max_dispense_nL(source_specs)
    increment_nL = float(disp.spec.min_increment_nL)

    layout_raw = pd.read_csv(source_layout_path)
    df = normalize_layout_df(load_layout_csv(layout_path))[0]
    cmpd_info = normalize_meta_df(derive_meta_from_source_layout(layout_raw))
    df = merge_layout_with_meta(df, cmpd_info)

    stocks_by_cpd, pure_by_solvent = parse_provided_stocks(layout_raw, dead_volume_uL=dead_volume_uL)

    compound_mask = ~df["is_solvent_control"].fillna(False).astype(bool)
    failures = []
    assignments = []
    cap_recs_by_solvent: dict = {}
    for cpd_key, group in df.loc[compound_mask].groupby(df["cmpdname"].map(label_key)):
        solvent_name = clean_label(group["solvent"].iloc[0])
        configured_cap_pct = float(get_solvent_cap_pct(cfg, solvent_name))
        cap_uL = configured_cap_pct / 100.0 * final_volume_uL
        c = Constraints(min_nL=min_nL, max_nL=max_nL, increment_nL=increment_nL,
                        final_volume_uL=final_volume_uL, cap_uL=cap_uL)
        demands = [CompoundDemand(str(r.plateID), remove_leading_zero(str(r.well)), float(r.CONCuM))
                   for r in group.itertuples(index=False)]
        res = plan_compound_allocation(group["cmpdname"].iloc[0], demands,
                                       stocks_by_cpd.get(cpd_key, []), c)
        assignments.extend(res.assignments)
        failures.extend(res.failures)
        # Exact cap recommendation: smallest cap that fits the largest cap-binding
        # transfer for this solvent family (mirrors the meta path's shape).
        for f in res.failures:
            if f.kind == "above_max" and f.required_uL is not None and final_volume_uL > 0:
                required_cap_pct = f.required_uL / final_volume_uL * 100.0
                key = label_key(solvent_name)
                prev = cap_recs_by_solvent.get(key)
                if prev is None or required_cap_pct > prev["requiredCapPct"]:
                    cap_recs_by_solvent[key] = {
                        "solvent": solvent_name,
                        "configuredCapPct": configured_cap_pct,
                        "requiredCapPct": required_cap_pct,
                    }
    cap_recommendations = [cap_recs_by_solvent[k] for k in sorted(cap_recs_by_solvent)]
    raise_if_infeasible(failures, cap_recommendations)

    df["Target Plate"] = df["plateID"].astype(str)
    df["Target Well"] = df["well"].astype(str).map(remove_leading_zero)
    by_well = {(a.target_plate, a.target_well): a for a in assignments}
    df["stock_conc_mM"] = 0.0
    df["Source Plate"] = ""
    df["Source Well"] = ""
    df["Volume [uL]"] = 0.0
    for idx, r in df.iterrows():
        if not bool(r["is_solvent_control"]) and (r["Target Plate"], r["Target Well"]) in by_well:
            a = by_well[(r["Target Plate"], r["Target Well"])]
            df.at[idx, "stock_conc_mM"] = a.stock_mM
            df.at[idx, "Source Plate"] = a.source_plate
            df.at[idx, "Source Well"] = a.source_well
            df.at[idx, "Volume [uL]"] = a.volume_uL
    df["Liquid Name"] = "[" + df["cmpdname"].astype(str) + "][" + df["stock_conc_mM"].astype(str) + "]"

    df = apply_dispenser_increment(df, increment_nL, working_volume_ul=final_volume_uL)
    df, solvent_caps = enforce_solvent_volume_cap(df, config=cfg, working_volume_ul=final_volume_uL)
    df, solvent_summary = normalize_solvent_topup(df, config=cfg, working_volume_ul=final_volume_uL)

    topup_failures = []
    topup_assignments = []
    topups = df.loc[df["solvent_topup_uL"] > 0, ["Target Plate", "Target Well", "solvent_topup_uL", "solvent_family"]]
    for solv_key, grp in topups.groupby(topups["solvent_family"].map(label_key)):
        solv_name = clean_label(grp["solvent_family"].iloc[0])
        c = Constraints(min_nL=min_nL, max_nL=max_nL, increment_nL=increment_nL,
                        final_volume_uL=final_volume_uL, cap_uL=math.inf)
        items = [SolventTopup(str(row["Target Plate"]), str(row["Target Well"]), float(row["solvent_topup_uL"]))
                 for _, row in grp.iterrows()]
        res = plan_solvent_allocation(solv_name, items, pure_by_solvent.get(solv_key, []), c)
        topup_assignments.extend(res.assignments)
        topup_failures.extend(res.failures)
    raise_if_infeasible(topup_failures)

    compound_rows, topup_rows, all_rows = build_compound_and_topup_rows(df)

    src_map = df[["Target Plate", "Target Well", "Source Plate", "Source Well"]].copy()
    topup_src = pd.DataFrame([
        {"Target Plate": a.target_plate, "Target Well": a.target_well,
         "Source Plate": a.source_plate, "Source Well": a.source_well}
        for a in topup_assignments
    ])

    def _attach_source(rows):
        # matches the top-up Liquid Name built by build_compound_and_topup_rows in output.py
        is_topup = rows["Liquid Name"].str.endswith(CONTROL_LIQUID_SUFFIX)
        out = rows.copy()
        out["Source Plate"] = ""
        out["Source Well"] = ""
        comp = out.loc[~is_topup].merge(src_map, on=["Target Plate", "Target Well"], how="left", suffixes=("", "_m"))
        assert len(comp) == int((~is_topup).sum()), "source merge changed row count"
        out.loc[~is_topup, "Source Plate"] = comp["Source Plate_m"].values
        out.loc[~is_topup, "Source Well"] = comp["Source Well_m"].values
        if len(topup_src) and is_topup.any():
            tt = out.loc[is_topup].merge(topup_src, on=["Target Plate", "Target Well"], how="left", suffixes=("", "_m"))
            out.loc[is_topup, "Source Plate"] = tt["Source Plate_m"].values
            out.loc[is_topup, "Source Well"] = tt["Source Well_m"].values
        return out

    # all_rows drops source columns; re-attach per-row source wells via target-well join.
    all_rows = _attach_source(all_rows)

    all_rows[["compound", "stock_str"]] = all_rows["Liquid Name"].str.extract(r"^\[(.*?)\]\[(.*?)\]$")
    all_rows["stock_mM"] = pd.to_numeric(all_rows["stock_str"], errors="raise")
    all_rows["is_control_liquid"] = all_rows["stock_mM"] == 0
    all_rows = all_rows.sort_values(
        by=DISPENSE_SORT_BY, ascending=DISPENSE_SORT_ASCENDING, kind="mergesort",
    ).reset_index(drop=True)

    liquid_table = all_rows[["Liquid Name", "compound", "stock_mM", "is_control_liquid", "Source Plate", "Source Well"]].drop_duplicates().reset_index(drop=True)
    liquid_table_export = liquid_table[["Liquid Name", "Source Plate", "Source Well"]].drop_duplicates().reset_index(drop=True)

    paths = dict(output_paths)
    paths["project_root"] = root
    paths["out_protocol"] = paths.get("out_protocol", paths["out_idot"])
    fullprotocol = disp.build_protocol(all_rows, liquid_table, cfg=cfg, source_specs=source_specs)
    disp.write_protocol(fullprotocol, paths["out_idot"])
    disp.write_liquids(liquid_table_export, paths["out_liquids"])
    imeta_df = build_imeta_dataframe(df, all_rows, cfg)
    imeta_df.to_csv(paths["out_imeta"], index=False)
    deviation_summary = summarize_rounding_deviations(imeta_df)
    preview_df, header_row_idx = disp.validate_export(
        paths["out_idot"], protocol_name=str(cfg["protocol_name"]), user_name=str(cfg["user_name"])
    )

    source_prep_instructions = None
    paths["out_source_prep"] = None
    if include_source_prep:
        legacy_layout = all_rows[["Liquid Name", "Source Plate", "Source Well"]].drop_duplicates()
        _, source_prep_instructions = source_plate_prep.generate_existing_source_plate_summary(
            config=cfg, source_layout=legacy_layout, liquid_table=liquid_table,
            all_rows=all_rows, source_layout_name=Path(source_layout_path).name,
        )
        # Write the source-plate SUMMARY to disk and register it as a downloadable
        # artifact, exactly like the meta path — otherwise jobs.py (which builds the
        # download list from paths["out_source_prep"]) silently omits it.
        prep_outfile = build_source_prep_output_path(
            Path(paths["out_idot"]).parent,
            cfg,
            timestamp=str(paths.get("run_timestamp", "")),
            source_layout_provided=True,
        )
        with open(prep_outfile, "w", encoding="utf-8") as f:
            f.write(source_prep_instructions)
        paths["out_source_prep"] = prep_outfile

    # Contract parity with the meta path (_run_pipeline_with_resolved_inputs):
    # jobs.py hard-indexes target_dmso_ul / max_dmso_ul / preflight_assessment /
    # stock_summary on the SUCCESS path, so the provided runner must return the
    # full dict shape. Compute these via the same leaf helpers the meta path uses.
    validated_solvent_summary = validate_solvent_normalization(df)
    dmso_summary = next(
        (entry for entry in validated_solvent_summary if str(entry["solventKey"]) == "dmso"),
        None,
    )
    target_dmso_ul = float(dmso_summary["targetSolventUl"]) if dmso_summary else 0.0
    max_dmso_ul = float(dmso_summary["maxSolventUl"]) if dmso_summary else 0.0

    stock_summary = make_stock_summary(df)

    # The provided path has its own preflight (already passed before we reach
    # here). Return a minimal SUCCESS assessment shaped like the meta path's
    # assess_preflight_validation success result. An EMPTY `requirements` list
    # is the path discriminator vs. the meta path (which populates it).
    preflight_assessment = {
        "ok": True,
        "summary": {},
        "warnings": [],
        "blockingIssues": [],
        "solventFamilies": [],
        "requirements": [],
        "capRecommendations": [],
    }

    return {
        "project_root": root,
        "config": cfg, "paths": paths, "source_specs": source_specs,
        "df": df, "cmpd_info": cmpd_info,
        "preflight_assessment": preflight_assessment,
        "stock_summary": stock_summary,
        "compound_rows": compound_rows, "topup_rows": topup_rows,
        "all_rows": all_rows, "liquid_table": liquid_table,
        "liquid_table_export": liquid_table_export, "fullprotocol": fullprotocol,
        "imeta_df": imeta_df,
        "preview_df": preview_df, "header_row_idx": header_row_idx,
        "is_solvent_control_count": int(df["is_solvent_control"].fillna(False).astype(bool).sum()),
        "solvent_caps": solvent_caps,
        "solvent_summary": validated_solvent_summary or solvent_summary,
        "target_dmso_ul": target_dmso_ul, "max_dmso_ul": max_dmso_ul,
        "source_prep_volumes": None,
        "source_prep_instructions": source_prep_instructions,
        "source_layout_provided": True, "warnings": [], "excluded_compounds": [],
        "excluded_target_wells": [],
        "deviation_summary": deviation_summary,
    }
