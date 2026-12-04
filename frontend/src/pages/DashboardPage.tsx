import { Link, useNavigate } from "react-router-dom";
import { PageHeader } from "@/components/Layout";
import { AuthedImg, Empty, ErrorBox, Pill, Spinner, Stat } from "@/components/ui";
import { useAsync, useInterval } from "@/hooks/useData";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";
import { labelFor, pct, relative } from "@/services/format";

function BarList({ data, total }: { data: Record<string, number>; total: number }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return <div className="muted small">No data yet</div>;
  return (
    <div className="barlist">
      {entries.map(([key, value]) => (
        <div key={key} className="barlist-row">
          <span>{labelFor(key)}</span>
          <div className="barlist-track">
            <div className="barlist-fill" style={{ width: `${(value / Math.max(1, total)) * 100}%` }} />
          </div>
          <span className="mono">{value}</span>
        </div>
      ))}
    </div>
  );
}

export function DashboardPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { data, error, loading, reload } = useAsync(() => api.dashboard(), []);
  const active = (data?.jobs.queued ?? 0) + (data?.jobs.running ?? 0) + (data?.jobs.retrying ?? 0);
  useInterval(() => reload(true), active > 0 ? 3000 : 20000);

  return (
    <div className="page">
      <PageHeader
        title={`Welcome, ${user?.full_name?.split(" ")[0] ?? ""}`}
        subtitle="Overview of fetal ultrasound analyses, pending reviews and risk alerts."
        actions={
          <button className="btn btn-primary" onClick={() => navigate("/patients?new=1")}>
            New patient
          </button>
        }
      />
      {error && <ErrorBox message={error} onRetry={() => reload()} />}
      {loading && !data && <Spinner label="Loading dashboard" />}
      {data && (
        <>
          <div className="stats">
            <Stat label="Patients" value={data.counts.patients} hint={`${data.counts.studies} studies`} />
            <Stat label="Scans" value={data.counts.scans} hint={`${data.counts.scans_last_7_days} in the last 7 days`} />
            <Stat label="Analyses" value={data.counts.analyses} hint={data.average_analysis_seconds ? `~${data.average_analysis_seconds}s per scan` : "No timing yet"} />
            <Stat label="Pending review" value={data.reports.draft ?? 0} hint={`${data.reports.approved ?? 0} approved`} tone={(data.reports.draft ?? 0) > 0 ? "info" : undefined} />
            <Stat label="Jobs in progress" value={active} hint={data.jobs.failed ? `${data.jobs.failed} failed` : "Queue healthy"} tone={data.jobs.failed ? "warn" : undefined} />
          </div>
          <div className="grid-2">
            <div className="card">
              <div className="card-head">
                <h3>Risk alerts</h3>
                <span className="muted small">Moderate or high study-level risk</span>
              </div>
              {data.alerts.length === 0 ? (
                <Empty title="No active alerts" icon="check">
                  Studies with calibrated biometry and moderate or high risk appear here.
                </Empty>
              ) : (
                <ul className="alert-list">
                  {data.alerts.map((alert, index) => (
                    <li key={index} onClick={() => navigate(`/studies/${alert.study_id}`)}>
                      <Pill value={alert.risk_tier} label={labelFor(alert.risk_tier)} />
                      <div className="grow">
                        <strong>{alert.label}</strong>
                        <div className="muted small">
                          {alert.patient_mrn} {alert.patient_name ? `· ${alert.patient_name}` : ""} · study #{alert.study_id}
                        </div>
                      </div>
                      <span className="mono">{pct(alert.probability, 0)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="card">
              <div className="card-head">
                <h3>Classified planes</h3>
                <span className="muted small">Current analyses</span>
              </div>
              <BarList data={data.planes} total={Object.values(data.planes).reduce((a, b) => a + b, 0)} />
              <div className="divider" />
              <h4 className="muted small upper">Brain subplanes</h4>
              <BarList data={data.subplanes} total={Object.values(data.subplanes).reduce((a, b) => a + b, 0)} />
            </div>
          </div>
          <div className="card">
            <div className="card-head">
              <h3>Recent scans</h3>
              <Link to="/worklist" className="link">
                Open worklist
              </Link>
            </div>
            {data.recent_scans.length === 0 ? (
              <Empty title="No scans yet" icon="scan">
                Register a patient, create a study and upload ultrasound images to begin.
              </Empty>
            ) : (
              <div className="recent-grid">
                {data.recent_scans.map((scan) => (
                  <button key={scan.scan_id} className="recent" onClick={() => navigate(`/scans/${scan.scan_id}`)}>
                    <AuthedImg src={`/api/scans/${scan.scan_id}/thumbnail`} alt={scan.filename} className="recent-thumb" />
                    <div className="recent-meta">
                      <div className="truncate strong">{scan.plane_label ? `${labelFor(scan.plane_label)}${scan.subplane_label ? ` · ${labelFor(scan.subplane_label)}` : ""}` : scan.filename}</div>
                      <div className="muted small truncate">
                        {scan.patient_mrn} · {relative(scan.created_at)}
                      </div>
                    </div>
                    <Pill value={scan.status} />
                  </button>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
