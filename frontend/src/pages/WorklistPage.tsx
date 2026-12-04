import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { PageHeader } from "@/components/Layout";
import { Empty, ErrorBox, Pill, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useData";
import { api } from "@/services/api";
import { dateLabel, gaLabel } from "@/services/format";

const FILTERS = [
  { value: "", label: "All" },
  { value: "open", label: "Open" },
  { value: "in_review", label: "Awaiting review" },
  { value: "rescan_requested", label: "Rescan requested" },
  { value: "reported", label: "Reported" },
];

export function WorklistPage() {
  const navigate = useNavigate();
  const [status, setStatus] = useState("");
  const { data, error, loading, reload } = useAsync(() => api.studies({ status: status || undefined }), [status]);

  return (
    <div className="page">
      <PageHeader title="Worklist" subtitle="All ultrasound studies across patients, newest first." />
      <div className="toolbar">
        <div className="segmented">
          {FILTERS.map((f) => (
            <button key={f.value} className={status === f.value ? "on" : ""} onClick={() => setStatus(f.value)}>
              {f.label}
            </button>
          ))}
        </div>
      </div>
      {error && <ErrorBox message={error} onRetry={() => reload()} />}
      {loading && !data && <Spinner label="Loading studies" />}
      {data && data.length === 0 && <Empty title="No studies" icon="worklist">Nothing matches this filter.</Empty>}
      {data && data.length > 0 && (
        <div className="card flush">
          <table className="table hover">
            <thead>
              <tr>
                <th>Study</th>
                <th>Patient</th>
                <th>Date</th>
                <th>GA</th>
                <th>Scans</th>
                <th>Status</th>
                <th>Report</th>
              </tr>
            </thead>
            <tbody>
              {data.map((study) => (
                <tr key={study.id} onClick={() => navigate(`/studies/${study.id}`)}>
                  <td className="mono">#{study.id}</td>
                  <td>
                    <span className="mono strong">{study.patient_mrn}</span>
                    {study.patient_name && <div className="muted small">{study.patient_name}</div>}
                  </td>
                  <td>{dateLabel(study.study_date)}</td>
                  <td className="mono">{gaLabel(study.gestational_age_weeks)}</td>
                  <td>{study.scan_count}</td>
                  <td>
                    <Pill value={study.status} />
                  </td>
                  <td>{study.report_status ? <Pill value={study.report_status} /> : <span className="muted">-</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
