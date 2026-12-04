import numpy as np


def classification_report(truth, predicted, classes):
    n = len(classes)
    confusion = np.zeros((n, n), dtype=int)
    for t, p in zip(truth, predicted):
        confusion[t, p] += 1
    total = int(confusion.sum())
    per_class = {}
    f1s, precisions, recalls, supports = [], [], [], []
    for i, name in enumerate(classes):
        tp = confusion[i, i]
        fp = confusion[:, i].sum() - tp
        fn = confusion[i, :].sum() - tp
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        support = int(confusion[i, :].sum())
        per_class[name] = {"precision": round(float(precision), 4), "recall": round(float(recall), 4), "f1_score": round(float(f1), 4), "support": support}
        f1s.append(f1)
        precisions.append(precision)
        recalls.append(recall)
        supports.append(support)
    return {
        "num_samples": total,
        "accuracy": round(float(np.trace(confusion) / total), 4) if total else 0.0,
        "macro_precision": round(float(np.mean(precisions)), 4),
        "macro_recall": round(float(np.mean(recalls)), 4),
        "macro_f1": round(float(np.mean(f1s)), 4),
        "weighted_f1": round(float(np.average(f1s, weights=supports)), 4) if total else 0.0,
        "per_class": per_class,
        "confusion_matrix": confusion.tolist(),
        "classes": list(classes),
    }


def dice_iou(prediction, target, eps=1e-6):
    prediction = prediction.astype(bool)
    target = target.astype(bool)
    intersection = np.logical_and(prediction, target).sum()
    union = np.logical_or(prediction, target).sum()
    dice = (2 * intersection + eps) / (prediction.sum() + target.sum() + eps)
    iou = (intersection + eps) / (union + eps)
    return float(dice), float(iou)
