"""Learn what your floor looks like while moving the camera by hand."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, SimpleQueue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
import numpy as np

from .config import CPU_THREADS
from .detect import read_camera
from .floor_model import (
    FLOOR, OTHER, UNKNOWN, floor_overlay, load_floor, reset_floor, save_corrections, train_floor,
)
from .gallery import photo_image

WIDTH, HEIGHT = 640, 360
PREDICTION_INTERVAL = 0.5
MAX_UNDO = 12


def tint(image, mask, color):
    if mask.any():
        overlay = image.copy()
        overlay[mask] = color
        cv2.addWeighted(image, 0.55, overlay, 0.45, 0, dst=image)


class FloorApp:
    def __init__(self, root, frames, camera_messages):
        self.root, self.frames, self.camera_messages = root, frames, camera_messages
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.model = load_floor()
        self.frame = self.frozen = self.photo = self.paint_at = None
        self.prediction = self.prediction_frame = self.prediction_job = self.fit_job = None
        self.next_prediction = self.prediction_time = 0
        self.generation = 0
        self.dirty = True
        self.mask = np.zeros((HEIGHT, WIDTH), dtype=np.uint8)
        self.undo_masks = deque(maxlen=MAX_UNDO)
        self.brush = tk.IntVar(value=FLOOR)
        self.radius = tk.IntVar(value=15)
        self.show_overlay = tk.BooleanVar(value=True)
        self.heading = tk.StringVar(value="Live camera")
        self.status = tk.StringVar(value="Connecting to the camera…")
        self.model_status = tk.StringVar(value="Floor model loaded." if self.model is not None
                                         else "No model yet. Paint and save examples of both classes.")

        root.title("Robot Vision · Floor learning")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        camera_controls = ttk.Frame(root, padding=8)
        camera_controls.pack(fill="x")
        self.freeze_button = ttk.Button(camera_controls, text="Freeze frame", command=self.freeze)
        self.freeze_button.pack(side="left")
        self.live_button = ttk.Button(camera_controls, text="Back to live", command=self.resume)
        self.live_button.pack(side="left", padx=5)
        ttk.Checkbutton(camera_controls, text="Show prediction", variable=self.show_overlay,
                        command=self.overlay_changed).pack(side="right")
        ttk.Label(camera_controls, textvariable=self.heading).pack(side="right", padx=10)

        self.canvas = tk.Canvas(root, width=WIDTH, height=HEIGHT, background="#18242e",
                                highlightthickness=0, cursor="crosshair")
        self.canvas.pack()
        self.image_item = self.canvas.create_image(0, 0, anchor="nw")
        self.canvas.bind("<ButtonPress-1>", self.begin_stroke)
        self.canvas.bind("<B1-Motion>", self.stroke)
        self.canvas.bind("<ButtonRelease-1>", self.end_stroke)

        tools = ttk.Frame(root, padding=8)
        tools.pack(fill="x")
        for caption, value in (("My floor", FLOOR), ("Not my floor", OTHER), ("Erase", UNKNOWN)):
            ttk.Radiobutton(tools, text=caption, variable=self.brush, value=value).pack(
                side="left", padx=(0, 8),
            )
        self.undo_button = ttk.Button(tools, text="Undo stroke", command=self.undo)
        self.undo_button.pack(side="left")
        tk.Scale(tools, from_=5, to=50, orient="horizontal", length=130, label="Brush size",
                 variable=self.radius).pack(side="right")

        actions = ttk.Frame(root, padding=(8, 0, 8, 5))
        actions.pack(fill="x")
        self.save_button = ttk.Button(actions, text="Save corrections", command=self.save)
        self.save_button.pack(side="left")
        self.train_button = ttk.Button(actions, text="Train floor model", command=self.fit)
        self.train_button.pack(side="right")
        self.reset_button = ttk.Button(actions, text="Reset floor model", command=self.reset)
        self.reset_button.pack(side="right", padx=5)
        ttk.Label(root, text="Green: model prediction   •   Blue: my floor   •   Red: not my floor",
                  padding=(8, 4)).pack(fill="x")
        ttk.Label(root, textvariable=self.status, padding=(8, 4), wraplength=620).pack(fill="x")
        ttk.Label(root, textvariable=self.model_status, padding=(8, 4), wraplength=620).pack(fill="x")
        self.update_controls()
        root.update_idletasks()
        root.geometry(f"{root.winfo_reqwidth()}x{root.winfo_reqheight() + 18}")
        self.refresh()

    def update_controls(self):
        editing = self.frozen is not None
        self.freeze_button.configure(state="normal" if self.frame is not None and not editing else "disabled")
        self.live_button.configure(state="normal" if editing else "disabled")
        self.undo_button.configure(state="normal" if self.undo_masks else "disabled")
        self.save_button.configure(state="normal" if editing and self.mask.any() else "disabled")
        self.train_button.configure(state="normal" if self.fit_job is None else "disabled")
        self.reset_button.configure(state="normal" if self.model is not None and self.fit_job is None
                                    else "disabled")

    def clear_prediction(self):
        self.generation += 1
        self.prediction = self.prediction_frame = None
        self.next_prediction = 0
        self.dirty = True

    def overlay_changed(self):
        self.clear_prediction()

    def freeze(self):
        if self.frame is None or self.frozen is not None:
            return
        self.frozen = self.frame
        self.clear_prediction()
        self.heading.set("Frozen frame")
        self.status.set("Paint over clear floor and non-floor patches. Unpainted areas are ignored.")
        self.update_controls()

    def may_discard(self):
        return not self.mask.any() or messagebox.askyesno(
            "Unsaved corrections", "Discard the marks on this frozen frame?", parent=self.root,
        )

    def resume(self, confirm=True):
        if confirm and not self.may_discard():
            return
        self.frozen = self.paint_at = None
        self.mask.fill(UNKNOWN)
        self.undo_masks.clear()
        self.clear_prediction()
        self.heading.set("Live camera")
        self.status.set("Move the camera by hand. Freeze a frame when you want to add corrections.")
        self.update_controls()

    @staticmethod
    def brush_point(event):
        return (min(WIDTH - 1, max(0, event.x)), min(HEIGHT - 1, max(0, event.y)))

    def begin_stroke(self, event):
        if self.frozen is None:
            return
        self.undo_masks.append(self.mask.copy())
        self.paint_at = self.brush_point(event)
        cv2.circle(self.mask, self.paint_at, self.radius.get(), self.brush.get(), -1)
        self.dirty = True
        self.update_controls()

    def stroke(self, event):
        if self.paint_at is None:
            return
        point = self.brush_point(event)
        cv2.line(self.mask, self.paint_at, point, self.brush.get(), 2 * self.radius.get())
        self.paint_at = point
        self.dirty = True

    def end_stroke(self, event):
        self.stroke(event)
        self.paint_at = None
        self.update_controls()

    def undo(self):
        if self.undo_masks:
            self.mask = self.undo_masks.pop()
            self.dirty = True
            self.update_controls()

    def save(self):
        if self.frozen is None or not self.mask.any():
            return
        try:
            save_corrections(self.frozen, self.mask)
        except (OSError, RuntimeError, cv2.error) as error:
            self.status.set(f"Could not save corrections: {error}")
            return
        self.resume(confirm=False)
        self.status.set("Saved corrections locally. Add another view or train the floor model.")

    def fit(self):
        if self.fit_job is None:
            if self.mask.any():
                self.model_status.set("Save your current corrections before training.")
                return
            self.fit_job = self.executor.submit(train_floor)
            self.model_status.set("Training from saved corrections…")
            self.update_controls()

    def reset(self):
        if self.fit_job is not None or not messagebox.askyesno(
            "Reset floor model", "Delete the floor model and keep your painted examples?",
            parent=self.root,
        ):
            return
        try:
            reset_floor()
        except (OSError, RuntimeError) as error:
            self.model_status.set(str(error))
            return
        self.model = None
        self.clear_prediction()
        self.model_status.set("Model removed. Saved corrections are still available.")
        self.update_controls()

    def poll_jobs(self):
        if self.fit_job is not None and self.fit_job.done():
            job, self.fit_job = self.fit_job, None
            try:
                self.model = job.result()
            except (OSError, RuntimeError, cv2.error) as error:
                self.model_status.set(f"Training stopped: {error}")
            else:
                self.clear_prediction()
                self.model_status.set("Floor model ready. Watch for green in a fresh view.")
            self.update_controls()
        if self.prediction_job is not None and self.prediction_job.done():
            job, self.prediction_job = self.prediction_job, None
            if self.request_generation == self.generation:
                try:
                    self.prediction = job.result()
                except (ValueError, IndexError, cv2.error) as error:
                    self.model_status.set(f"Could not show the prediction: {error}")
                    self.next_prediction = monotonic() + 5
                self.prediction_time = self.request_time
                self.dirty = True

    def refresh(self):
        self.poll_jobs()
        try:
            self.status.set(self.camera_messages.get_nowait())
        except Empty:
            pass
        if self.frozen is None and self.frames:
            captured_at, frame = self.frames[-1]
            if frame is not self.frame:
                if self.frame is None:
                    self.status.set("Move the camera by hand and freeze a frame to start painting.")
                self.frame = frame
                self.dirty = True
                self.update_controls()
        else:
            frame = self.frozen
            captured_at = monotonic()

        now = monotonic()
        if self.frozen is None and self.prediction is not None and now - self.prediction_time >= 1:
            self.prediction = None
            self.dirty = True
        if (frame is not None and self.model is not None and self.show_overlay.get()
                and self.fit_job is None and self.prediction_job is None
                and frame is not self.prediction_frame and now >= self.next_prediction
                and now - captured_at < 1):
            self.prediction_frame = frame
            self.request_generation = self.generation
            self.request_time = captured_at
            self.prediction_job = self.executor.submit(floor_overlay, frame, self.model)
            self.next_prediction = now + PREDICTION_INTERVAL
        if frame is not None and self.dirty:
            image = cv2.resize(frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
            if self.prediction is not None:
                prediction = cv2.resize(self.prediction, (WIDTH, HEIGHT), interpolation=cv2.INTER_NEAREST)
                tint(image, (prediction > 0) & (self.mask == UNKNOWN), (40, 220, 30))
            if self.frozen is not None:
                tint(image, self.mask == FLOOR, (255, 145, 10))
                tint(image, self.mask == OTHER, (35, 35, 250))
            self.photo = photo_image(image, WIDTH, HEIGHT)
            self.canvas.itemconfigure(self.image_item, image=self.photo)
            self.dirty = False
        self.root.after(65, self.refresh)

    def close(self):
        if self.fit_job is not None:
            messagebox.showinfo("Training in progress", "Wait for training to finish before closing.",
                                parent=self.root)
        elif self.may_discard():
            self.root.destroy()


def main():
    cv2.setNumThreads(CPU_THREADS)
    frames, messages, stopped = deque(maxlen=1), SimpleQueue(), Event()
    root = tk.Tk()
    app = FloorApp(root, frames, messages)
    reader = Thread(target=read_camera, args=(frames, stopped, messages))
    reader.start()
    try:
        root.mainloop()
    finally:
        stopped.set()
        reader.join()
        app.executor.shutdown(cancel_futures=True)


if __name__ == "__main__":
    main()
