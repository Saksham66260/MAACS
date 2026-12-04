import math

import torch
import torch.nn as nn


def _set_dropout(module, active):
    for layer in module.modules():
        if isinstance(layer, (nn.Dropout, nn.Dropout2d, nn.AlphaDropout)):
            layer.train(active)


@torch.no_grad()
def mc_dropout_probabilities(head, features, samples=30, seed=1234):
    generator_state = torch.random.get_rng_state()
    torch.manual_seed(seed)
    try:
        _set_dropout(head, True)
        repeated = features.repeat(samples, 1)
        logits = head(repeated)
        probs = torch.softmax(logits, dim=1)
    finally:
        _set_dropout(head, False)
        torch.random.set_rng_state(generator_state)
    return probs


@torch.no_grad()
def mc_dropout_sigmoid(model_fn, samples=30, seed=1234):
    generator_state = torch.random.get_rng_state()
    torch.manual_seed(seed)
    try:
        outputs = torch.stack([torch.sigmoid(model_fn()) for _ in range(samples)], dim=0)
    finally:
        torch.random.set_rng_state(generator_state)
    return outputs


def summarize(samples_probs, deterministic_probs, std_threshold=0.18, entropy_threshold=0.65):
    mean = samples_probs.mean(dim=0)
    std = samples_probs.std(dim=0, unbiased=True) if samples_probs.shape[0] > 1 else torch.zeros_like(mean)
    num_classes = mean.shape[-1]
    eps = 1e-12
    predictive_entropy = float(-(mean * (mean + eps).log()).sum())
    expected_entropy = float(-(samples_probs * (samples_probs + eps).log()).sum(dim=1).mean())
    mutual_information = max(0.0, predictive_entropy - expected_entropy)
    normalized_entropy = predictive_entropy / math.log(num_classes) if num_classes > 1 else 0.0
    top = int(deterministic_probs.argmax())
    votes = samples_probs.argmax(dim=1)
    agreement = float((votes == top).float().mean())
    top_std = float(std[top])
    flagged = top_std > std_threshold or normalized_entropy > entropy_threshold
    return {
        "method": "mc_dropout",
        "samples": int(samples_probs.shape[0]),
        "mean_probabilities": [round(float(v), 6) for v in mean],
        "std": [round(float(v), 6) for v in std],
        "predicted_class_std": round(top_std, 6),
        "predictive_entropy": round(predictive_entropy, 6),
        "normalized_entropy": round(normalized_entropy, 6),
        "mutual_information": round(mutual_information, 6),
        "vote_agreement": round(agreement, 4),
        "flagged": bool(flagged),
        "std_threshold": std_threshold,
    }
