import { Icon } from "@/components/Icon";
import { Pill, ProbabilityBar } from "@/components/ui";
import { CONDITION_NAMES, SEVERITY_NAMES, labelFor, measurementValue, num, pct } from "@/services/format";
import type { FindingItem, Flag, MeasurementItem, PipelineData, Prediction } from "@/types";

export function PredictionCard({ title, prediction, routedLabel }: { title: string; prediction: Prediction; routedLabel?: string | null }) {
  const u = prediction.uncertainty;
  const classes = Object.keys(prediction.probabilities);
  return (
    <div className="card">
      <div className="card-head">
        <h3>{title}</h3>
        <span className="muted small mono">
          {prediction.model.arch} v{prediction.model.version}
        </span>
      </div>
      <div className="prediction-top">
        <div>
          <div className="prediction-label">{prediction.display_label}</div>
          <div className="muted small">Model confidence {pct(prediction.confidence)}</div>
        </div>
        {u?.flagged ? <Pill value="review" label="Uncertain - review" tone="warn" /> : <Pill value="ok" label="Confident" tone="ok" />}
      </div>
      {prediction.override && (
        <div className="alert alert-warn small">
          <Icon name="edit" size={15} /> Routed as <strong>{labelFor(routedLabel ?? prediction.override.label)}</strong> by clinician override (model said {labelFor(prediction.override.model_label)}).
        </div>
      )}
      <div className="probs">
        {classes.map((cls, i) => (
          <ProbabilityBar key={cls} label={labelFor(cls)} value={prediction.probabilities[cls]} std={u?.std?.[i]} highlight={cls === prediction.label} />
        ))}
      </div>
      {u && (
        <div className="metrics-grid">
          <div>
            <span className="muted small">MC Dropout std</span>
            <strong className={u.predicted_class_std > u.std_threshold ? "text-warn" : ""}>{num(u.predicted_class_std, 3)}</strong>
          </div>
          <div>
            <span className="muted small">Entropy (norm.)</span>
            <strong>{num(u.normalized_entropy, 3)}</strong>
          </div>
          <div>
            <span className="muted small">Mutual info.</span>
            <strong>{num(u.mutual_information, 4)}</strong>
          </div>
          <div>
            <span className="muted small">Vote agreement</span>
            <strong>{pct(u.vote_agreement, 0)}</strong>
          </div>
        </div>
      )}
      {prediction.joint_probability !== undefined && <div className="muted small">Joint probability P(head) × P(subplane | head) = {pct(prediction.joint_probability)}</div>}
    </div>
  );
}

