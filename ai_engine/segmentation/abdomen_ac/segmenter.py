from ai_engine.segmentation.ellipse_target import EllipseTargetSegmenter


class AbdomenSegmenter(EllipseTargetSegmenter):
    target = "abdomen"
    config_key = "abdomen_ac"
    fallback_mode = "edge"
    min_ratio = 0.6
