"""Local storage for reviewed camera frames and detector checkpoints."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import cv2

from .config import DATA_DIR

TRAINING_DIR = DATA_DIR / "training"
CLASSES_FILE = TRAINING_DIR / "classes.txt"
CHECKPOINT = TRAINING_DIR / "trained_model.pt"
DEFAULT_CLASSES = ("shoe", "toy", "chair", "person")


def load_classes():
    TRAINING_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with CLASSES_FILE.open("x", encoding="utf-8") as output:
            output.write("\n".join(DEFAULT_CLASSES) + "\n")
    except FileExistsError:
        pass
    names = tuple(line.strip() for line in CLASSES_FILE.read_text(encoding="utf-8").splitlines()
                  if line.strip())
    if not names or len(names) != len(set(names)):
        raise RuntimeError("List unique class names in localdata/training/classes.txt.")
    return names


def save_example(split, frame, objects):
    folder = TRAINING_DIR / split
    folder.mkdir(parents=True, exist_ok=True)
    stem = uuid4().hex
    image_path = folder / f"{stem}.jpg"
    labels_path = image_path.with_suffix(".json")
    partial = folder / f"{stem}.tmp.jpg"
    try:
        if not cv2.imwrite(str(partial), frame):
            raise RuntimeError("Could not save the labeled frame.")
        labels_path.write_text(json.dumps(objects), encoding="utf-8")
        # Readers only discover an example once its image and labels are both ready.
        partial.replace(image_path)
    finally:
        partial.unlink(missing_ok=True)
        if not image_path.exists():
            labels_path.unlink(missing_ok=True)


def update_example_labels(image_path, objects):
    labels_path = image_path.with_suffix(".json")
    if not image_path.is_file() or not labels_path.is_file():
        raise RuntimeError("This saved example is no longer available.")
    output = NamedTemporaryFile(dir=labels_path.parent, mode="w", encoding="utf-8",
                                suffix=".tmp", delete=False)
    temporary = Path(output.name)
    try:
        with output:
            json.dump(objects, output)
        temporary.replace(labels_path)
    finally:
        temporary.unlink(missing_ok=True)


def load_examples(split, names):
    examples = []
    for metadata in sorted((TRAINING_DIR / split).glob("*.json")):
        image_path = metadata.with_suffix(".jpg")
        if not image_path.is_file():
            continue
        objects = json.loads(metadata.read_text(encoding="utf-8"))
        for label, left, top, right, bottom in objects:
            if label not in names:
                raise RuntimeError(f"An example in {split} uses '{label}', which is missing from classes.txt.")
            if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                raise RuntimeError(f"An example in {split} has an invalid box.")
        examples.append((image_path, objects))
    return examples


@contextmanager
def lock_model(directory=None):
    directory = TRAINING_DIR if directory is None else directory
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".model.lock").open("a+b") as marker:
        try:
            if os.name == "nt":
                import msvcrt
                marker.seek(0)
                msvcrt.locking(marker.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(marker, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Training or resetting is already in progress.") from None
        # The OS releases the lock on close, even if training is killed.
        yield


def reset_model():
    with lock_model():
        if not CHECKPOINT.is_file():
            return False
        CHECKPOINT.unlink()
        return True
