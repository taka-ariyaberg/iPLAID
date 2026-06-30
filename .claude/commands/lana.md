---
description: Set up an iPLAID experiment — interactive design + experiment-md, then generate the four validated preprocessed CSVs via the lana subagent.
argument-hint: "[provider-library-file] [target-compounds-file]"
allowed-tools: Read, Write, Edit, Glob, Grep, Bash, AskUserQuestion, Agent, TodoWrite
---

You are running `/lana`: the interactive front end for iPLAID experiment setup. The
deterministic work (normalize → generate → validate the four CSVs) is delegated to the
**`lana` subagent**; your job here is the part a subagent cannot do — talk to the user,
nail the design, and co-author the experiment plan — then dispatch lana with a complete spec.

Read `agents/lana/references/schemas.md` so you speak the same contract as the subagent.

## 1. Locate the inputs
From `$ARGUMENTS` or by asking: the **provider compound-library file** and the
**target-compounds file**. Default search dir: `inputs/incoming/raw/`. Confirm both paths exist.

## 2. Gather the design (interactive)
Use **AskUserQuestion**. Offer the EXP01 values as recommended defaults, but let the user
override. Collect:
- destination plate + **usable wells** (e.g. Revvity 384 → 308 inner; perimeter excluded)
- **MoA classes** and whether the layout is balanced
- **compounds per MoA** (`n_per_moa`)
- **replicates** per compound
- **DMSO** control: replicate count, source well, source volume (≤ provider well capacity)
- **stock tier / stock_filter** (which rack or stock_mM to draw from)
- **selection rule** (default: first-N-per-MoA in source fill order; rest deferred to later plates)
- dispenser, source plate type, target plate type, final well volume (for the run-config reminder)

Then **derive and state the well budget** and confirm it fits:
`n_per_moa · |MoA| · replicates + dmso_replicates = usable_wells`. If it doesn't divide
evenly, surface it and help the user adjust before proceeding.

## 3. Co-author the experiment plan (.md)
Create or update the experiment markdown (e.g. `inputs/incoming/raw/<EXP_ID>.md`) in the
proper-doc style: metadata header; objective tied to the assay/readout; assay section
(mark unknowns TBD); materials; coverage (including any compound absent from the library);
experimental design (scope/batching, layout parameters, well budget, layout generation);
selection rule; and a run-config reminder. Concise, detailed, no filler. Confirm with the user.

## 4. Build the runspec
Write `runspec.json` (schema in the reference) capturing the confirmed parameters and the
output filenames/locations. Default outputs:
`inputs/incoming/preprocessed/{source_plate_layout,meta,plaid_feeder}/iPLAID_*.csv` and
`inputs/incoming/raw/raw_meta.csv`.

## 5. Dispatch the lana subagent
Call the **Agent** tool with `subagent_type: "lana"`. Pass: the provider-library path, the
target-compounds path, the runspec path (or inline runspec), and the output locations. The
subagent normalizes the inputs, runs `agents/lana/generate.py` then `agents/lana/validate.py`
in the `iplaid-test` Docker image, and returns only when **ALL CHECKS PASSED**.

## 6. Report back
Relay the subagent's result: the four output paths, the validator summary (per-MoA counts,
well budget), unmatched/missing/deferred compounds, name canonicalizations, and the
run-config reminder (dispenser, source/target plate type, final well volume, DMSO cap
≥ `max(target_uM)/stock_mM · 100 %`). Do not claim success unless the subagent reported
`ALL CHECKS PASSED`.
