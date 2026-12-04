import torch


def measurement_map(measurements, findings):
    values = {}
    for finding in findings:
        if not finding.get("assessable"):
            continue
        if finding["condition"] == "microcephaly":
            values["hc_z"] = finding.get("z_score")
        elif finding["condition"] == "iugr":
            values["ac_z"] = finding.get("z_score")
        elif finding["condition"] == "hydrocephalus":
            values["lvw_mm"] = finding.get("measured_mm")
    return values


def pooled_embedding(features):
    if features is None:
        return None
    if isinstance(features, torch.Tensor):
        return features.detach().float().cpu()
    return torch.tensor(features, dtype=torch.float32)
