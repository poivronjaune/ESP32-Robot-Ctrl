"""Learn a custom floor from locally painted examples."""

from tempfile import NamedTemporaryFile
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np

from .config import DATA_DIR
from .training_data import lock_model

FLOOR_DIR = DATA_DIR / "floor"
EXAMPLES = FLOOR_DIR / "examples"
MODEL_PATH = FLOOR_DIR / "floor_model.xml"
UNKNOWN, FLOOR, OTHER = 0, 1, 2
PATCH_WIDTH, PATCH_HEIGHT = 160, 90
MIN_SAMPLES = 25
OVERLAY_CONFIDENCE = 0.70


def save_corrections(frame, mask):
    EXAMPLES.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex
    image_path = EXAMPLES / f"{name}.jpg"
    labels_path = image_path.with_suffix(".png")
    partial = EXAMPLES / f"{name}.tmp.jpg"
    labels = cv2.resize(mask, (frame.shape[1], frame.shape[0]), interpolation=cv2.INTER_NEAREST)
    try:
        if not cv2.imwrite(str(partial), frame) or not cv2.imwrite(str(labels_path), labels):
            raise RuntimeError("Could not write the floor example in localdata.")
        partial.replace(image_path)
    finally:
        partial.unlink(missing_ok=True)
        if not image_path.is_file():
            labels_path.unlink(missing_ok=True)


def patch_features(frame):
    small = cv2.resize(frame, (PATCH_WIDTH, PATCH_HEIGHT), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    mean = cv2.blur(lab, (7, 7))
    light = lab[:, :, 0]
    variance = cv2.blur(light * light, (7, 7)) - mean[:, :, 0] ** 2
    texture = np.sqrt(np.maximum(variance, 0))
    edges = cv2.blur(np.abs(cv2.Laplacian(light, cv2.CV_32F)), (5, 5))
    # Do not use pixel position: the learner should recognize floor anywhere in view.
    return np.dstack((lab, mean, texture, edges)).reshape(-1, 8)


def train_floor():
    with lock_model(FLOOR_DIR):
        rng = np.random.default_rng(17)
        samples = {FLOOR: [], OTHER: []}
        for labels_path in sorted(EXAMPLES.glob("*.png")):
            image_path = labels_path.with_suffix(".jpg")
            if not image_path.is_file():
                continue
            frame = cv2.imread(str(image_path))
            labels = cv2.imread(str(labels_path), cv2.IMREAD_GRAYSCALE)
            if frame is None or labels is None:
                raise RuntimeError(f"Could not read floor example {image_path.stem[:8]}.")
            labels = cv2.resize(labels, (PATCH_WIDTH, PATCH_HEIGHT),
                                interpolation=cv2.INTER_NEAREST).ravel()
            features = patch_features(frame)
            for kind, rows in samples.items():
                indexes = np.flatnonzero(labels == kind)
                if indexes.size:
                    # Prevent one heavily painted frame from dominating the training set.
                    selected = rng.choice(indexes, min(450, indexes.size), replace=False)
                    rows.append(features[selected])

        count = min(sum(len(row) for row in rows) for rows in samples.values())
        if count < MIN_SAMPLES:
            raise RuntimeError("Paint and save more examples of both My floor and Not my floor.")
        count = min(8000, count)
        balanced = []
        for rows in samples.values():
            features = np.concatenate(rows)
            balanced.append(features[rng.choice(len(features), count, replace=False)])

        model = cv2.ml.RTrees_create()
        model.setMaxDepth(10)
        model.setMinSampleCount(5)
        model.setTermCriteria((cv2.TERM_CRITERIA_MAX_ITER, 24, 0))
        responses = np.repeat(np.array([FLOOR, OTHER], dtype=np.int32), count)
        if not model.train(np.concatenate(balanced), cv2.ml.ROW_SAMPLE, responses):
            raise RuntimeError("Floor training did not finish.")
        with NamedTemporaryFile(dir=FLOOR_DIR, suffix=".xml", delete=False) as output:
            partial = Path(output.name)
        try:
            model.save(str(partial))
            partial.replace(MODEL_PATH)
        finally:
            partial.unlink(missing_ok=True)
        return model


def load_floor():
    return cv2.ml.RTrees_load(str(MODEL_PATH)) if MODEL_PATH.is_file() else None


def reset_floor():
    with lock_model(FLOOR_DIR):
        MODEL_PATH.unlink(missing_ok=True)


def floor_overlay(frame, model):
    votes = model.getVotes(patch_features(frame), 0)
    floor_column = int(np.flatnonzero(votes[0] == FLOOR)[0])
    classes = votes[1:]
    mask = (classes[:, floor_column] >= OVERLAY_CONFIDENCE * classes.sum(axis=1))
    grid = mask.astype(np.uint8).reshape(PATCH_HEIGHT, PATCH_WIDTH)
    return cv2.morphologyEx(grid, cv2.MORPH_OPEN, np.ones((3, 3), dtype=np.uint8))
