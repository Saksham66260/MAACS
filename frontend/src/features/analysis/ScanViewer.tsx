import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type WheelEvent } from "react";
import { Icon } from "@/components/Icon";
import { useAuthedImage } from "@/hooks/useData";

export interface ViewerLayer {
  key: string;
  label: string;
  url: string;
  kind: string;
}

type Tool = "pan" | "measure" | "calibrate";
type Point = { x: number; y: number };
interface Line {
  a: Point;
  b: Point;
}

function LayerImage({ url, opacity }: { url: string; opacity: number }) {
  const { url: src } = useAuthedImage(url);
  if (!src) return null;
  return <img className="viewer-layer" src={src} alt="" style={{ opacity }} draggable={false} />;
}

export function ScanViewer({
  baseUrl,
  width,
  height,
  layers,
  spacing,
  onCalibrate,
}: {
  baseUrl: string;
  width: number;
  height: number;
  layers: ViewerLayer[];
  spacing: number | null;
  onCalibrate?: (spacing: number) => void;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLDivElement>(null);
  const { url: baseSrc } = useAuthedImage(baseUrl);
  const [view, setView] = useState({ scale: 1, x: 0, y: 0 });
  const [tool, setTool] = useState<Tool>("pan");
  const [visible, setVisible] = useState<Record<string, boolean>>({});
  const [opacity, setOpacity] = useState(0.85);
  const [contrast, setContrast] = useState(100);
  const [brightness, setBrightness] = useState(100);
  const [lines, setLines] = useState<Line[]>([]);
  const [pending, setPending] = useState<Point | null>(null);
  const [hover, setHover] = useState<Point | null>(null);
  const [calLine, setCalLine] = useState<Line | null>(null);
  const [calMm, setCalMm] = useState("10");
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);

  useEffect(() => {
    setVisible((current) => {
      const next: Record<string, boolean> = {};
      layers.forEach((layer) => {
        next[layer.key] = current[layer.key] ?? (layer.kind === "segmentation");
      });
      return next;
    });
  }, [layers]);

  const fit = useCallback(() => {
    const element = stage.current;
    if (!element || !width || !height) return;
    const scale = Math.min(element.clientWidth / width, element.clientHeight / height) * 0.98;
    setView({ scale, x: (element.clientWidth - width * scale) / 2, y: (element.clientHeight - height * scale) / 2 });
  }, [width, height]);

  useLayoutEffect(() => {
    fit();
    const observer = new ResizeObserver(() => fit());
    if (stage.current) observer.observe(stage.current);
    return () => observer.disconnect();
  }, [fit]);

  function toImage(clientX: number, clientY: number): Point {
    const rect = canvas.current!.getBoundingClientRect();
    return { x: ((clientX - rect.left) / rect.width) * width, y: ((clientY - rect.top) / rect.height) * height };
  }

  function zoomAt(factor: number, cx?: number, cy?: number) {
    const element = stage.current;
    if (!element) return;
    const rect = element.getBoundingClientRect();
    const px = cx !== undefined ? cx - rect.left : element.clientWidth / 2;
    const py = cy !== undefined ? cy - rect.top : element.clientHeight / 2;
    setView((v) => {
      const scale = Math.min(20, Math.max(0.05, v.scale * factor));
      const ratio = scale / v.scale;
      return { scale, x: px - (px - v.x) * ratio, y: py - (py - v.y) * ratio };
    });
  }

  function onWheel(event: WheelEvent) {
    zoomAt(event.deltaY < 0 ? 1.12 : 1 / 1.12, event.clientX, event.clientY);
  }

  function onPointerDown(event: ReactPointerEvent) {
    if (tool === "pan" || event.button === 1) {
      drag.current = { x: event.clientX, y: event.clientY, vx: view.x, vy: view.y };
      (event.target as Element).setPointerCapture?.(event.pointerId);
      return;
    }
    const point = toImage(event.clientX, event.clientY);
    if (!pending) {
      setPending(point);
      return;
    }
    const line = { a: pending, b: point };
    setPending(null);
    if (tool === "measure") setLines((current) => [...current, line]);
    else setCalLine(line);
  }

  function onPointerMove(event: ReactPointerEvent) {
    if (drag.current) {
      const d = drag.current;
      setView((v) => ({ ...v, x: d.vx + event.clientX - d.x, y: d.vy + event.clientY - d.y }));
      return;
    }
    if (pending) setHover(toImage(event.clientX, event.clientY));
  }

  function onPointerUp() {
    drag.current = null;
  }

  const length = (line: Line) => Math.hypot(line.b.x - line.a.x, line.b.y - line.a.y);
  const format = (line: Line) => (spacing ? `${(length(line) * spacing).toFixed(1)} mm` : `${length(line).toFixed(0)} px`);
  const stroke = Math.max(1.5, 2 / view.scale);
  const fontSize = Math.max(10, 13 / view.scale);

  function applyCalibration() {
    if (!calLine || !onCalibrate) return;
    const mm = Number(calMm);
    const px = length(calLine);
    if (!(mm > 0) || px < 5) return;
    onCalibrate(mm / px);
    setCalLine(null);
    setTool("pan");
  }

  const segLayers = layers.filter((l) => l.kind === "segmentation");
  const camLayers = layers.filter((l) => l.kind === "gradcam");
  const annotated = layers.filter((l) => l.kind === "annotated");

  return (
    <div className="viewer">
      <div className="viewer-toolbar">
        <div className="tool-group">
          <button className={`tool ${tool === "pan" ? "on" : ""}`} onClick={() => { setTool("pan"); setPending(null); }} title="Pan and zoom">
            <Icon name="fit" size={16} /> Pan
          </button>
          <button className={`tool ${tool === "measure" ? "on" : ""}`} onClick={() => { setTool("measure"); setPending(null); }} title="Measure a distance">
            <Icon name="ruler" size={16} /> Measure
          </button>
          {onCalibrate && (
            <button className={`tool ${tool === "calibrate" ? "on" : ""}`} onClick={() => { setTool("calibrate"); setPending(null); setCalLine(null); }} title="Calibrate pixel spacing from the on-screen depth scale">
              <Icon name="target" size={16} /> Calibrate
            </button>
          )}
        </div>
        <div className="tool-group">
          <button className="tool" onClick={() => zoomAt(1.25)} title="Zoom in">
            <Icon name="zoomin" size={16} />
          </button>
          <button className="tool" onClick={() => zoomAt(0.8)} title="Zoom out">
            <Icon name="zoomout" size={16} />
          </button>
          <button className="tool" onClick={fit} title="Fit to view">
            <Icon name="fit" size={16} />
          </button>
          {lines.length > 0 && (
            <button className="tool" onClick={() => setLines([])} title="Clear measurements">
              <Icon name="trash" size={16} />
            </button>
          )}
        </div>
      </div>
      <div
        ref={stage}
        className={`viewer-stage tool-${tool}`}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={onPointerUp}
        onDoubleClick={fit}
      >
        <div
          ref={canvas}
          className="viewer-canvas"
          style={{ width, height, transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }}
        >
          {baseSrc && <img className="viewer-base" src={baseSrc} alt="Ultrasound scan" draggable={false} style={{ filter: `contrast(${contrast}%) brightness(${brightness}%)` }} />}
          {layers.map((layer) => (visible[layer.key] ? <LayerImage key={layer.key} url={layer.url} opacity={layer.kind === "annotated" ? 1 : opacity} /> : null))}
          <svg className="viewer-svg" viewBox={`0 0 ${width} ${height}`} width={width} height={height}>
            {lines.map((line, i) => (
              <g key={i}>
                <line x1={line.a.x} y1={line.a.y} x2={line.b.x} y2={line.b.y} stroke="#fbbf24" strokeWidth={stroke} />
                <circle cx={line.a.x} cy={line.a.y} r={stroke * 2} fill="#fbbf24" />
                <circle cx={line.b.x} cy={line.b.y} r={stroke * 2} fill="#fbbf24" />
                <text x={(line.a.x + line.b.x) / 2 + 6 / view.scale} y={(line.a.y + line.b.y) / 2 - 6 / view.scale} fill="#fde68a" fontSize={fontSize} paintOrder="stroke" stroke="#000" strokeWidth={3 / view.scale}>
                  {format(line)}
                </text>
              </g>
            ))}
            {calLine && <line x1={calLine.a.x} y1={calLine.a.y} x2={calLine.b.x} y2={calLine.b.y} stroke="#38bdf8" strokeWidth={stroke} strokeDasharray={`${6 / view.scale}`} />}
            {pending && hover && <line x1={pending.x} y1={pending.y} x2={hover.x} y2={hover.y} stroke={tool === "calibrate" ? "#38bdf8" : "#fbbf24"} strokeWidth={stroke} strokeDasharray={`${4 / view.scale}`} />}
            {pending && <circle cx={pending.x} cy={pending.y} r={stroke * 2.2} fill={tool === "calibrate" ? "#38bdf8" : "#fbbf24"} />}
          </svg>
        </div>
        {tool !== "pan" && !calLine && <div className="viewer-hint">{pending ? "Click the second point" : tool === "measure" ? "Click two points to measure" : "Click both ends of a known distance on the depth scale"}</div>}
        {calLine && (
          <div className="viewer-cal" onPointerDown={(e) => e.stopPropagation()}>
            <span>Line = {length(calLine).toFixed(1)} px. Known distance:</span>
            <input type="number" min="0.1" step="0.1" value={calMm} onChange={(e) => setCalMm(e.target.value)} />
            <span>mm</span>
            <button className="btn btn-primary btn-sm" onClick={applyCalibration}>
              Apply
            </button>
            <button className="btn btn-ghost btn-sm" onClick={() => setCalLine(null)}>
              Cancel
            </button>
          </div>
        )}
      </div>
      <div className="viewer-controls">
        {segLayers.length + camLayers.length + annotated.length > 0 && (
          <div className="layer-toggles">
            <Icon name="layers" size={16} />
            {[...segLayers, ...camLayers, ...annotated].map((layer) => (
              <label key={layer.key} className={`chip ${visible[layer.key] ? "on" : ""} chip-${layer.kind}`}>
                <input type="checkbox" checked={!!visible[layer.key]} onChange={(e) => setVisible({ ...visible, [layer.key]: e.target.checked })} />
                {layer.label}
              </label>
            ))}
          </div>
        )}
        <div className="sliders">
          <label>
            Overlay <input type="range" min={0.1} max={1} step={0.05} value={opacity} onChange={(e) => setOpacity(Number(e.target.value))} />
          </label>
          <label>
            Contrast <input type="range" min={50} max={200} value={contrast} onChange={(e) => setContrast(Number(e.target.value))} />
          </label>
          <label>
            Brightness <input type="range" min={50} max={200} value={brightness} onChange={(e) => setBrightness(Number(e.target.value))} />
          </label>
          <span className="muted small mono">{spacing ? `${spacing.toFixed(4)} mm/px` : "uncalibrated"} · {Math.round(view.scale * 100)}%</span>
        </div>
      </div>
    </div>
  );
}
