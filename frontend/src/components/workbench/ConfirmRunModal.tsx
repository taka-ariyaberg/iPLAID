import type { DeviationPreview, SolventFamily } from "../../types";
import "./ConfirmRunModal.css";

type ConfirmRunModalProps = {
  hasEdits: boolean;
  isEditMode: boolean;
  sourceLayoutFileName?: string | null;
  sourcePlateType?: string;
  solventFamilies: SolventFamily[];
  solventCaps?: Record<string, number> | null;
  deviationPreview: DeviationPreview | null;
  previewLoading: boolean;
  previewError: string | null;
  onApplyWorkingVolume: (volumeUl: number) => void;
  onConfirm: () => void;
  onClose: () => void;
};

function fmtConc(x: number): string {
  return String(Number(x.toFixed(3)));
}

function fmtPct(x: number): string {
  return `${x >= 0 ? "+" : ""}${x.toFixed(1)}%`;
}

function DeviationSection({
  preview,
  loading,
  error,
  onApplyWorkingVolume,
}: {
  preview: DeviationPreview | null;
  loading: boolean;
  error: string | null;
  onApplyWorkingVolume: (v: number) => void;
}) {
  if (loading) {
    return (
      <div className="confirm-deviation is-loading">
        Checking achievable concentrations…
      </div>
    );
  }

  if (error && !preview) {
    return (
      <div className="confirm-deviation is-info">
        Couldn’t check achievable concentrations ({error}). You can still proceed;
        actual achieved values are recorded in the iMETA.
      </div>
    );
  }

  if (!preview) return null;

  if (preview.ok === false) {
    return (
      <div className="confirm-deviation is-blocking">
        <p className="confirm-deviation-title">This run can’t proceed</p>
        {preview.blocking_hint && (
          <p className="confirm-deviation-fix">→ {preview.blocking_hint}</p>
        )}
        <details className="confirm-deviation-details">
          <summary>
            {preview.blocking_issues.length} affected
            {preview.blocking_issues.length === 1 ? " item" : " items"}
          </summary>
          <ul>
            {preview.blocking_issues.map((issue, i) => (
              <li key={i}>{issue}</li>
            ))}
          </ul>
        </details>
      </div>
    );
  }

  const { deviations, max_deviation_pct, threshold_exceeded, threshold_pct, suggestion, warnings } = preview;

  const warningsNote =
    warnings && warnings.length > 0 ? (
      <div className="confirm-deviation is-warn">
        {warnings.map((w, i) => (
          <p key={i} className="confirm-deviation-max">⚠ {w}</p>
        ))}
      </div>
    ) : null;

  if (!threshold_exceeded) {
    const exact = max_deviation_pct < 0.05;
    return (
      <>
        {warningsNote}
        <div className="confirm-deviation is-ok">
          {exact ? (
            <>✓ Every target concentration is exactly achievable on the dispenser’s
            volume grid — no rounding needed.</>
          ) : (
            <>✓ All target concentrations are achievable on the dispenser’s volume
            grid; the largest rounding deviation is {max_deviation_pct.toFixed(1)}%
            (within the {threshold_pct}% tolerance).</>
          )}
        </div>
      </>
    );
  }

  return (
    <>
    {warningsNote}
    <div className="confirm-deviation is-warn">
      <p className="confirm-deviation-title">
        ⚠ Exact target concentrations aren’t achievable on the dispenser’s volume grid
      </p>
      <table className="confirm-deviation-table">
        <thead>
          <tr>
            <th>Requested</th>
            <th>Achievable</th>
            <th>Δ</th>
            <th>Wells</th>
          </tr>
        </thead>
        <tbody>
          {deviations
            .filter((d) => Math.abs(d.deviation_pct) > 0.0005)
            .map((d, i) => (
              <tr key={i} className={Math.abs(d.deviation_pct) > threshold_pct ? "is-over" : ""}>
                <td>{fmtConc(d.requested_uM)} µM</td>
                <td>{fmtConc(d.achieved_uM)} µM</td>
                <td>{fmtPct(d.deviation_pct)}</td>
                <td>{d.n_wells}</td>
              </tr>
            ))}
        </tbody>
      </table>
      <p className="confirm-deviation-max">Max deviation {max_deviation_pct.toFixed(1)}%.</p>
      {suggestion ? (
        <div className="confirm-deviation-suggestion">
          <span>
            At <strong>{fmtConc(suggestion.working_volume_ul)} µL</strong> final well volume,
            max deviation would drop to ~{suggestion.projected_max_deviation_pct.toFixed(1)}%.
          </span>
          <button
            type="button"
            className="confirm-deviation-apply"
            onClick={() => onApplyWorkingVolume(suggestion.working_volume_ul)}
          >
            Use {fmtConc(suggestion.working_volume_ul)} µL
          </button>
        </div>
      ) : (
        <p className="confirm-deviation-hint">
          To reduce deviation, use a lower-concentration stock or a larger final well volume.
        </p>
      )}
    </div>
    </>
  );
}

