import { useState, type FormEvent } from "react";
import { Field, Modal } from "@/components/ui";
import { useToast } from "@/components/Toast";
import { api } from "@/services/api";

export function ChangePasswordModal({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (next !== confirm) {
      setError("New passwords do not match");
      return;
    }
    setBusy(true);
    try {
      await api.changePassword(current, next);
      toast("Password updated", "success");
      onClose();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title="Change password"
      onClose={onClose}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" form="pw-form" disabled={busy}>
            Update password
          </button>
        </>
      }
    >
      <form id="pw-form" className="form-grid" onSubmit={submit}>
        <Field label="Current password">
          <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} required autoComplete="current-password" />
        </Field>
        <Field label="New password" hint="At least 8 characters with upper and lower case letters and a digit.">
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} required minLength={8} autoComplete="new-password" />
        </Field>
        <Field label="Confirm new password">
          <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required autoComplete="new-password" />
        </Field>
        {error && <div className="alert alert-error">{error}</div>}
      </form>
    </Modal>
  );
}
