"""Configuration for the local camera preview."""

from configparser import ConfigParser, Error
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "localdata"
CAMERA_CONFIG = DATA_DIR / "vision.ini"
DETECTIONS_PER_SECOND = 2
CPU_THREADS = 2
CONFIDENCE_THRESHOLD = 0.60


def load_rtsp_url():
    config = ConfigParser(interpolation=None)
    try:
        if not config.read(CAMERA_CONFIG, encoding="utf-8"):
            raise RuntimeError("Create localdata/vision.ini with [camera] and rtsp_url.")
        url = config.get("camera", "rtsp_url", fallback="")
    except Error:
        raise RuntimeError("Invalid camera configuration in localdata/vision.ini.") from None
    if not url.startswith("rtsp://"):
        raise RuntimeError("Set an rtsp:// URL in localdata/vision.ini.")
    return url
