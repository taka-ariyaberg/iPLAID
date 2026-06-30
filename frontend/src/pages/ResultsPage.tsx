import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { PlateGrid } from "../components/PlateGrid";
import { ResultsHero } from "../components/results/ResultsHero";
import { SourcePlatePanel } from "../components/results/SourcePlatePanel";
import { apiClient } from "../services/apiClient";
import type { BootstrapResponse, JobRecord } from "../types";
import { canonicalWellId } from "../utils/wellUtils";
import "../styles/ResultsPage.css";

export function ResultsPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const [job, setJob] = useState<JobRecord | null>(null);
  const [bootstrap, setBootstrap] = useState<BootstrapResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    void apiClient.getBootstrap().then(setBootstrap).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!jobId) return;

    const resolvedJobId = jobId;
    let cancelled = false;
    let timerId: number | undefined;

    async function loadRun() {
      try {
        const payload = await apiClient.getRun(resolvedJobId);
        if (cancelled) return;
        setJob(payload);
        setErrorMessage(null);
        if (payload.status === "queued" || payload.status === "running") {
          timerId = window.setTimeout(() => { void loadRun(); }, 2000);
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(error instanceof Error ? error.message : "Failed to load run details.");
        }
      }
    }

    void loadRun();

    return () => {
      cancelled = true;
      if (timerId) window.clearTimeout(timerId);
    };
  }, [jobId]);

  if (!jobId) return <section className="page-state">Missing run identifier.</section>;
  if (!job) return <section className="page-state">Loading run...</section>;

  const targetPreview = job.resultPreview ?? job.preview;
  const targetPlateDefinitions =
    bootstrap?.target_plate_definitions_by_dispenser?.[job.config.dispenser] ??
    bootstrap?.targetPlateDefinitions;
  const targetPlateDef = targetPlateDefinitions?.find(
    (d) => d.id === job.config.target_plate_type,
  );
  const sourcePlateDefinitions =
    bootstrap?.source_plate_definitions_by_dispenser?.[job.config.dispenser] ??
    bootstrap?.sourcePlateDefinitions;
  const sourcePlateDef = sourcePlateDefinitions?.find(
    (d) => d.id === job.config.sourceplate_type,
  );

  // Wells that were skipped because their compound was excluded from the run.
  // PlateGrid keys cells as `${plateId}:${formatWellId(rowLabel, column)}` which
  // is the zero-padded canonical form (e.g. "plate_1:A01", "plate_1:D04",
  // "plate_1:D17"). The backend emits raw target_well strings that may be
  // unpadded (e.g. "D4", "A1"), so canonicalize before building the lookup set.
  const excludedWells = new Set(
    (job.excludedTargetWells ?? []).map(
      (etw) => `${etw.target_plate}:${canonicalWellId(etw.target_well)}`,
    ),
  );

  return (
    <div className="results-layout">
      <ResultsHero job={job} />

      {errorMessage && (
        <section className="status-banner is-error">{errorMessage}</section>
      )}
      {job.excludedCompounds && job.excludedCompounds.length > 0 && (
        <section className="status-banner is-error">
          <strong>Some compounds were dropped — source plate is full.</strong>{" "}
          These compounds aren't in the protocol. Their destination wells
          (red diagonal above) will stay empty.
          <ul>
            {job.excludedCompounds.map((ec) => (
              <li key={ec.compound}>
                <strong>{ec.compound}</strong> — needs {ec.stocks_needed} wells,
                {" "}only {ec.free_wells_remaining} free
              </li>
            ))}
          </ul>
        </section>
      )}
      {job.warnings && job.warnings.some((w) => w.kind === "scatter") && (
        <section className="status-banner is-warning">
          <strong>Some compounds didn't fit the standard source-plate layout.</strong>{" "}
          Their stocks landed in scattered wells instead of a single row. Fill
          each well individually.
          <ul>
            {job.warnings
              .filter((w) => w.kind === "scatter")
              .map((w) => (
                <li key={w.compound}>
                  <strong>{w.compound}</strong> — {w.wells?.join(", ")}
                </li>
              ))}
          </ul>
        </section>
      )}
      {job.error && (
        <section className="panel-surface results-error-block">
          <p className="section-kicker">Pipeline failure</p>
          <h3>{job.error.message}</h3>
          {job.error.details && (
            <details className="results-error-details">
              <summary>Technical details</summary>
              <pre>{job.error.details}</pre>
            </details>
          )}
        </section>
      )}

      <PlateGrid
        preview={targetPreview}
        title={job.status === "completed" ? "Processed target plate layout" : "Submitted target plate layout"}
        plateDef={targetPlateDef}
        exportProjectDetails={[job.config.user_name, job.config.protocol_name]}
        exportScope="target"
        showDefaultTooltip
        excludedWells={excludedWells}
      />

      <SourcePlatePanel job={job} plateDef={sourcePlateDef} />
    </div>
  );
}
