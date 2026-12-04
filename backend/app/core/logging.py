import logging
import sys


def configure_logging(level="INFO"):
    root = logging.getLogger()
    if any(getattr(h, "_maacs", False) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    handler._maacs = True
    root.addHandler(handler)
    root.setLevel(level)
    logging.getLogger("multipart").setLevel(logging.WARNING)
