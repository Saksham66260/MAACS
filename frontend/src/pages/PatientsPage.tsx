import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { PageHeader } from "@/components/Layout";
import { Empty, ErrorBox, Spinner } from "@/components/ui";
import { PatientFormModal } from "@/features/patients/PatientFormModal";
import { useAsync } from "@/hooks/useData";
import { api } from "@/services/api";
import { age, dateLabel } from "@/services/format";

export function PatientsPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [creating, setCreating] = useState(params.get("new") === "1");
  const { data, error, loading, reload } = useAsync(() => api.patients(debounced), [debounced]);

  useEffect(() => {
    const id = window.setTimeout(() => setDebounced(query.trim()), 250);
    return () => window.clearTimeout(id);
  }, [query]);

  return (
    <div className="page">
      <PageHeader
        title="Patients"
        subtitle="Maternal records and their ultrasound studies."
        actions={
          <button className="btn btn-primary" onClick={() => setCreating(true)}>
            <Icon name="plus" size={16} /> Register patient
          </button>
        }
      />
      <div className="toolbar">
        <div className="search">
          <Icon name="search" size={16} />
          <input placeholder="Search by MRN or name" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
      </div>
      {error && <ErrorBox message={error} onRetry={() => reload()} />}
      {loading && !data && <Spinner label="Loading patients" />}
      {data && data.length === 0 && (
        <Empty title={debounced ? "No matching patients" : "No patients yet"} icon="patients">
          {debounced ? "Try a different MRN or name." : "Register the first patient to start a study."}
        </Empty>
      )}
      {data && data.length > 0 && (
        <div className="card flush">
          <table className="table hover">
            <thead>
              <tr>
                <th>MRN</th>
                <th>Name</th>
                <th>Age</th>
                <th>G / P</th>
                <th>Studies</th>
                <th>Last study</th>
              </tr>
            </thead>
            <tbody>
              {data.map((patient) => (
                <tr key={patient.id} onClick={() => navigate(`/patients/${patient.id}`)}>
                  <td className="mono strong">{patient.mrn}</td>
                  <td>{patient.full_name || <span className="muted">De-identified</span>}</td>
                  <td>{age(patient.date_of_birth) ?? "-"}</td>
                  <td>
                    {patient.gravida ?? "-"} / {patient.para ?? "-"}
                  </td>
                  <td>{patient.study_count}</td>
                  <td>{dateLabel(patient.last_study_date)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {creating && (
        <PatientFormModal
          onClose={() => {
            setCreating(false);
            if (params.get("new")) setParams({});
          }}
          onSaved={(patient) => {
            setCreating(false);
            navigate(`/patients/${patient.id}`);
          }}
        />
      )}
    </div>
  );
}
