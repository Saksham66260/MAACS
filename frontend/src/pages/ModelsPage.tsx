import { useRef, useState } from "react";
import { Icon } from "@/components/Icon";
import { PageHeader } from "@/components/Layout";
import { useToast } from "@/components/Toast";
import { ErrorBox, Pill, Spinner } from "@/components/ui";
import { useAuth } from "@/hooks/useAuth";
import { useAsync } from "@/hooks/useData";
import { api } from "@/services/api";
import type { ModelInfo } from "@/types";

const MODE_LABEL: Record<string, string> = {
  deep_learning: "Active · deep learning",
  classical: "Active · classical method",
  clinical_rule_engine: "Active · rule engine",
  unavailable: "Weights required",
};

const TRAIN_COMMAND: Record<string, string> = {
  plane_classifier: "python scripts/train_classifier.py --task plane_classifier --data data/plane",
  brain_subplane: "python scripts/train_classifier.py --task brain_subplane --data data/brain_subplane",
  head_hc: "python scripts/train_segmentation.py --task head_hc --hc18 HC18/training_set",
  ventricular_lvw: "python scripts/train_segmentation.py --task ventricular_lvw --images ... --masks ...",
  abdomen_ac: "python scripts/train_segmentation.py --task abdomen_ac --images ... --masks ...",
  abnormality_fusion: "python scripts/train_abnormality.py --csv labels.csv",
};

function ModelCard({ model, admin, onChanged }: { model: ModelInfo; admin: boolean; onChanged: () => void }) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const upgradeSlot = !!model.fallback || model.mode === "clinical_rule_engine";

  async function upload(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    try {
      const result = await api.uploadWeights(model.slot, file);
      toast(`${model.title}: loaded ${result.detected.arch ?? "model"}. New analyses use it immediately.`, "success");
      onChanged();
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Upload failed", "error");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  async function remove() {
    if (!window.confirm(`Remove the installed weights for ${model.title}? MAACS will switch back to the built-in method.`)) return;
    try {
      await api.removeWeights(model.slot);
      toast("Weights removed", "success");
      onChanged();
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Failed", "error");
    }
  }

  return (
    <div className="card model-card">
      <div className="card-head">
        <h3>{model.title}</h3>
        <Pill value={model.mode} label={MODE_LABEL[model.mode] ?? model.mode} tone={model.mode === "unavailable" ? "danger" : "ok"} />
      </div>
      <p className="muted small">{model.task}</p>
      <dl className="kv">
        <dt>Architecture</dt>
        <dd className="mono">{model.arch}</dd>
        <dt>Version</dt>
        <dd className="mono">{model.version}</dd>
        <dt>Weights slot</dt>
        <dd className="mono">{model.path}</dd>
        <dt>{upgradeSlot ? "AI upgrade installed" : "Weights installed"}</dt>
        <dd>{model.available ? "Yes" : upgradeSlot ? "Not yet" : "No"}</dd>
        <dt>Loaded in memory</dt>
        <dd>{model.loaded ? "Yes" : "On demand"}</dd>
        {model.fallback && (
          <>
            <dt>Classical method</dt>
            <dd className="mono">{model.fallback}</dd>
          </>
        )}
        {model.classes && (
          <>
            <dt>Classes</dt>
            <dd>{model.classes.join(", ")}</dd>
          </>
        )}
      </dl>
      <div className="code-line mono tiny">{TRAIN_COMMAND[model.slot]}</div>
      {admin && (
        <div className="row-actions">
          {model.available && model.slot !== "plane_classifier" && (
            <button className="btn btn-danger-ghost btn-sm" onClick={remove} disabled={busy}>
              Remove
            </button>
          )}
          <button className="btn btn-primary btn-sm" onClick={() => input.current?.click()} disabled={busy}>
            <Icon name="upload" size={14} /> {busy ? "Validating..." : model.available ? "Replace weights" : "Install weights"}
          </button>
          <input ref={input} type="file" accept=".pth,.pt,.ckpt,.bin" hidden onChange={(e) => upload(e.target.files?.[0])} />
        </div>
      )}
    </div>
  );
}

export function ModelsPage() {
  const { hasRole } = useAuth();
  const { data, error, loading, reload } = useAsync(() => api.models(), []);
  return (
    <div className="page">
      <PageHeader
        title="AI models"
        subtitle={data ? `Pipeline v${data.pipeline_version} · preprocessing v${data.preprocessing_version} · task backend: ${data.task_backend}` : "Model registry"}
      />
      {error && <ErrorBox message={error} />}
      {loading && !data && <Spinner />}
      {data && (
        <>
          <div className="model-grid">
            {data.models.map((m) => (
              <ModelCard key={m.slot} model={m} admin={hasRole("admin")} onChanged={() => reload(true)} />
            ))}
          </div>
          <div className="note small">
            Every slot accepts a PyTorch checkpoint: a plain <span className="mono">state_dict</span>, a dict with <span className="mono">state_dict</span> / <span className="mono">model_state_dict</span>, or a whole saved model. Architecture, encoder, input channels and class count are detected automatically. Install a file here or copy it to the slot path; new analyses pick it up without a restart.
          </div>
        </>
      )}
    </div>
  );
}
