# lana reference — iPLAID input schemas, join & canonicalization rules

lana turns a provider compound-library file (any format) + a target-compounds file
(any format) into the four iPLAID preprocessed CSVs, mistake-free.

The deterministic engine (`generate.py` / `validate.py`) is exact. The **only**
variable step is normalizing the two messy inputs into the two fixed-schema
intermediates below — that is the model's job.

---

## Normalized intermediates (the model produces these)

### `library_normalized.csv` — one row per physical source-plate well
Required columns (extra columns are passed through verbatim into `raw_meta.csv`):

| column | meaning |
|---|---|
| `source_plate` | rack/plate barcode (physical) |
| `source_well` | well address, letters+digits, e.g. `A03`, `P24` |
| `provider_name` | the provider's compound name (kept in raw_meta) |
| `cas` | CAS number (primary join key) |
| `inchikey` | InChIKey if available, else blank (fallback join key) |
| `stock_mM` | stock concentration in mM |
| `stock_uL` | loaded volume per well in µL |
| `solvent` | e.g. `DMSO` |

Row order **must be physical fill order** — the selection rule walks this order.

### `targets_normalized.csv` — the desired screen
| column | meaning |
|---|---|
| `name` | desired compound name (becomes the canonical name source) |
| `cas` | CAS number |
| `inchikey` | InChIKey if available, else blank |
| `moa` | mechanism-of-action class label |
| `target_uM` | desired single-point assay concentration (µM) |

### `runspec.json`
```json
{
  "experiment_id": "TIMED_MOAC_LGCP_EXP01",
  "moa_order": ["AKT","CDK","HDAC","MAPK","PARP","TUB"],
  "n_per_moa": 7,
  "replicates": 7,
  "selection_rule": "first_n_per_moa_fill_order",
  "stock_filter": {"column": "source_plate", "value": "HYCPK104303"},
  "dmso": {"name":"DMSO","solvent":"DMSO","well":"P24","volume_uL":40,"replicates":14},
  "usable_wells": 308,
  "outputs": {
    "source_layout": "iPLAID_source-plate-layout.csv",
    "meta": "iPLAID_meta.csv",
    "feeder": "iPLAID_plaid-feeder.csv",
    "raw_meta": "raw_meta.csv"
  }
}
```
`stock_filter` is optional (omit to use the whole library). `moa_order` optional
(defaults to sorted unique MoAs). `usable_wells` optional (enables the budget check).

---

## The four iPLAID outputs (engine writes these — fixed schemas)

1. **source layout** `source_plate,source_well,cmpdname,solvent,conc_mM,volume_uL`
   - compound rows: `conc_mM = stock_mM > 0`, `volume_uL = stock_uL`
   - DMSO row: `cmpdname == solvent` (both `DMSO`), `conc_mM == 0`, at `dmso.well`, `dmso.volume_uL`
2. **meta** `cmpdname,highest_stock_mM,solvent`
   - compounds: `highest_stock_mM > 0`; DMSO control row `DMSO,0,DMSO`
   - every solvent used by a compound needs a matching control row
3. **plaid-feeder** `compound_name,concentration_uM,replicate_number,role`
   - treatment rows: `concentration_uM = target_uM`, `replicate_number = replicates`, `role = treatment`
   - solvent row: `DMSO,0,<dmso.replicates>,solvent`
   - **parsed by a naïve comma-split on the frontend → compound names must contain NO commas**
4. **raw_meta** — master reference: all `library_normalized` rows + all extra columns
   + joined `moa`, `target_uM`, `canonical_name`. Not an iPLAID input; full provenance.

---

## Join strategy (library ↔ targets)
Tiered, first hit wins, per library row:
1. **CAS** (uppercased/stripped) — primary
2. **InChIKey skeleton** (first 14 chars) — catches salt-form CAS mismatches
3. **normalized name** (lowercased, whitespace-collapsed) — last resort

Salt-form aliases (e.g. a free-base CAS in targets vs a salt CAS in the library)
are reconciled by tier 2/3. If a known alias has neither a shared InChIKey nor a
matching name, the model must reconcile it during normalization (set a matching
`cas`/`inchikey`). The engine **reports every unmatched row** — never silently drops.

## Canonical compound name (the join key across the 3 iPLAID files)
From `targets_normalized.name`:
1. drop a trailing ` (synonym…)` group (the usual source of commas)
2. remove any remaining commas; collapse whitespace
Used identically in source-layout / meta / feeder so the name-based join is clean.
Must be unique after normalization (engine errors on collision).

## Selection rule
`first_n_per_moa_fill_order`: within each MoA, take the first `n_per_moa` compounds
in `library_normalized` fill order (after `stock_filter`). Engine errors if any MoA
has fewer than `n_per_moa` eligible. Unselected compounds are reported as deferred.

---

## Edge cases the engine handles / reports (never silently)
- **Compound in targets but absent from library** → reported as missing; excluded.
- **Salt-form CAS mismatch** → resolved via InChIKey/name tier; else flagged.
- **Compound only on a non-selected stock tier** → excluded by `stock_filter`; reported.
- **MoA with < n_per_moa eligible** → hard error (cannot balance).
- **Comma in a compound name** → hard error (would corrupt the feeder).
- **Duplicate canonical name** / **duplicate source well** → hard error.
- **Well outside plate geometry** → caught later by iPLAID; engine keeps addresses verbatim.
- **Well budget mismatch** (`n_per_moa·|moa|·replicates + dmso.replicates ≠ usable_wells`)
  → hard error when `usable_wells` is given.

## Run-config NOT produced here (set in the workbench)
dispenser, source plate type, target plate type, final well volume, and the DMSO cap
(must be ≥ `max(target_uM)/stock_mM·100` %, e.g. 13.3 µM from 10 mM ⇒ ≥ 0.133 %).