export function MeasurementTable({ items, showScan }: { items: MeasurementItem[]; showScan?: boolean }) {
  if (!items.length) return <div className="muted small">No measurements for this view.</div>;
  return (
    <div className="table-wrap">
      <table className="table compact">
        <thead>
          <tr>
            <th>Measurement</th>
            <th>Value</th>
            <th>z / centile</th>
            <th>Method</th>
            <th>Quality</th>
            {showScan && <th>Scan</th>}
          </tr>
        </thead>
        <tbody>
          {items.map((item, index) => (
            <tr key={`${item.name}-${index}`}>
              <td>
                <strong>{item.name}</strong>
                <div className="muted small">{item.label}</div>
              </td>
              <td className="mono">
                {measurementValue(item)}
                {item.value_mm !== null && item.value_px !== null && item.value_px !== undefined && <div className="muted small">{item.value_px.toFixed(0)} px</div>}
              </td>
              <td className="mono">{item.z_score !== undefined && item.z_score !== null ? `${item.z_score >= 0 ? "+" : ""}${item.z_score.toFixed(2)} / ${num(item.centile, 1, "%")}` : "-"}</td>
              <td>
                <Pill value={item.method} tone={item.method === "model" ? "ok" : item.method === "manual" ? "info" : "warn"} label={item.method === "heuristic" ? "Classical" : labelFor(item.method)} />
              </td>
              <td>
                <Pill value={item.quality_tier ?? "unknown"} tone={item.quality_tier === "good" ? "ok" : item.quality_tier === "fair" ? "info" : "warn"} />
              </td>
              {showScan && <td className="mono">#{item.scan_id}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RiskGauge({ value }: { value: number | null }) {
  const pctValue = value === null ? 0 : Math.round(value * 100);
  const angle = (pctValue / 100) * 180;
  const rad = ((180 - angle) * Math.PI) / 180;
  const x = 50 + 38 * Math.cos(rad);
  const y = 50 - 38 * Math.sin(rad);
  const color = value === null ? "#94a3b8" : value >= 0.7 ? "#dc2626" : value >= 0.3 ? "#d97706" : "#16a34a";
  return (
    <svg viewBox="0 0 100 58" className="gauge" aria-hidden="true">
      <path d="M12 50 A38 38 0 0 1 88 50" fill="none" stroke="#e2e8f0" strokeWidth="9" strokeLinecap="round" />
      {value !== null && <path d={`M12 50 A38 38 0 0 1 ${x.toFixed(2)} ${y.toFixed(2)}`} fill="none" stroke={color} strokeWidth="9" strokeLinecap="round" />}
      <text x="50" y="48" textAnchor="middle" fontSize="15" fontWeight="700" fill="#0f172a">
        {value === null ? "N/A" : `${pctValue}%`}
      </text>
    </svg>
  );
}

export function FindingCards({ findings, learned }: { findings: FindingItem[]; learned?: Record<string, { probability: number; mc_std: number }> | null }) {
  return (
    <div className="finding-grid">
      {findings.map((f) => (
        <div key={f.condition} className={`finding finding-${f.assessable ? f.risk_tier : "na"}`}>
          <div className="finding-head">
            <div>
              <div className="finding-title">{CONDITION_NAMES[f.condition] ?? f.label}</div>
              <div className="muted small">Based on {f.measurement}</div>
            </div>
            <RiskGauge value={f.assessable ? f.probability : null} />
          </div>
          {f.assessable ? (
            <>
              <div className="finding-row">
                <Pill value={f.risk_tier} label={`${labelFor(f.risk_tier)} risk`} />
                <Pill value={f.severity} label={SEVERITY_NAMES[f.severity] ?? f.severity} />
              </div>
              <dl className="kv">
                <dt>Measured</dt>
                <dd className="mono">
                  {num(f.measured_mm, 1, " mm")}
                  {f.measurement_sd_mm ? ` ± ${f.measurement_sd_mm.toFixed(1)}` : ""}
                </dd>
                {f.expected_mm !== undefined && (
                  <>
                    <dt>Expected (median)</dt>
                    <dd className="mono">{num(f.expected_mm, 1, " mm")}</dd>
                  </>
                )}
                {f.z_score !== null && f.z_score !== undefined && (
                  <>
                    <dt>z-score / centile</dt>
                    <dd className="mono">
                      {f.z_score >= 0 ? "+" : ""}
                      {f.z_score.toFixed(2)} / {num(f.centile, 1, "%")}
                    </dd>
                  </>
                )}
              </dl>
              <div className="muted tiny">{f.criteria}</div>
              {learned?.[f.condition] && (
                <div className="muted tiny">
                  Fusion model: {pct(learned[f.condition].probability)} (MC std {learned[f.condition].mc_std.toFixed(2)})
                </div>
              )}
            </>
          ) : (
            <div className="muted small">{f.reason}</div>
          )}
        </div>
      ))}
    </div>
  );
}

export function FlagList({ flags }: { flags: Flag[] }) {
  if (!flags.length) return <div className="muted small">No quality or uncertainty flags.</div>;
  return (
    <ul className="flags">
      {flags.map((flag, index) => (
        <li key={`${flag.code}-${index}`} className={`flag flag-${flag.severity}`}>
          <Icon name={flag.severity === "info" ? "info" : "warning"} size={15} />
          <span>
            {flag.scan_id !== undefined && <strong>Scan #{flag.scan_id}: </strong>}
            {flag.message}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function QualityCard({ data }: { data: PipelineData }) {
  const q = data.quality;
  return (
    <div className="card">
      <div className="card-head">
        <h3>Image quality &amp; routing</h3>
        <Pill value={q.acceptable ? "ok" : "poor"} label={`${q.score.toFixed(0)}/100`} tone={q.acceptable ? "ok" : "warn"} />
      </div>
      <div className="metrics-grid">
        <div>
          <span className="muted small">Contrast</span>
          <strong>{q.contrast.toFixed(1)}</strong>
        </div>
        <div>
          <span className="muted small">Sharpness</span>
          <strong>{q.sharpness.toFixed(0)}</strong>
        </div>
        <div>
          <span className="muted small">Brightness</span>
          <strong>{q.brightness.toFixed(0)}</strong>
        </div>
        <div>
          <span className="muted small">Coverage</span>
          <strong>{pct(q.content_coverage, 0)}</strong>
        </div>
      </div>
      {q.issues.length > 0 && <div className="muted small">Issues: {q.issues.join("; ")}</div>}
      <div className="routing">
        <Icon name="play" size={14} />
        <span>{data.routing.reason}</span>
      </div>
      <div className="muted tiny">
        Pipeline v{data.pipeline_version} · preprocessing v{data.preprocessing_version} · total {num(data.timings.total, 2, " s")}
      </div>
    </div>
  );
}
