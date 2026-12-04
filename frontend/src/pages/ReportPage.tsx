import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { PageHeader } from "@/components/Layout";
import { useToast } from "@/components/Toast";
import { AuthedImg, ErrorBox, Field, Pill, Spinner } from "@/components/ui";
import { FindingCards, FlagList, MeasurementTable } from "@/features/analysis/panels";
import { useAuth } from "@/hooks/useAuth";
import { api, download } from "@/services/api";
import { CONDITION_NAMES, dateLabel, dateTimeLabel, labelFor, pct } from "@/services/format";
import type { ClinicianFinding, Report } from "@/types";

const CONDITIONS: ClinicianFinding["condition"][] = ["iugr", "microcephaly", "hydrocephalus"];
const OVERRIDES = ["HC", "AC", "LVW", "BPD", "OFD"] as const;
const DECISIONS: Record<string, string> = { approve: "Approved", reject: "Rejected", request_rescan: "Rescan requested" };

export function ReportPage() {
  const studyId = Number(useParams().id);
  const navigate = useNavigate();
  const toast = useToast();
  const { hasRole } = useAuth();
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [impression, setImpression] = useState("");
  const [notes, setNotes] = useState("");
  const [findings, setFindings] = useState<Record<string, ClinicianFinding>>({});
  const [overrides, setOverrides] = useState<Record<string, string>>({});

  function hydrate(value: Report) {
    setReport(value);
    setImpression(value.clinician_impression ?? "");
    setNotes(value.clinician_notes ?? "");
    const map: Record<string, ClinicianFinding> = {};
    CONDITIONS.forEach((c) => {
      map[c] = value.clinician_findings.find((f) => f.condition === c) ?? { condition: c, status: "not_assessed", note: "" };
    });
    setFindings(map);
    const o: Record<string, string> = {};
    Object.entries(value.measurement_overrides ?? {}).forEach(([k, v]) => (o[k] = String(v)));
    setOverrides(o);
  }

  async function load(reportId?: number) {
    try {
      hydrate(reportId ? await api.report(reportId) : await api.studyReport(studyId));
      setError(null);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Failed to load report");
    }
  }

  useEffect(() => {
    load();
  }, [studyId]);

  function payload() {
    const measurement_overrides: Record<string, number> = {};
    Object.entries(overrides).forEach(([k, v]) => {
      if (v !== "" && Number(v) > 0) measurement_overrides[k] = Number(v);
    });
    return {
      impression: impression.trim() || null,
      notes: notes.trim() || null,
      clinician_findings: Object.values(findings).map((f) => ({ ...f, note: f.note?.trim() || null })),
      measurement_overrides,
    };
  }

  async function saveDraft() {
    if (!report) return;
    setBusy(true);
    try {
      hydrate(await api.saveDraft(report.id, payload()));
      toast("Draft saved", "success");
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Save failed", "error");
    } finally {
      setBusy(false);
    }
  }

  async function decide(decision: "approve" | "reject" | "request_rescan") {
    if (!report) return;
    const verb = decision === "approve" ? "approve and sign" : decision === "reject" ? "reject" : "request a rescan for";
    if (!window.confirm(`Are you sure you want to ${verb} this report?`)) return;
    setBusy(true);
    try {
      hydrate(await api.review(report.id, { decision, ...payload() }));
      toast(decision === "approve" ? "Report approved" : "Review recorded", "success");
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Review failed", "error");
    } finally {
      setBusy(false);
    }
  }

  async function regenerate() {
    setBusy(true);
    try {
      hydrate(await api.regenerateReport(studyId));
      toast("Draft regenerated from the latest analyses", "success");
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Could not regenerate", "error");
    } finally {
      setBusy(false);
    }
  }

  if (error) return <div className="page"><ErrorBox message={error} onRetry={() => load()} /></div>;
  if (!report) return <div className="page"><Spinner label="Loading report" /></div>;
  const c = report.content;
  const editable = report.status === "draft" && hasRole("admin", "clinician");
  const name = `MAACS_${c.patient.mrn}_v${report.version}`;

  return (
    <div className="page">
      <PageHeader
        back={{ to: `/studies/${studyId}`, label: `Study #${studyId}` }}
        title={
          <span>
            Report v{report.version} <Pill value={report.status} />
          </span>
        }
        subtitle={`Generated ${dateTimeLabel(report.generated_at)}${report.reviewed_at ? ` · reviewed ${dateTimeLabel(report.reviewed_at)} by ${report.reviewed_by?.full_name}` : ""}`}
        actions={
          <>
            {report.versions.length > 1 && (
              <select className="select-inline" value={report.id} onChange={(e) => load(Number(e.target.value))}>
                {report.versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    v{v.version} · {labelFor(v.status)}
                  </option>
                ))}
              </select>
            )}
            <button className="btn btn-ghost" onClick={() => download(`/api/reports/${report.id}/docx`, `${name}.docx`).catch((e) => toast(e.message, "error"))}>
              <Icon name="download" size={16} /> DOCX
            </button>
            <button className="btn btn-ghost" onClick={() => download(`/api/reports/${report.id}/pdf`, `${name}.pdf`).catch((e) => toast(e.message, "error"))}>
              <Icon name="download" size={16} /> PDF
            </button>
            {report.status !== "draft" && (
              <button className="btn btn-primary" onClick={regenerate} disabled={busy}>
                <Icon name="refresh" size={16} /> New draft
              </button>
            )}
            {report.status === "draft" && (
              <button className="btn btn-ghost" onClick={regenerate} disabled={busy} title="Rebuild the draft from the latest analyses">
                <Icon name="refresh" size={16} /> Refresh
              </button>
            )}
          </>
        }
      />
      {report.status === "draft" && (
        <div className="alert alert-info">
          <Icon name="info" /> Draft generated by MAACS. AI outputs are preliminary and must be reviewed and approved by a qualified clinician before clinical use.
        </div>
      )}
      {c.pending_scans > 0 && (
        <div className="alert alert-warn">
          <Icon name="warning" /> {c.pending_scans} scan(s) in this study are not analysed yet and are not included.
        </div>
      )}
      <div className="report-layout">
        <div className="stack">
          <div className="card report-sheet">
            <div className="sheet-head">
              <div>
                <div className="sheet-title">Fetal Ultrasound Analysis Report</div>
                <div className="muted small">Pipeline v{c.pipeline_version}</div>
              </div>
              <Pill value={report.status} />
            </div>
            <div className="sheet-grid">
              <div>
                <span>Patient</span>
                <strong>{c.patient.full_name || "De-identified"}</strong>
              </div>
              <div>
                <span>MRN</span>
                <strong className="mono">{c.patient.mrn}</strong>
              </div>
              <div>
                <span>Maternal age</span>
                <strong>{c.patient.age_years ?? "-"}</strong>
              </div>
              <div>
                <span>G / P</span>
                <strong>
                  G{c.patient.gravida ?? "-"} P{c.patient.para ?? "-"}
                </strong>
              </div>
              <div>
                <span>Study date</span>
                <strong>{dateLabel(c.study.study_date)}</strong>
              </div>
              <div>
                <span>Gestational age</span>
                <strong>{c.study.gestational_age_label ?? "Not recorded"}</strong>
              </div>
              <div>
                <span>Biometric GA (HC)</span>
                <strong>{c.risk_summary.biometric_ga_label ?? "-"}</strong>
              </div>
              <div>
                <span>Referring</span>
                <strong>{c.study.referring_clinician || "-"}</strong>
              </div>
            </div>
            {c.study.indication && <div className="muted small">Indication: {c.study.indication}</div>}
          </div>
          <div className="card">
            <div className="card-head">
              <h3>AI risk assessment</h3>
              <span className="muted small">Rule engine on INTERGROWTH-21st and ISUOG criteria</span>
            </div>
            <FindingCards findings={c.findings} learned={c.learned_findings} />
            {c.adjusted_findings && Object.keys(report.measurement_overrides || {}).length > 0 && (
              <div className="note small">
                With clinician measurements:{" "}
                {c.adjusted_findings
                  .filter((f) => f.assessable)
                  .map((f) => `${CONDITION_NAMES[f.condition]} ${pct(f.probability)} (${f.risk_tier})`)
                  .join(" · ") || "no assessable findings"}
              </div>
            )}
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Biometry</h3>
            </div>
            <MeasurementTable items={c.measurements} showScan />
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Analysed scans</h3>
            </div>
            <div className="report-scans">
              {c.scans.map((scan) => (
                <Link key={scan.scan_id} to={`/scans/${scan.scan_id}`} className="report-scan">
                  {scan.annotated_artifact ? (
                    <AuthedImg src={`/api/scans/${scan.scan_id}/artifacts/${scan.result_id}/${scan.annotated_artifact}`} alt={scan.filename} className="report-scan-img" />
                  ) : (
                    <AuthedImg src={`/api/scans/${scan.scan_id}/thumbnail`} alt={scan.filename} className="report-scan-img" />
                  )}
                  <div>
                    <strong>
                      #{scan.scan_id} {scan.plane_display}
                      {scan.subplane_display ? ` · ${scan.subplane_display}` : ""}
                    </strong>
                    <div className="muted small">
                      {pct(scan.plane_confidence)} {scan.plane_overridden && "· clinician override"} · quality {scan.quality_score?.toFixed(0)}/100 · {scan.measurements.join(", ") || "no biometry"}
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Flags</h3>
            </div>
            <FlagList flags={c.flags} />
          </div>
          <div className="muted tiny">
            Models: {c.models.map((m) => `${m.name} v${m.version}`).join(", ")}
            <br />
            {c.disclaimer}
          </div>
        </div>
        <div className="stack sticky">
          <div className="card">
            <div className="card-head">
              <h3>Clinician review</h3>
              {!editable && report.status === "draft" && <span className="muted small">Clinician or admin role required</span>}
            </div>
            <Field label="Impression">
              <textarea rows={4} value={impression} onChange={(e) => setImpression(e.target.value)} disabled={!editable} placeholder="Overall clinical impression" />
            </Field>
            <div className="review-findings">
              {CONDITIONS.map((condition) => (
                <div key={condition} className="review-row">
                  <div className="review-label">{CONDITION_NAMES[condition]}</div>
                  <select
                    value={findings[condition]?.status ?? "not_assessed"}
                    disabled={!editable}
                    onChange={(e) => setFindings({ ...findings, [condition]: { ...findings[condition], condition, status: e.target.value as ClinicianFinding["status"] } })}
                  >
                    <option value="not_assessed">Not assessed</option>
                    <option value="ruled_out">Ruled out</option>
                    <option value="uncertain">Uncertain / follow-up</option>
                    <option value="confirmed">Confirmed</option>
                  </select>
                  <input
                    placeholder="Note"
                    value={findings[condition]?.note ?? ""}
                    disabled={!editable}
                    onChange={(e) => setFindings({ ...findings, [condition]: { ...findings[condition], condition, note: e.target.value } })}
                  />
                </div>
              ))}
            </div>
            <div className="field-label">Manual measurements (mm)</div>
            <div className="override-grid">
              {OVERRIDES.map((key) => {
                const ai = c.measurements.find((m) => m.name === key);
                return (
                  <label key={key} className="override">
                    <span>{key}</span>
                    <input type="number" step="0.1" min="0" placeholder={ai?.value_mm ? ai.value_mm.toFixed(1) : "-"} value={overrides[key] ?? ""} disabled={!editable} onChange={(e) => setOverrides({ ...overrides, [key]: e.target.value })} />
                  </label>
                );
              })}
            </div>
            <Field label="Notes">
              <textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} disabled={!editable} placeholder="Follow-up plan, rescan reasons, etc." />
            </Field>
            {editable && (
              <div className="review-actions">
                <button className="btn btn-ghost" onClick={saveDraft} disabled={busy}>
                  Save draft
                </button>
                <button className="btn btn-warn" onClick={() => decide("request_rescan")} disabled={busy}>
                  Request rescan
                </button>
                <button className="btn btn-danger-ghost" onClick={() => decide("reject")} disabled={busy}>
                  Reject
                </button>
                <button className="btn btn-primary" onClick={() => decide("approve")} disabled={busy}>
                  <Icon name="check" size={16} /> Approve &amp; sign
                </button>
              </div>
            )}
            {report.reviewed_at && (
              <div className="signed">
                <Icon name={report.status === "approved" ? "check" : "warning"} />
                <div>
                  <strong>{DECISIONS[report.review_decision ?? ""] ?? labelFor(report.review_decision)}</strong> by {report.reviewed_by?.full_name}
                  <div className="muted small">{dateTimeLabel(report.reviewed_at)}</div>
                </div>
              </div>
            )}
          </div>
          <button className="btn btn-ghost btn-block" onClick={() => navigate(`/patients/${c.patient.id}`)}>
            Back to patient
          </button>
        </div>
      </div>
    </div>
  );
}
