import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { PageHeader } from "@/components/Layout";
import { useToast } from "@/components/Toast";
import { Empty, ErrorBox, Pill, Spinner } from "@/components/ui";
import { PatientFormModal } from "@/features/patients/PatientFormModal";
import { StudyFormModal } from "@/features/patients/StudyFormModal";
import { useAuth } from "@/hooks/useAuth";
import { useAsync } from "@/hooks/useData";
import { api } from "@/services/api";
import { age, dateLabel, gaLabel } from "@/services/format";

export function PatientDetailPage() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const toast = useToast();
  const { hasRole } = useAuth();
  const patient = useAsync(() => api.patient(id), [id]);
  const studies = useAsync(() => api.studies({ patient_id: id }), [id]);
  const [editing, setEditing] = useState(false);
  const [newStudy, setNewStudy] = useState(false);

  async function remove() {
    if (!patient.data) return;
    if (!window.confirm(`Delete patient ${patient.data.mrn} and all studies, scans and reports? This cannot be undone.`)) return;
    try {
      await api.deletePatient(id);
      toast("Patient deleted", "success");
      navigate("/patients");
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Delete failed", "error");
    }
  }

  if (patient.error) return <div className="page"><ErrorBox message={patient.error} /></div>;
  if (!patient.data) return <div className="page"><Spinner label="Loading patient" /></div>;
  const p = patient.data;

  return (
    <div className="page">
      <PageHeader
        back={{ to: "/patients", label: "Patients" }}
        title={p.full_name || p.mrn}
        subtitle={
          <span className="mono">
            MRN {p.mrn}
            {p.date_of_birth ? ` · ${age(p.date_of_birth)} years` : ""}
            {p.blood_group ? ` · ${p.blood_group}` : ""}
          </span>
        }
        actions={
          <>
            <button className="btn btn-ghost" onClick={() => setEditing(true)}>
              <Icon name="edit" size={16} /> Edit
            </button>
            {hasRole("admin") && (
              <button className="btn btn-danger-ghost" onClick={remove}>
                <Icon name="trash" size={16} /> Delete
              </button>
            )}
            <button className="btn btn-primary" onClick={() => setNewStudy(true)}>
              <Icon name="plus" size={16} /> New study
            </button>
          </>
        }
      />
      <div className="grid-side">
        <div className="card">
          <div className="card-head">
            <h3>Patient details</h3>
          </div>
          <dl className="kv">
            <dt>Date of birth</dt>
            <dd>{dateLabel(p.date_of_birth)}</dd>
            <dt>Gravida / Para</dt>
            <dd>
              G{p.gravida ?? "-"} P{p.para ?? "-"}
            </dd>
            <dt>Blood group</dt>
            <dd>{p.blood_group || "-"}</dd>
            <dt>Registered</dt>
            <dd>{dateLabel(p.created_at)}</dd>
          </dl>
          {p.notes && <p className="notes">{p.notes}</p>}
        </div>
        <div className="card flush">
          <div className="card-head padded">
            <h3>Ultrasound studies</h3>
            <span className="muted small">{studies.data?.length ?? 0} total</span>
          </div>
          {studies.loading && !studies.data && <Spinner />}
          {studies.data && studies.data.length === 0 && (
            <Empty title="No studies yet" icon="scan">
              Create a study with the gestational age, then upload scans.
            </Empty>
          )}
          {studies.data && studies.data.length > 0 && (
            <table className="table hover">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>GA</th>
                  <th>Indication</th>
                  <th>Scans</th>
                  <th>Status</th>
                  <th>Report</th>
                </tr>
              </thead>
              <tbody>
                {studies.data.map((study) => (
                  <tr key={study.id} onClick={() => navigate(`/studies/${study.id}`)}>
                    <td>{dateLabel(study.study_date)}</td>
                    <td className="mono">{gaLabel(study.gestational_age_weeks)}</td>
                    <td className="truncate-cell">{study.indication || "-"}</td>
                    <td>{study.scan_count}</td>
                    <td>
                      <Pill value={study.status} />
                    </td>
                    <td>{study.report_status ? <Pill value={study.report_status} /> : <span className="muted">-</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
      {editing && (
        <PatientFormModal
          patient={p}
          onClose={() => setEditing(false)}
          onSaved={(saved) => {
            setEditing(false);
            patient.setData(saved);
            toast("Patient updated", "success");
          }}
        />
      )}
      {newStudy && (
        <StudyFormModal
          patientId={id}
          onClose={() => setNewStudy(false)}
          onSaved={(study) => {
            setNewStudy(false);
            navigate(`/studies/${study.id}`);
          }}
        />
      )}
    </div>
  );
}
