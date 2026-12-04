import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { PageHeader } from "@/components/Layout";
import { useToast } from "@/components/Toast";
import { ErrorBox, Modal, Pill, ProgressBar, Spinner, Field } from "@/components/ui";
import { ScanViewer, type ViewerLayer } from "@/features/analysis/ScanViewer";
import { FindingCards, FlagList, MeasurementTable, PredictionCard, QualityCard } from "@/features/analysis/panels";
import { useAuth } from "@/hooks/useAuth";
import { invalidateImage, useAsync, useInterval } from "@/hooks/useData";
import { api, download } from "@/services/api";
import { bytes, dateTimeLabel, labelFor } from "@/services/format";

const ACTIVE = new Set(["queued", "running", "retrying"]);

export function ScanPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const toast = useToast();
  const { hasRole } = useAuth();
  const [resultId, setResultId] = useState<number | undefined>(undefined);
  const { data, error, reload } = useAsync(() => api.results(id, resultId), [id, resultId]);
  const [rerun, setRerun] = useState(false);
  const [plane, setPlane] = useState("");
  const [subplane, setSubplane] = useState("");
  const [spacingOpen, setSpacingOpen] = useState(false);
  const [spacingValue, setSpacingValue] = useState("");

  const jobActive = !!data?.job && ACTIVE.has(data.job.status);
  useInterval(() => reload(true), jobActive ? 1200 : null);

  const layers: ViewerLayer[] = useMemo(() => {
    if (!data?.result) return [];
    return data.result.artifacts
      .filter((a) => a.kind !== "annotated")
      .map((a) => ({ key: a.name, label: a.label.replace("Grad-CAM++ ", "Grad-CAM: "), url: a.url, kind: a.kind }))
      .concat(data.result.artifacts.filter((a) => a.kind === "annotated").map((a) => ({ key: a.name, label: "Annotated", url: a.url, kind: a.kind })));
  }, [data?.result?.id]);

  async function startAnalysis(overrides: { override_plane?: string | null; override_subplane?: string | null } = {}) {
    try {
      await api.analyze(id, overrides);
      setResultId(undefined);
      toast("Analysis queued", "info");
      setRerun(false);
      reload(true);
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Could not start analysis", "error");
    }
  }

  async function calibrate(spacing: number | null) {
    try {
      await api.calibrate(id, spacing);
      toast(spacing ? `Calibrated: ${spacing.toFixed(4)} mm/pixel. Measurements and risk updated.` : "Calibration removed", "success");
      setSpacingOpen(false);
      reload(true);
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Calibration failed", "error");
    }
  }

  async function remove() {
    if (!data) return;
    if (!window.confirm("Delete this scan and all of its analyses?")) return;
    try {
      await api.deleteScan(id);
      invalidateImage(`/api/scans/${id}/`);
      toast("Scan deleted", "success");
      navigate(`/studies/${data.study_id}`);
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Delete failed", "error");
    }
  }

  if (error) return <div className="page"><ErrorBox message={error} onRetry={() => reload()} /></div>;
  if (!data) return <div className="page"><Spinner label="Loading scan" /></div>;
  const scan = data.scan;
  const result = data.result;
  const d = result?.data;

  return (
    <div className="page">
      <PageHeader
        back={{ to: `/studies/${data.study_id}`, label: `Study #${data.study_id}` }}
        title={
          <span>
            Scan #{scan.id} {d && <span className="title-tag">{d.routing.plane_display ?? labelFor(d.routing.plane)}{d.routing.subplane ? ` · ${d.routing.subplane_display ?? labelFor(d.routing.subplane)}` : ""}</span>}
          </span>
        }
        subtitle={
          <span className="mono">
            {scan.original_filename} · {scan.width}×{scan.height} · {scan.file_format.toUpperCase()} · {bytes(scan.size_bytes)}
          </span>
        }
        actions={
          <>
            <button className="btn btn-ghost" onClick={() => download(`/api/scans/${id}/original`, scan.original_filename).catch((e) => toast(e.message, "error"))}>
              <Icon name="download" size={16} /> Original
            </button>
            <button className="btn btn-ghost" onClick={() => { setSpacingValue(scan.pixel_spacing_mm?.toString() ?? ""); setSpacingOpen(true); }}>
              <Icon name="target" size={16} /> Spacing
            </button>
            {hasRole("admin", "clinician") && (
              <button className="btn btn-danger-ghost" onClick={remove}>
                <Icon name="trash" size={16} />
              </button>
            )}
            <button className="btn btn-primary" disabled={jobActive} onClick={() => (result ? setRerun(true) : startAnalysis())}>
              <Icon name="refresh" size={16} /> {result ? "Re-analyse" : "Analyse"}
            </button>
          </>
        }
      />
      {jobActive && data.job && (
        <div className="card job-card">
          <div className="job-row">
            <span className="spinner" />
            <strong>Analysis {data.job.status}</strong>
            <span className="muted">{labelFor(data.job.stage)}</span>
            <span className="grow" />
            <span className="muted small">attempt {Math.max(1, data.job.attempts)} of {data.job.max_attempts} · {data.job.backend}</span>
          </div>
          <ProgressBar value={data.job.progress} />
        </div>
      )}
      {data.job?.status === "failed" && (
        <ErrorBox message={`Last analysis failed: ${data.job.error ?? "unknown error"}`} onRetry={() => startAnalysis()} />
      )}
      {!scan.pixel_spacing_mm && (
        <div className="alert alert-warn">
          <Icon name="target" /> This scan is not calibrated, so measurements are shown in pixels and z-scores are unavailable. Use <strong>Calibrate</strong> in the viewer on the depth scale or enter the pixel spacing.
        </div>
      )}
      <div className="scan-layout">
        <div className="stack">
          <ScanViewer baseUrl={`/api/scans/${id}/image`} width={scan.width} height={scan.height} layers={layers} spacing={scan.pixel_spacing_mm} onCalibrate={(value) => calibrate(value)} />
          {d && (
            <div className="card">
              <div className="card-head">
                <h3>Biometry</h3>
                <span className="muted small">{d.routing.planned_measurements.length ? `Planned: ${d.routing.planned_measurements.join(", ")}` : "No biometry for this plane"}</span>
              </div>
              <MeasurementTable items={d.measurements} />
              {d.segmentations.length > 0 && (
                <div className="seg-notes">
                  {d.segmentations.map((sgm) => (
                    <div key={sgm.target} className="muted small">
                      <strong>{labelFor(sgm.target)}:</strong> {sgm.method === "model" ? `${sgm.model.arch} v${sgm.model.version}` : `${sgm.model.arch} (classical method)`} · quality {sgm.quality.toFixed(2)} ({sgm.quality_tier})
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
          {d && (
            <div className="card">
              <div className="card-head">
                <h3>Scan-level risk assessment</h3>
                <span className="muted small">Study-level risk combines all scans</span>
              </div>
              <FindingCards findings={d.findings} learned={d.learned_findings} />
            </div>
          )}
        </div>
        <div className="stack">
          {!result && !jobActive && (
            <div className="card">
              <p className="muted">This scan has not been analysed yet.</p>
              <button className="btn btn-primary" onClick={() => startAnalysis()}>
                Run analysis
              </button>
            </div>
          )}
          {d && <PredictionCard title="Anatomical plane" prediction={d.plane} routedLabel={d.routing.plane} />}
          {d?.subplane && <PredictionCard title={d.subplane.role === "auxiliary" ? "Brain subplane (auxiliary)" : "Brain subplane"} prediction={d.subplane} routedLabel={d.routing.subplane} />}
          {d && <QualityCard data={d} />}
          {d && (
            <div className="card">
              <div className="card-head">
                <h3>Flags</h3>
                <Pill value={result?.requires_review ? "review" : "ok"} label="Clinician review required" tone="info" />
              </div>
              <FlagList flags={d.flags} />
            </div>
          )}
          {data.history.length > 1 && (
            <div className="card">
              <div className="card-head">
                <h3>Analysis history</h3>
              </div>
              <ul className="history">
                {data.history.map((h) => (
                  <li key={h.result_id} className={h.result_id === result?.id ? "on" : ""} onClick={() => setResultId(h.is_current ? undefined : h.result_id)}>
                    <span>{dateTimeLabel(h.created_at)}</span>
                    <span className="muted small">
                      {labelFor(h.plane_label)}
                      {h.subplane_label ? ` · ${labelFor(h.subplane_label)}` : ""}
                    </span>
                    {h.is_current && <Pill value="current" label="Current" tone="ok" />}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
      {rerun && (
        <Modal
          title="Re-analyse scan"
          onClose={() => setRerun(false)}
          footer={
            <>
              <button className="btn btn-ghost" onClick={() => setRerun(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={() => startAnalysis({ override_plane: plane || null, override_subplane: plane === "head" || (!plane && d?.routing.plane === "head") ? subplane || null : null })}>
                Run analysis
              </button>
            </>
          }
        >
          <div className="form-grid">
            <p className="muted small">Optionally override the AI routing if the plane was misclassified. Overrides are recorded in the audit log and shown on the report.</p>
            <Field label="Plane">
              <select value={plane} onChange={(e) => setPlane(e.target.value)}>
                <option value="">Use AI prediction</option>
                <option value="head">Head</option>
                <option value="abdomen">Abdomen</option>
                <option value="other">Other</option>
              </select>
            </Field>
            {(plane === "head" || (!plane && d?.routing.plane === "head")) && (
              <Field label="Brain subplane">
                <select value={subplane} onChange={(e) => setSubplane(e.target.value)}>
                  <option value="">Use AI prediction</option>
                  <option value="transthalamic">Trans-thalamic (HC, BPD, OFD)</option>
                  <option value="transventricular">Trans-ventricular (HC, LVW)</option>
                  <option value="transcerebellar">Trans-cerebellar (HC)</option>
                </select>
              </Field>
            )}
          </div>
        </Modal>
      )}
      {spacingOpen && (
        <Modal
          title="Pixel spacing"
          onClose={() => setSpacingOpen(false)}
          footer={
            <>
              {scan.pixel_spacing_mm && (
                <button className="btn btn-danger-ghost" onClick={() => calibrate(null)}>
                  Remove
                </button>
              )}
              <button className="btn btn-ghost" onClick={() => setSpacingOpen(false)}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={() => calibrate(Number(spacingValue))} disabled={!(Number(spacingValue) > 0)}>
                Save
              </button>
            </>
          }
        >
          <div className="form-grid">
            <Field label="Millimetres per pixel" hint={`Current source: ${scan.spacing_source ?? "none"}. Changing spacing recalculates measurements and risk without re-running the models.`}>
              <input type="number" step="0.0001" min="0" value={spacingValue} onChange={(e) => setSpacingValue(e.target.value)} autoFocus />
            </Field>
          </div>
        </Modal>
      )}
    </div>
  );
}