export function ConfirmRunModal({
  hasEdits,
  isEditMode,
  sourceLayoutFileName,
  sourcePlateType,
  solventFamilies,
  solventCaps,
  deviationPreview,
  previewLoading,
  previewError,
  onApplyWorkingVolume,
  onConfirm,
  onClose,
}: ConfirmRunModalProps) {
  const blocking = deviationPreview?.ok === false;
  const proceedDisabled = isEditMode || previewLoading || blocking;

  return (
    <div className="confirm-modal-backdrop" onClick={onClose}>
      <div className="confirm-modal" onClick={(e) => e.stopPropagation()}>
        <div className="confirm-modal-header">
          <h3>Start iPLAID run</h3>
        </div>
        <div className="confirm-modal-body">
          {isEditMode && (
            <p className="confirm-modal-warning">
              ⚠ Exit edit mode before starting a run — save or revert your changes first.
            </p>
          )}
          {hasEdits && !isEditMode && (
            <p className="confirm-modal-info">
              iPLAID will process your <strong>edited layout</strong>.
            </p>
          )}
          {!hasEdits && !isEditMode && (
            <p className="confirm-modal-info">
              iPLAID will process the <strong>original layout</strong>.
            </p>
          )}

          <DeviationSection
            preview={deviationPreview}
            loading={previewLoading}
            error={previewError}
            onApplyWorkingVolume={onApplyWorkingVolume}
          />

          <div className="confirm-modal-source">
            <span className="confirm-modal-source-label">Source plate layout</span>
            {sourceLayoutFileName ? (
              <>
                <strong>{sourceLayoutFileName}</strong>
                <p>
                  This uploaded CSV will be used as the source of truth for source
                  plate wells{sourcePlateType ? ` on ${sourcePlateType}` : ""}.
                  The result artifact will summarize source plate usage instead
                  of generating preparation instructions.
                </p>
              </>
            ) : (
              <p>
                No source plate layout uploaded. iPLAID will assign source wells
                and generate source preparation output when supported.
              </p>
            )}
          </div>
          {solventFamilies.length > 0 && (
            <div className="confirm-solvent-caps">
              <p className="confirm-solvent-caps-title">
                Solvent caps (% of final well volume)
              </p>
              <ul>
                {solventFamilies.map((f) => {
                  const set = solventCaps?.[f.solventKey];
                  const isDefault = set === undefined || set === f.defaultCapPct;
                  const value = set ?? f.defaultCapPct;
                  return (
                    <li key={f.solventKey}>
                      {f.solvent}: {value}% {isDefault ? "(default)" : "(set)"}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
        <div className="confirm-modal-footer">
          <button type="button" className="confirm-modal-cancel" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="confirm-modal-confirm"
            disabled={proceedDisabled}
            onClick={onConfirm}
          >
            {previewLoading ? "Checking…" : "Confirm & start"}
          </button>
        </div>
      </div>
    </div>
  );
}
