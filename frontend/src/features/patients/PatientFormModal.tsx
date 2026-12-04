import { useState, type FormEvent } from "react";
import { Field, Modal } from "@/components/ui";
import { api } from "@/services/api";
import { localToday } from "@/services/format";
import type { Patient } from "@/types";

export function PatientFormModal({ patient, onClose, onSaved }: { patient?: Patient; onClose: () => void; onSaved: (patient: Patient) => void }) {
  const [form, setForm] = useState({
    mrn: patient?.mrn ?? "",
    full_name: patient?.full_name ?? "",
    date_of_birth: patient?.date_of_birth ?? "",
    blood_group: patient?.blood_group ?? "",
    gravida: patient?.gravida?.toString() ?? "",
    para: patient?.para?.toString() ?? "",
    notes: patient?.notes ?? "",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) => setForm({ ...form, [key]: event.target.value });

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const body = {
      mrn: form.mrn.trim(),
      full_name: form.full_name.trim() || null,
      date_of_birth: form.date_of_birth || null,
      blood_group: form.blood_group || null,
      gravida: form.gravida === "" ? null : Number(form.gravida),
      para: form.para === "" ? null : Number(form.para),
      notes: form.notes.trim() || null,
    };
    try {
      const saved = patient ? await api.updatePatient(patient.id, body as Partial<Patient>) : await api.createPatient(body as Partial<Patient>);
      onSaved(saved);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Failed to save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title={patient ? "Edit patient" : "Register patient"}
      onClose={onClose}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" form="patient-form" disabled={busy}>
            {patient ? "Save changes" : "Register patient"}
          </button>
        </>
      }
    >
      <form id="patient-form" className="form-grid two" onSubmit={submit}>
        <Field label="MRN / hospital ID *">
          <input value={form.mrn} onChange={set("mrn")} required maxLength={64} autoFocus />
        </Field>
        <Field label="Full name" hint="Optional. Leave empty to keep the record de-identified.">
          <input value={form.full_name} onChange={set("full_name")} maxLength={200} />
        </Field>
        <Field label="Date of birth">
          <input type="date" value={form.date_of_birth} onChange={set("date_of_birth")} max={localToday()} />
        </Field>
        <Field label="Blood group">
          <select value={form.blood_group} onChange={set("blood_group")}>
            <option value="">Unknown</option>
            {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        </Field>
        <Field label="Gravida">
          <input type="number" min={0} max={30} value={form.gravida} onChange={set("gravida")} />
        </Field>
        <Field label="Para">
          <input type="number" min={0} max={30} value={form.para} onChange={set("para")} />
        </Field>
        <div className="span-2">
          <Field label="Clinical notes">
            <textarea rows={3} value={form.notes} onChange={set("notes")} maxLength={5000} />
          </Field>
        </div>
        {error && <div className="alert alert-error span-2">{error}</div>}
      </form>
    </Modal>
  );
}
