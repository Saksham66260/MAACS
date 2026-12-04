import { useMemo, useState, type FormEvent } from "react";
import { Field, Modal } from "@/components/ui";
import { api } from "@/services/api";
import { gaLabel, localToday } from "@/services/format";
import type { Study } from "@/types";

export function StudyFormModal({ patientId, study, onClose, onSaved }: { patientId: number; study?: Study; onClose: () => void; onSaved: (study: Study) => void }) {
  const today = localToday();
  const initialWeeks = study?.gestational_age_weeks ?? null;
  const [studyDate, setStudyDate] = useState(study?.study_date ?? today);
  const [gaMode, setGaMode] = useState<"ga" | "lmp">(study?.lmp_date && !study?.gestational_age_weeks ? "lmp" : "ga");
  const [weeks, setWeeks] = useState(initialWeeks !== null ? String(Math.floor(initialWeeks)) : "");
  const [days, setDays] = useState(initialWeeks !== null ? String(Math.round((initialWeeks - Math.floor(initialWeeks)) * 7)) : "0");
  const [lmp, setLmp] = useState(study?.lmp_date ?? "");
  const [indication, setIndication] = useState(study?.indication ?? "");
  const [referring, setReferring] = useState(study?.referring_clinician ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const lmpGa = useMemo(() => {
    if (!lmp || !studyDate) return null;
    const diff = (new Date(studyDate).getTime() - new Date(lmp).getTime()) / 86400000;
    return diff > 0 ? diff / 7 : null;
  }, [lmp, studyDate]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const ga = gaMode === "ga" && weeks !== "" ? Number(weeks) + Number(days || 0) / 7 : null;
    const body: Record<string, unknown> = {
      study_date: studyDate,
      indication: indication.trim() || null,
      referring_clinician: referring.trim() || null,
    };
    if (gaMode === "ga") {
      body.gestational_age_weeks = ga === null ? null : Math.round(ga * 100) / 100;
      body.lmp_date = null;
    } else {
      body.lmp_date = lmp || null;
      body.gestational_age_weeks = lmpGa === null ? null : Math.round(lmpGa * 100) / 100;
    }
    try {
      const saved = study ? await api.updateStudy(study.id, body) : await api.createStudy({ ...body, patient_id: patientId });
      onSaved(saved);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Failed to save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title={study ? "Edit study" : "New ultrasound study"}
      onClose={onClose}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" form="study-form" disabled={busy}>
            {study ? "Save study" : "Create study"}
          </button>
        </>
      }
    >
      <form id="study-form" className="form-grid two" onSubmit={submit}>
        <Field label="Study date">
          <input type="date" value={studyDate} onChange={(e) => setStudyDate(e.target.value)} required max={today} />
        </Field>
        <Field label="Gestational age source">
          <div className="segmented">
            <button type="button" className={gaMode === "ga" ? "on" : ""} onClick={() => setGaMode("ga")}>
              Weeks + days
            </button>
            <button type="button" className={gaMode === "lmp" ? "on" : ""} onClick={() => setGaMode("lmp")}>
              From LMP
            </button>
          </div>
        </Field>
        {gaMode === "ga" ? (
          <>
            <Field label="GA weeks">
              <input type="number" min={8} max={44} value={weeks} onChange={(e) => setWeeks(e.target.value)} placeholder="e.g. 22" />
            </Field>
            <Field label="GA days">
              <input type="number" min={0} max={6} value={days} onChange={(e) => setDays(e.target.value)} />
            </Field>
          </>
        ) : (
          <>
            <Field label="Last menstrual period">
              <input type="date" value={lmp} onChange={(e) => setLmp(e.target.value)} max={studyDate} />
            </Field>
            <Field label="Calculated GA">
              <input value={lmpGa ? gaLabel(lmpGa) : "-"} readOnly />
            </Field>
          </>
        )}
        <div className="span-2">
          <Field label="Clinical indication">
            <textarea rows={2} value={indication} onChange={(e) => setIndication(e.target.value)} placeholder="e.g. Routine anomaly scan, suspected growth restriction" />
          </Field>
        </div>
        <div className="span-2">
          <Field label="Referring clinician">
            <input value={referring} onChange={(e) => setReferring(e.target.value)} />
          </Field>
        </div>
        <div className="span-2 note">Gestational age is required for INTERGROWTH-21st z-scores of HC and AC. LVW thresholds do not depend on gestational age.</div>
        {error && <div className="alert alert-error span-2">{error}</div>}
      </form>
    </Modal>
  );
}
