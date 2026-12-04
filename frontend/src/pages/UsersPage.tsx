import { useState, type FormEvent } from "react";
import { Icon } from "@/components/Icon";
import { PageHeader } from "@/components/Layout";
import { useToast } from "@/components/Toast";
import { ErrorBox, Field, Modal, Pill, Spinner } from "@/components/ui";
import { useAuth } from "@/hooks/useAuth";
import { useAsync } from "@/hooks/useData";
import { api } from "@/services/api";
import { relative } from "@/services/format";
import type { User } from "@/types";

function UserModal({ user, onClose, onSaved }: { user?: User; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [email, setEmail] = useState(user?.email ?? "");
  const [name, setName] = useState(user?.full_name ?? "");
  const [role, setRole] = useState<string>(user?.role ?? "sonographer");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      if (user) await api.updateUser(user.id, { full_name: name, role, ...(password ? { password } : {}) });
      else await api.createUser({ email, full_name: name, role, password });
      toast(user ? "User updated" : "User created", "success");
      onSaved();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Failed");
    }
  }

  return (
    <Modal
      title={user ? `Edit ${user.full_name}` : "Create user"}
      onClose={onClose}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" form="user-form">
            Save
          </button>
        </>
      }
    >
      <form id="user-form" className="form-grid" onSubmit={submit}>
        <Field label="Email">
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required disabled={!!user} />
        </Field>
        <Field label="Full name">
          <input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} />
        </Field>
        <Field label="Role" hint="Clinicians can review and approve reports. Sonographers upload and analyse scans.">
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="sonographer">Sonographer</option>
            <option value="clinician">Clinician</option>
            <option value="admin">Administrator</option>
          </select>
        </Field>
        <Field label={user ? "New password (optional)" : "Password"} hint="At least 8 characters with upper and lower case letters and a digit.">
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required={!user} minLength={8} autoComplete="new-password" />
        </Field>
        {error && <div className="alert alert-error">{error}</div>}
      </form>
    </Modal>
  );
}

export function UsersPage() {
  const toast = useToast();
  const { user: me } = useAuth();
  const { data, error, loading, reload } = useAsync(() => api.users(), []);
  const [editing, setEditing] = useState<User | null | undefined>(undefined);

  async function toggle(user: User) {
    try {
      await api.updateUser(user.id, { is_active: !user.is_active });
      toast(user.is_active ? "User deactivated" : "User activated", "success");
      reload(true);
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Failed", "error");
    }
  }

  return (
    <div className="page">
      <PageHeader
        title="Users"
        subtitle="Role-based access for administrators, clinicians and sonographers."
        actions={
          <button className="btn btn-primary" onClick={() => setEditing(null)}>
            <Icon name="plus" size={16} /> Create user
          </button>
        }
      />
      {error && <ErrorBox message={error} />}
      {loading && !data && <Spinner />}
      {data && (
        <div className="card flush">
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Last sign-in</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.map((user) => (
                <tr key={user.id}>
                  <td className="strong">{user.full_name}</td>
                  <td className="mono">{user.email}</td>
                  <td>
                    <Pill value={user.role} tone={user.role === "admin" ? "danger" : user.role === "clinician" ? "info" : "neutral"} />
                  </td>
                  <td>
                    <Pill value={user.is_active ? "active" : "disabled"} tone={user.is_active ? "ok" : "neutral"} />
                  </td>
                  <td>{relative(user.last_login_at)}</td>
                  <td className="row-actions">
                    <button className="btn btn-ghost btn-sm" onClick={() => setEditing(user)}>
                      Edit
                    </button>
                    {user.id !== me?.id && (
                      <button className="btn btn-ghost btn-sm" onClick={() => toggle(user)}>
                        {user.is_active ? "Deactivate" : "Activate"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editing !== undefined && (
        <UserModal
          user={editing ?? undefined}
          onClose={() => setEditing(undefined)}
          onSaved={() => {
            setEditing(undefined);
            reload(true);
          }}
        />
      )}
    </div>
  );
}
