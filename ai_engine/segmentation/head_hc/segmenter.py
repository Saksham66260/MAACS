from ai_engine.segmentation.ellipse_target import EllipseTargetSegmenter


class HeadSegmenter(EllipseTargetSegmenter):
    target = "head"
    config_key = "head_hc"
    fallback_mode = "ridge"
    min_ratio = 0.55
