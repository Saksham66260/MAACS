export const PLANE_NAMES: Record<string, string> = {
  abdomen: "Abdomen",
  head: "Head",
  other: "Other",
};

export const SUBPLANE_NAMES: Record<string, string> = {
  transcerebellar: "Trans-cerebellar",
  transthalamic: "Trans-thalamic",
  transventricular: "Trans-ventricular",
};

export const CONDITION_NAMES: Record<string, string> = {
  iugr: "IUGR / growth restriction",
  microcephaly: "Microcephaly",
  hydrocephalus: "Hydrocephalus / ventriculomegaly",
  other: "Other finding",
};

export const SEVERITY_NAMES: Record<string, string> = {
  within_reference: "Within reference",
  suspected: "Suspected",
  severe: "Severe",
  mild_moderate: "Mild-moderate",
  above_reference: "Above reference",
  not_assessable: "Not assessable",
};

export function labelFor(value: string | null | undefined) {
  if (!value) return "-";
  return PLANE_NAMES[value] ?? SUBPLANE_NAMES[value] ?? CONDITION_NAMES[value] ?? value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function pct(value: number | null | undefined, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return `${(value * 100).toFixed(digits)}%`;
}

export function num(value: number | null | undefined, digits = 1, suffix = "") {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  return `${value.toFixed(digits)}${suffix}`;
}

export function gaLabel(weeks: number | null | undefined) {
  if (weeks === null || weeks === undefined) return "Not recorded";
  const days = Math.round(weeks * 7);
  return `${Math.floor(days / 7)}w ${days % 7}d`;
}

export function dateLabel(value: string | null | undefined) {
  if (!value) return "-";
  const date = new Date(value.length <= 10 ? `${value}T00:00:00` : value);
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function dateTimeLabel(value: string | null | undefined) {
  if (!value) return "-";
  return new Date(value).toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function relative(value: string | null | undefined) {
  if (!value) return "-";
  const seconds = (Date.now() - new Date(value).getTime()) / 1000;
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return dateLabel(value);
}

export function bytes(size: number) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

export function measurementValue(item: { value_mm: number | null; sd_mm: number | null; value_px: number | null }) {
  if (item.value_mm !== null && item.value_mm !== undefined) {
    return `${item.value_mm.toFixed(1)} mm${item.sd_mm ? ` ± ${item.sd_mm.toFixed(1)}` : ""}`;
  }
  if (item.value_px !== null && item.value_px !== undefined) return `${item.value_px.toFixed(0)} px`;
  return "-";
}

export function age(dob: string | null | undefined) {
  if (!dob) return null;
  const birth = new Date(`${dob}T00:00:00`);
  const now = new Date();
  let years = now.getFullYear() - birth.getFullYear();
  if (now.getMonth() < birth.getMonth() || (now.getMonth() === birth.getMonth() && now.getDate() < birth.getDate())) years -= 1;
  return years;
}

export function localToday() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}
