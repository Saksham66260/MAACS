import { useRef, useState, type DragEvent } from "react";
import { Icon } from "@/components/Icon";
import { useToast } from "@/components/Toast";
import { api } from "@/services/api";
import { bytes } from "@/services/format";

const ACCEPT = ".png,.jpg,.jpeg,.bmp,.tif,.tiff,.dcm,.dicom,image/png,image/jpeg,application/dicom";

export function UploadPanel({ studyId, onUploaded }: { studyId: number; onUploaded: () => void }) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [spacing, setSpacing] = useState("");
  const [autoAnalyze, setAutoAnalyze] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<{ filename: string; error: string }[]>([]);

  function add(list: FileList | null) {
    if (!list) return;
    const incoming = Array.from(list);
    setFiles((current) => {
      const names = new Set(current.map((f) => `${f.name}:${f.size}`));
      return [...current, ...incoming.filter((f) => !names.has(`${f.name}:${f.size}`))].slice(0, 50);
    });
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    add(event.dataTransfer.files);
  }

  async function upload() {
    if (!files.length) return;
    const value = spacing.trim() === "" ? null : Number(spacing);
    if (value !== null && (!Number.isFinite(value) || value <= 0 || value >= 5)) {
      toast("Pixel spacing must be a positive number below 5 mm/pixel", "error");
      return;
    }
    setBusy(true);
    setErrors([]);
    try {
      const response = await api.upload(studyId, files, value, autoAnalyze);
      const failed = response.results.filter((r) => r.error).map((r) => ({ filename: r.filename, error: r.error as string }));
      setErrors(failed);
      if (response.uploaded) toast(`${response.uploaded} scan(s) uploaded${autoAnalyze ? " and queued for analysis" : ""}`, "success");
      if (failed.length) toast(`${failed.length} file(s) rejected`, "error");
      setFiles([]);
      onUploaded();
    } catch (exc) {
      toast(exc instanceof Error ? exc.message : "Upload failed", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card upload-card">
      <div className="card-head">
        <h3>
          <Icon name="upload" /> Upload ultrasound images
        </h3>
        <span className="muted small">PNG, JPEG, BMP, TIFF or DICOM · up to 50 files</span>
      </div>
      <div
        className={`dropzone ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => input.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
      >
        <Icon name="scan" size={30} />
        <div>
          <strong>Drop scans here</strong> or click to browse
        </div>
        <div className="muted small">DICOM pixel spacing is read automatically when present.</div>
        <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(e) => add(e.target.files)} />
      </div>
      {files.length > 0 && (
        <ul className="file-list">
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`}>
              <span className="truncate">{file.name}</span>
              <span className="muted small">{bytes(file.size)}</span>
              <button className="icon-btn" onClick={() => setFiles(files.filter((_, i) => i !== index))} aria-label="Remove">
                <Icon name="close" size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="upload-options">
        <label className="field compact">
          <span className="field-label">Pixel spacing (mm/pixel)</span>
          <input type="number" step="0.0001" min="0" placeholder="Optional, e.g. 0.12" value={spacing} onChange={(e) => setSpacing(e.target.value)} />
        </label>
        <label className="check">
          <input type="checkbox" checked={autoAnalyze} onChange={(e) => setAutoAnalyze(e.target.checked)} />
          Analyse automatically
        </label>
        <button className="btn btn-primary" onClick={upload} disabled={busy || !files.length}>
          {busy ? "Uploading..." : `Upload ${files.length || ""}`}
        </button>
      </div>
      {errors.length > 0 && (
        <div className="alert alert-error">
          <div>
            {errors.map((e) => (
              <div key={e.filename}>
                <strong>{e.filename}:</strong> {e.error}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
