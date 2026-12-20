"""Preview an RTSP camera with CPU object detection."""

import argparse
from collections import deque
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from threading import Event, Thread
from time import monotonic
from urllib.request import urlopen

import cv2

from .config import CONFIDENCE_THRESHOLD, CPU_THREADS, DATA_DIR, DETECTIONS_PER_SECOND, load_rtsp_url

MODEL_URL = (
    "https://raw.githubusercontent.com/chuanqi305/MobileNet-SSD/"
    "bb17b6c3eef36d80be441ae8e5339be66e8e3b7a/"
)
LABELS = (
    "background", "aeroplane", "bicycle", "bird", "boat", "bottle", "bus",
    "car", "cat", "chair", "cow", "dining table", "dog", "horse", "motorbike",
    "person", "potted plant", "sheep", "sofa", "train", "TV/monitor",
)


def load_detector():
    model_dir = DATA_DIR / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    filenames = ("deploy.prototxt", "mobilenet_iter_73000.caffemodel")
    for filename in filenames:
        path = model_dir / filename
        if not path.is_file():
            output = NamedTemporaryFile(dir=model_dir, suffix=".part", delete=False)
            partial = Path(output.name)
            try:
                with output, urlopen(MODEL_URL + filename, timeout=30) as response:
                    copyfileobj(response, output)
                partial.replace(path)
            finally:
                partial.unlink(missing_ok=True)

    model = cv2.dnn.readNetFromCaffe(*(str(model_dir / name) for name in filenames))
    model.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    model.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
    return model


def draw_label(image, label, left, top, right, bottom):
    # Drawing into the box interior keeps the label inside even at the image edge.
    interior = image[top + 2:bottom - 1, left + 2:right - 1]
    height, width = interior.shape[:2]
    padding = 3
    if min(height, width) <= 2 * padding:
        return

    font = cv2.FONT_HERSHEY_DUPLEX
    scale = 0.65
    (text_width, text_height), baseline = cv2.getTextSize(label, font, scale, 1)
    scale *= min(1, (width - 2 * padding) / text_width,
                 (height - 2 * padding) / (text_height + baseline))
    (text_width, text_height), baseline = cv2.getTextSize(label, font, scale, 1)

    cv2.rectangle(interior, (0, 0),
                  (text_width + 2 * padding, text_height + baseline + 2 * padding),
                  (0, 0, 0), cv2.FILLED)
    cv2.putText(interior, label, (padding, padding + text_height),
                font, scale, (255, 255, 255), 1, cv2.LINE_AA)


def detect_objects(frame, model):
    if callable(model):
        return model(frame)
    # MobileNet-SSD uses a 300-by-300 input with this Caffe normalization.
    model.setInput(cv2.dnn.blobFromImage(frame, 0.007843, (300, 300), (127.5,) * 3))
    detections = model.forward()[0, 0]
    objects = []
    for _, class_id, confidence, x1, y1, x2, y2 in detections:
        if confidence >= CONFIDENCE_THRESHOLD and 0 < int(class_id) < len(LABELS):
            label = f"{LABELS[int(class_id)]} {confidence:.0%}"
            objects.append((label, x1, y1, x2, y2))
    return objects


def draw_objects(frame, objects):
    height, width = frame.shape[:2]
    preview = frame.copy()
    for label, x1, y1, x2, y2 in objects:
        left = max(0, min(int(x1 * width), width - 1))
        top = max(0, min(int(y1 * height), height - 1))
        right = max(0, min(int(x2 * width), width - 1))
        bottom = max(0, min(int(y2 * height), height - 1))
        cv2.rectangle(preview, (left, top), (right, bottom), (0, 220, 0), 2)
        draw_label(preview, label, left, top, right, bottom)
    return preview


def annotate(frame, model):
    objects = detect_objects(frame, model)
    return draw_objects(frame, objects), len(objects)


def read_latest_frames(capture, frames, finished):
    try:
        while not finished.is_set():
            ok, frame = capture.read()
            if not ok:
                return
            # Keep only the newest frame rather than queueing frames for inference.
            frames.append((monotonic(), frame))
    finally:
        finished.set()


def detect_latest_frames(model, frames, results, finished):
    interval = 1 / DETECTIONS_PER_SECOND
    last_frame = None
    try:
        while not finished.is_set():
            if frames:
                captured_at, frame = frames[-1]
                if frame is not last_frame:
                    started = monotonic()
                    results.append((captured_at, detect_objects(frame, model)))
                    last_frame = frame
                    finished.wait(max(0, interval - (monotonic() - started)))
                    continue
            finished.wait(0.02)
    finally:
        finished.set()


def show_live(capture, model):
    frames = deque(maxlen=1)
    results = deque(maxlen=1)
    finished = Event()
    reader = Thread(target=read_latest_frames, args=(capture, frames, finished))
    detector = Thread(target=detect_latest_frames, args=(model, frames, results, finished))
    window = "Robot vision - Esc or Q to quit"
    last_frame = None
    cv2.namedWindow(window)
    reader.start()
    detector.start()
    try:
        while not finished.is_set():
            if frames:
                _, frame = frames[-1]
                if frame is not last_frame:
                    captured_at, objects = results[-1] if results else (0, [])
                    # Display fresh video even while inference is working on an older frame.
                    if objects and monotonic() - captured_at <= 1:
                        frame_to_show = draw_objects(frame, objects)
                    else:
                        frame_to_show = frame
                    cv2.imshow(window, frame_to_show)
                    last_frame = frame
            if cv2.waitKey(15) in (27, ord("q")):
                return
            if cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                return
        raise RuntimeError("The camera or detector stopped.")
    finally:
        finished.set()
        reader.join()
        detector.join()
        cv2.destroyAllWindows()


def open_camera():
    capture = cv2.VideoCapture(load_rtsp_url(), cv2.CAP_FFMPEG, [
        cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
        cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000,
    ])
    if not capture.isOpened():
        capture.release()
        raise RuntimeError("Could not open the RTSP stream. Check localdata/vision.ini.")
    return capture


def read_camera(frames, stopped, messages):
    try:
        capture = open_camera()
    except (OSError, RuntimeError) as error:
        messages.put(str(error))
        stopped.set()
        return
    try:
        read_latest_frames(capture, frames, stopped)
    finally:
        capture.release()
        messages.put("Camera disconnected.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", action="store_true",
                        help="save one annotated frame to localdata/vision_snapshot.jpg")
    parser.add_argument("--trained", action="store_true", help="use your locally trained detector")
    args = parser.parse_args()

    cv2.setNumThreads(CPU_THREADS)
    if args.trained:
        from .training_model import load_trained_detector
        model = load_trained_detector()
    else:
        model = load_detector()
    capture = open_camera()
    try:
        if args.snapshot:
            ok, frame = capture.read()
            if not ok:
                raise RuntimeError("Could not read a frame from the camera.")
            output = DATA_DIR / "vision_snapshot.jpg"
            preview, box_count = annotate(frame, model)
            if not cv2.imwrite(str(output), preview):
                raise RuntimeError("Could not save localdata/vision_snapshot.jpg.")
            print(f"Saved localdata/vision_snapshot.jpg (bounding boxes: {box_count})")
        else:
            show_live(capture, model)
    finally:
        capture.release()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
