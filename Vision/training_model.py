"""Train and load the small CPU detector used for household objects."""

from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2

from .config import CONFIDENCE_THRESHOLD, CPU_THREADS, DATA_DIR
from .training_data import CHECKPOINT, load_classes, load_examples, lock_model

try:
    import torch
    from torch import nn
    from torch.utils.data import DataLoader
    from torchvision.models.detection import (
        SSDLite320_MobileNet_V3_Large_Weights,
        ssdlite320_mobilenet_v3_large,
    )
    from torchvision.ops import box_iou
except ImportError:
    raise RuntimeError("Install the training dependencies in Vision/training-requirements.txt.") from None

INPUT_SIZE = 320


def image_tensor(frame):
    small = cv2.resize(frame, (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    return torch.from_numpy(rgb).permute(2, 0, 1).float().div_(255)


def make_model(names, pretrained=False):
    if not pretrained:
        return ssdlite320_mobilenet_v3_large(
            weights=None, weights_backbone=None, num_classes=len(names) + 1,
        )

    torch.hub.set_dir(str(DATA_DIR / "models" / "torch"))
    weights = SSDLite320_MobileNet_V3_Large_Weights.DEFAULT
    model = ssdlite320_mobilenet_v3_large(weights=weights, trainable_backbone_layers=0)
    head = model.head.classification_head
    old_classes = head.num_columns
    new_classes = len(names) + 1
    categories = weights.meta["categories"]
    borrowed = [(0, 0)]
    borrowed.extend((index, categories.index(name)) for index, name in enumerate(names, 1)
                    if name in categories)
    for block in head.module_list:
        original = block[-1]
        anchors = original.out_channels // old_classes
        replacement = nn.Conv2d(original.in_channels, anchors * new_classes, 1)
        nn.init.normal_(replacement.weight, std=0.03)
        nn.init.zeros_(replacement.bias)
        with torch.no_grad():
            new_weight = replacement.weight.view(anchors, new_classes, original.in_channels, 1, 1)
            old_weight = original.weight.view(anchors, old_classes, original.in_channels, 1, 1)
            for new_index, old_index in borrowed:
                new_weight[:, new_index].copy_(old_weight[:, old_index])
                replacement.bias.view(anchors, new_classes)[:, new_index].copy_(
                    original.bias.view(anchors, old_classes)[:, old_index]
                )
        block[-1] = replacement
    head.num_columns = new_classes
    return model


class ReviewedFrames:
    def __init__(self, examples, names):
        self.examples = examples
        self.class_ids = {name: index for index, name in enumerate(names, 1)}

    def __len__(self):
        return len(self.examples)

    def __getitem__(self, index):
        path, objects = self.examples[index]
        frame = cv2.imread(str(path))
        if frame is None:
            raise RuntimeError(f"Could not read a labeled frame: {path.name}")
        boxes = [[value * INPUT_SIZE for value in coords] for _, *coords in objects]
        labels = [self.class_ids[label] for label, *_ in objects]
        target = {
            "boxes": torch.tensor(boxes, dtype=torch.float32).reshape(-1, 4),
            "labels": torch.tensor(labels, dtype=torch.int64),
        }
        return image_tensor(frame), target


def collate_frames(batch):
    return tuple(zip(*batch))


@torch.inference_mode()
def validate(model, batches):
    model.eval()
    correct = predicted = labeled = 0
    for frames, targets in batches:
        for output, target in zip(model(frames), targets):
            keep = output["scores"] >= CONFIDENCE_THRESHOLD
            boxes = output["boxes"][keep]
            labels = output["labels"][keep]
            predicted += len(labels)
            labeled += len(target["labels"])
            overlaps = box_iou(boxes, target["boxes"])
            matched = set()
            for row, label in zip(overlaps, labels):
                candidates = [index for index, overlap in enumerate(row)
                              if overlap >= 0.5 and label == target["labels"][index]
                              and index not in matched]
                if candidates:
                    matched.add(max(candidates, key=lambda index: row[index].item()))
            correct += len(matched)
    print(f"Validation: {correct}/{labeled} labeled objects matched; "
          f"{predicted - correct} extra predictions (confidence at least {CONFIDENCE_THRESHOLD:.0%}).")


def train_model(epochs):
    names = load_classes()
    train_examples = load_examples("train", names)
    val_examples = load_examples("val", names)
    if not any(objects for _, objects in train_examples):
        raise RuntimeError("Save at least one frame with a box in the train split first.")
    if not any(objects for _, objects in val_examples):
        raise RuntimeError("Save at least one frame with a box in a separate val session first.")

    with lock_model():
        torch.set_num_threads(CPU_THREADS)
        cv2.setNumThreads(1)
        train_batches = DataLoader(ReviewedFrames(train_examples, names), batch_size=2,
                                   shuffle=True, collate_fn=collate_frames)
        val_batches = DataLoader(ReviewedFrames(val_examples, names), batch_size=2,
                                 collate_fn=collate_frames)
        model = make_model(names, pretrained=True)
        optimizer = torch.optim.AdamW(
            (parameter for parameter in model.parameters() if parameter.requires_grad), lr=0.001,
        )
        for epoch in range(1, epochs + 1):
            model.train()
            # Freeze running statistics for small CPU batches, including a one-image last batch.
            for layer in model.modules():
                if isinstance(layer, nn.BatchNorm2d):
                    layer.eval()
            total_loss = 0.0
            for frames, targets in train_batches:
                optimizer.zero_grad()
                loss = sum(model(frames, targets).values())
                if not torch.isfinite(loss):
                    raise RuntimeError("Training produced a non-finite loss; the old model was kept.")
                loss.backward()
                optimizer.step()
                total_loss += loss.item()
            print(f"Epoch {epoch}/{epochs}: loss {total_loss / len(train_batches):.3f}", flush=True)

        validate(model, val_batches)
        with NamedTemporaryFile(dir=CHECKPOINT.parent, suffix=".tmp", delete=False) as output:
            partial = Path(output.name)
        try:
            torch.save({"classes": names, "weights": model.state_dict()}, partial)
            partial.replace(CHECKPOINT)
        finally:
            partial.unlink(missing_ok=True)
    print("Saved localdata/training/trained_model.pt")


def load_trained_detector():
    if not CHECKPOINT.is_file():
        raise RuntimeError("No trained model yet. Run python -m Vision.train fit after labeling.")
    torch.set_num_threads(CPU_THREADS)
    checkpoint = torch.load(CHECKPOINT, map_location="cpu", weights_only=True)
    names = checkpoint["classes"]
    model = make_model(names)
    model.load_state_dict(checkpoint["weights"])
    model.eval()

    @torch.inference_mode()
    def detect(frame):
        output = model([image_tensor(frame)])[0]
        objects = []
        for box, label, score in zip(output["boxes"], output["labels"], output["scores"]):
            if score >= CONFIDENCE_THRESHOLD:
                caption = f"{names[label.item() - 1]} {score:.0%}"
                objects.append((caption, *(value / INPUT_SIZE for value in box.tolist())))
        return objects

    return detect
