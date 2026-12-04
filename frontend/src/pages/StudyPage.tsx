import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { PageHeader } from "@/components/Layout";
import { useToast } from "@/components/Toast";
import { AuthedImg, Empty, ErrorBox, Pill, ProgressBar, Spinner } from "@/components/ui";
import { FindingCards, MeasurementTable } from "@/features/analysis/panels";
import { StudyFormModal } from "@/features/patients/StudyFormModal";
import { UploadPanel } from "@/features/scan-upload/UploadPanel";
import { useAsync, useInterval } from "@/hooks/useData";
import { api, ApiError } from "@/services/api";
import { dateLabel, gaLabel, labelFor, pct } from "@/services/format";
import type { Report } from "@/types";

const ACTIVE = new Set(["queued", "running", "retrying"]);

export function StudyPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const toast = useToast();
  const study = useAsync(() => api.study(id), [id]);
  const scans = useAsync(() => api.scans(id), [id]);
  const [report, setReport] = useState<Report | null>(null);
  const [reportMissing, setReportMissing] = useState(false);
  const [editing, setEditing] = useState(false);
  const activeBefore = useRef(0);

  async function loadReport() {
    try {
      setReport(await api.studyReport(id));
      setReportMissing(false);
    } catch (exc) {
      if (exc instanceof ApiError && exc.status === 404) setReportMissing(true);
    }
  }

  useEffect(() => {
    loadReport();
  }, [id]);

  const activeCount = scans.data?.filter((s) => s.latest_job_status && ACTIVE.has(s.latest_job_status)).length ?? 0;
  useInterval(() => scans.reload(true), activeCount > 0 ? 1500 : null);
  useEffect(() => {
    if (activeBefore.current > 0 && activeCount === 0) {
      loadReport();
      study.reload(true);
    }
    activeBefore.current = activeCount;
  }, [activeCount]);

  async function analyzeAll() {
    const pending = scans.data?.filter((s) => s.status !== "analyzed" && !(s.latest_job_status && ACTIVE.has(s.latest_job_status))) ?? [];
    await Promise.all(pending.map((s) => api.analyze(s.id).catch(() => null)));
    toast(`${pending.length} scan(s) queued`, "info");
    scans.reload(true);
  }

  if (study.error) return <div className="page"><ErrorBox message={study.error} /></div>;
  if (!study.data) return <div className="page"><Spinner label="Loading study" /></div>;
  const s = study.data;
  const unanalyzed = scans.data?.filter((x) => x.status !== "analyzed" && !(x.latest_job_status && ACTIVE.has(x.latest_job_status))).length ?? 0;

  return (
    <div className="page">
      <PageHeader
        back={{ to: `/patients/${s.patient_id}`, label: s.patient_name || s.patient_mrn || "Patient" }}
        title={`Study #${s.id} · ${dateLabel(s.study_date)}`}
        subtitle={
          <span>
            <span className="mono">{s.patient_mrn}</span> · GA <strong>{gaLabel(s.gestational_age_weeks)}</strong>
            {s.indication ? ` · ${s.indication}` : ""}
          </span>
        }
        actions={
          <>
            <button className="btn btn-ghost" onClick={() => setEditing(true)}>
              <Icon name="edit" size={16} /> Edit study
            </button>
            {unanalyzed > 0 && (
              <button className="btn btn-ghost" onClick={analyzeAll}>
                <Icon name="play" size={16} /> Analyse {unanalyzed}
              </button>
            )}
            <button className="btn btn-primary" disabled={!report} onClick={() => navigate(`/studies/${id}/report`)}>
              <Icon name="report" size={16} /> {report?.status === "approved" ? "View report" : "Review report"}
            </button>
          </>
        }
      />
      {!s.gestational_age_weeks && (
        <div className="alert alert-warn">
          <Icon name="warning" /> Gestational age is not recorded. HC and AC z-scores and IUGR / microcephaly risk need GA.
          <button className="btn btn-ghost btn-sm" onClick={() => setEditing(true)}>
            Add GA
          </button>
        </div>
      )}
      <div className="grid-side wide-left">
        <div className="stack">
          <UploadPanel studyId={id} onUploaded={() => scans.reload(true)} />
          <div className="card">
            <div className="card-head">
              <h3>Scans</h3>
              <span className="muted small">{scans.data?.length ?? 0} images</span>
            </div>
            {scans.error && <ErrorBox message={scans.error} />}
            {scans.data && scans.data.length === 0 && <Empty title="No scans uploaded" icon="scan">Upload head, abdomen or other fetal planes above.</Empty>}
            <div className="scan-grid">
              {scans.data?.map((scan) => {
                const active = scan.latest_job_status && ACTIVE.has(scan.latest_job_status);
                return (
                  <button key={scan.id} className="scan-tile" onClick={() => navigate(`/scans/${scan.id}`)}>
                    <AuthedImg src={`/api/scans/${scan.id}/thumbnail`} alt={scan.original_filename} className="scan-thumb" />
                    <div className="scan-tile-body">
                      <div className="truncate strong" title={scan.original_filename}>
                        {scan.plane_label ? `${labelFor(scan.plane_label)}${scan.subplane_label ? ` · ${labelFor(scan.subplane_label)}` : ""}` : scan.original_filename}
                      </div>
                      <div className="muted tiny truncate">
                        #{scan.id} · {scan.original_filename}
                      </div>
                      {active ? (
                        <ProgressBar value={scan.latest_job_progress ?? 0} label={scan.latest_job_status ?? ""} />
                      ) : (
                        <div className="scan-tile-foot">
                          <Pill value={scan.status} />
                          {scan.plane_confidence !== null && <span className="mono small">{pct(scan.plane_confidence, 0)}</span>}
                          {!scan.pixel_spacing_mm && <span className="pill pill-warn" title="No pixel spacing">uncal.</span>}
                        </div>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
        <div className="stack">
          <div className="card">
            <div className="card-head">
              <h3>Study risk summary</h3>
              {report && <Pill value={report.status} />}
            </div>
            {!report && reportMissing && <div className="muted small">Available after the first scan is analysed.</div>}
            {report && (
              <>
                {report.content.risk_summary.biometric_ga_label && (
                  <div className="note small">
                    Biometric GA from HC: <strong>{report.content.risk_summary.biometric_ga_label}</strong>
                    {report.content.risk_summary.ga_discrepancy_weeks !== undefined && ` (${report.content.risk_summary.ga_discrepancy_weeks > 0 ? "+" : ""}${report.content.risk_summary.ga_discrepancy_weeks.toFixed(1)} wk vs recorded)`}
                  </div>
                )}
                <FindingCards findings={report.content.findings} learned={report.content.learned_findings} />
              </>
            )}
          </div>
          {report && (
            <div className="card">
              <div className="card-head">
                <h3>Selected biometry</h3>
                <span className="muted small">Best-quality value per measurement</span>
              </div>
              <MeasurementTable items={report.content.measurements} showScan />
            </div>
          )}
        </div>
      </div>
      {editing && (
        <StudyFormModal
          patientId={s.patient_id}
          study={s}
          onClose={() => setEditing(false)}
          onSaved={(saved) => {
            setEditing(false);
            study.setData(saved);
            loadReport();
            toast("Study updated; risk re-evaluated", "success");
          }}
        />
      )}
    </div>
  );
}
