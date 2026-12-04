import { useState } from "react";
import { PageHeader } from "@/components/Layout";
import { ErrorBox, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useData";
import { api } from "@/services/api";
import { dateTimeLabel } from "@/services/format";

const PREFIXES = ["", "auth", "patient", "study", "scan", "report", "user"];

export function AuditPage() {
  const [prefix, setPrefix] = useState("");
  const { data, error, loading } = useAsync(() => api.audit(prefix || undefined), [prefix]);
  return (
    <div className="page">
      <PageHeader title="Audit log" subtitle="Every sign-in, data access, analysis and review decision is recorded." />
      <div className="toolbar">
        <div className="segmented">
          {PREFIXES.map((p) => (
            <button key={p} className={prefix === p ? "on" : ""} onClick={() => setPrefix(p)}>
              {p || "All"}
            </button>
          ))}
        </div>
      </div>
      {error && <ErrorBox message={error} />}
      {loading && !data && <Spinner />}
      {data && (
        <div className="card flush">
          <table className="table compact">
            <thead>
              <tr>
                <th>Time</th>
                <th>User</th>
                <th>Action</th>
                <th>Entity</th>
                <th>IP</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {data.map((entry) => (
                <tr key={entry.id}>
                  <td className="nowrap">{dateTimeLabel(entry.created_at)}</td>
                  <td className="mono small">{entry.user_email ?? "-"}</td>
                  <td>
                    <span className="code">{entry.action}</span>
                  </td>
                  <td className="mono small">{entry.entity_type ? `${entry.entity_type} #${entry.entity_id}` : "-"}</td>
                  <td className="mono small">{entry.ip_address ?? "-"}</td>
                  <td className="mono tiny details-cell">{Object.keys(entry.details || {}).length ? JSON.stringify(entry.details) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
