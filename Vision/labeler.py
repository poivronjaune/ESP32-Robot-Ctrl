"""One workspace for gathering examples, testing, and previewing a detector."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, SimpleQueue
import subprocess
import sys
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import messagebox, ttk

import cv2

from .config import CPU_THREADS, DATA_DIR, DETECTIONS_PER_SECOND
from .detect import detect_objects, load_detector, read_camera
from .gallery import Gallery, photo_image
from .training_data import CHECKPOINT, load_classes, reset_model, save_example, update_example_labels

WIDTH = 640
HEIGHT = 360
MODES = {"train": "Training", "val": "Test Images", "trained": "Trained View"}


class Workspace:
    def __init__(self, root, mode, names, frames, camera_messages, suggestions):
        self.root, self.mode, self.names = root, mode, names
        self.frames, self.camera_messages, self.suggestions = frames, camera_messages, suggestions
        self.camera_status = "Connecting to the camera…"
        self.frozen = self.saved = self.displayed = self.photo = None
        self.saved_path = None
        self.saved_objects = ()
        self.start = self.drag_box = None
        self.objects = []
        self.predictions = []
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.model_key = self.model = None
        self.pending = self.future = None
        self.generation = 0
        self.next_detection = self.prediction_time = 0
        self.training = None
        self.training_messages = SimpleQueue()
        self.choice = tk.StringVar(value=mode)
        self.label = tk.StringVar(value=names[0])
        self.status = tk.StringVar()
        self.model_status = tk.StringVar()
        self.heading = tk.StringVar()

        root.title("Robot Vision")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.configure("Heading.TLabel", font=("TkDefaultFont", 11, "bold"))
        toolbar = ttk.Frame(root, padding=(10, 8))
        toolbar.pack(fill="x")
        for key, name in MODES.items():
            ttk.Radiobutton(toolbar, text=name, value=key, variable=self.choice,
                            command=self.change_mode).pack(side="left", padx=(0, 13))
        self.reset_button = ttk.Button(toolbar, text="Reset model", command=self.reset)
        self.reset_button.pack(side="right")
        self.train_button = ttk.Button(toolbar, text="Train model", command=self.fit)
        self.train_button.pack(side="right", padx=6)

        content = ttk.Frame(root)
        content.pack(fill="both")
        viewer = ttk.Frame(content, padding=(10, 4, 0, 4))
        viewer.pack(side="left", fill="y")
        self.gallery = Gallery(content, names, self.open_saved)
        self.gallery.frame.pack(side="right", fill="y")
        header = ttk.Frame(viewer)
        header.pack(fill="x", pady=(0, 5))
        ttk.Label(header, textvariable=self.heading, style="Heading.TLabel").pack(side="left")
        ttk.Button(header, text="Back to live", command=self.resume).pack(side="right")
        self.canvas = tk.Canvas(viewer, width=WIDTH, height=HEIGHT, background="#19242d",
                                highlightthickness=0)
        self.canvas.pack()
        self.image_item = self.canvas.create_image(0, 0, anchor="nw")
        self.canvas.bind("<ButtonPress-1>", self.begin_box)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.end_box)

        controls = ttk.Frame(viewer, padding=(0, 7))
        controls.pack(fill="x")
        controls.columnconfigure(2, weight=1)
        self.freeze_button = ttk.Button(controls, text="Freeze frame", command=self.freeze)
        self.freeze_button.grid(row=0, column=0)
        self.edit_button = ttk.Button(controls, text="Edit saved labels", command=self.edit_saved)
        self.edit_button.grid(row=0, column=0)
        self.save_button = ttk.Button(controls, text="Save reviewed frame", command=self.save)
        self.save_button.grid(row=0, column=1, padx=5)
        self.class_box = ttk.Combobox(controls, textvariable=self.label, values=names, width=16)
        self.class_box.grid(row=0, column=4)
        ttk.Label(controls, text="New box class: ").grid(row=0, column=3)
        boxes = ttk.Frame(viewer)
        boxes.pack(fill="x")
        self.listbox = tk.Listbox(boxes, height=4, exportselection=False)
        self.listbox.pack(side="left", fill="x", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda _: self.draw_boxes())
        self.relabel_button = ttk.Button(boxes, text="Relabel selected", command=self.relabel)
        self.relabel_button.pack()
        self.delete_button = ttk.Button(boxes, text="Delete selected", command=self.delete)
        self.delete_button.pack()
        ttk.Label(root, textvariable=self.status, padding=(10, 4), wraplength=875).pack(fill="x")
        ttk.Label(root, textvariable=self.model_status, padding=(10, 4),
                  wraplength=875).pack(fill="x")
        self.show_model_status()
        self.show_view_status()
        root.update_idletasks()
        root.geometry(f"{root.winfo_reqwidth()}x{root.winfo_reqheight() + 20}")
        self.refresh()

    def show_model_status(self):
        self.model_status.set("Trained model available." if CHECKPOINT.is_file()
                              else "No trained model. Save training and test examples, then train.")

    def update_controls(self):
        editing = self.frozen is not None
        if self.mode != "trained" and not self.saved:
            self.freeze_button.grid()
        else:
            self.freeze_button.grid_remove()
        self.freeze_button.configure(state="normal" if not editing and self.frames else "disabled")
        if self.mode != "trained" and self.saved:
            self.edit_button.configure(text="Cancel edits" if editing else "Edit saved labels")
            self.edit_button.grid()
        else:
            self.edit_button.grid_remove()
        if editing:
            self.save_button.configure(text="Save label changes" if self.saved else "Save reviewed frame")
            self.save_button.grid()
        else:
            self.save_button.grid_remove()
        for button in (self.relabel_button, self.delete_button):
            button.configure(state="normal" if editing else "disabled")
        self.class_box.configure(state="readonly" if editing else "disabled")
        self.train_button.configure(state="disabled" if self.training else "normal")
        self.reset_button.configure(state="normal" if not self.training and CHECKPOINT.is_file()
                                    else "disabled")

    def show_view_status(self):
        self.update_controls()
        if self.saved:
            group = MODES[self.saved]
            action = "Editing labels" if self.frozen is not None else "Saved image"
            self.heading.set(f"{action} · {group} · {self.saved_path.stem[:8]}")
            if self.mode == "trained":
                self.status.set("Blue: saved labels. Green: model predictions." if CHECKPOINT.is_file()
                                else "Blue: saved labels. Train a model to compare predictions.")
            else:
                self.status.set("Edit the boxes, then save your changes." if self.frozen is not None
                                else "Saved labels are shown in blue. Choose Edit saved labels to correct them.")
        else:
            self.heading.set(f"{MODES[self.mode]} · live camera")
            if not self.displayed_live:
                self.status.set(self.camera_status)
            elif self.mode == "trained":
                self.status.set("Live model predictions." if CHECKPOINT.is_file()
                                else "Train a model to see predictions here.")
            else:
                self.status.set("Freeze a frame, review the boxes, then save.")

    @property
    def displayed_live(self):
        return self.displayed is not None and self.saved is None and self.frozen is None

    def discard_frozen(self):
        if self.frozen is None:
            return True
        return messagebox.askyesno("Unsaved frame", "Discard the frozen frame and its unsaved boxes?",
                                   parent=self.root)

    def clear_predictions(self):
        self.generation += 1
        self.pending = None
        self.predictions = []
        self.next_detection = self.prediction_time = 0

    def change_mode(self):
        mode = self.choice.get()
        if mode == self.mode:
            return
        if not self.discard_frozen():
            self.choice.set(self.mode)
            return
        self.mode = mode
        if self.saved:
            if self.frozen is not None:
                self.finish_saved_edit()
            self.clear_predictions()
            self.predict_saved()
            self.draw_boxes()
            self.show_view_status()
        else:
            self.resume(confirm=False)

    def show_image(self, frame):
        self.displayed = frame
        self.photo = photo_image(frame, WIDTH, HEIGHT)
        self.canvas.itemconfigure(self.image_item, image=self.photo)

    def open_saved(self, path, objects, split):
        if not self.discard_frozen():
            return
        frame = cv2.imread(str(path))
        if frame is None:
            self.status.set("Could not read that saved image.")
            return
        self.clear_predictions()
        self.frozen = self.start = self.drag_box = None
        self.saved = split
        self.saved_path = path
        self.saved_objects = tuple(objects)
        self.gallery.select(path)
        self.objects = list(objects)
        self.show_image(frame)
        self.update_boxes()
        self.predict_saved()
        self.show_view_status()

    def predict_saved(self):
        if self.saved and self.mode == "trained" and CHECKPOINT.is_file():
            self.pending = ("saved", self.displayed)

    def edit_saved(self):
        if not self.saved or self.mode == "trained":
            return
        if self.frozen is None:
            self.frozen = self.displayed
            self.draw_boxes()
            self.show_view_status()
        elif self.discard_frozen():
            self.finish_saved_edit()
            self.show_view_status()

    def finish_saved_edit(self):
        self.frozen = self.start = self.drag_box = None
        self.objects = list(self.saved_objects)
        self.update_boxes()

    def freeze(self):
        if not self.displayed_live or self.mode == "trained":
            return
        self.frozen = self.displayed
        self.heading.set(f"{MODES[self.mode]} · frozen frame")
        self.status.set("Choose a class and drag one box around each object.")
        self.update_controls()
        if self.suggestions:
            self.pending = ("suggest", self.frozen)

    def resume(self, confirm=True):
        if confirm and not self.discard_frozen():
            return
        self.clear_predictions()
        self.frozen = self.saved = self.displayed = self.start = self.drag_box = None
        self.saved_path = None
        self.saved_objects = ()
        self.gallery.select(None)
        self.objects.clear()
        if self.frames:
            self.show_image(self.frames[-1][1])
        else:
            self.canvas.itemconfigure(self.image_item, image="")
        self.update_boxes()
        self.show_view_status()

    def predict(self, frame, use_trained):
        key = CHECKPOINT.stat().st_mtime_ns if use_trained else None
        if self.model is None or key != self.model_key:
            if use_trained:
                from .training_model import load_trained_detector
                self.model = load_trained_detector()
            else:
                self.model = load_detector()
            self.model_key = key
        return detect_objects(frame, self.model)

    def poll_prediction(self):
        if self.future is None or not self.future.done():
            return
        future, self.future = self.future, None
        generation, kind, captured_at = self.request
        if generation != self.generation:
            return
        try:
            objects = future.result()
        except Exception as error:
            self.status.set(f"Detection unavailable: {error}")
            self.next_detection = monotonic() + 5
            return
        if kind == "suggest":
            # Do not add suggestions after the user has begun drawing.
            if not self.objects and self.start is None:
                for caption, *coords in objects:
                    label = caption.rsplit(" ", 1)[0]
                    left, top, right, bottom = [max(0.0, min(float(n), 1.0)) for n in coords]
                    if label in self.names and left < right and top < bottom:
                        self.objects.append((label, left, top, right, bottom))
                self.update_boxes()
                self.status.set(f"{len(self.objects)} suggestions. Review them or drag to add a box.")
        else:
            self.predictions = objects
            self.prediction_time = captured_at
            self.draw_boxes()

    def refresh(self):
        self.poll_training()
        self.poll_prediction()
        try:
            self.camera_status = self.camera_messages.get_nowait()
            if self.saved is None and self.frozen is None:
                self.status.set(self.camera_status)
        except Empty:
            pass

        now = monotonic()
        if self.saved is None and self.frozen is None and self.frames:
            captured_at, frame = self.frames[-1]
            if frame is not self.displayed:
                first = self.displayed is None
                self.show_image(frame)
                if first:
                    self.show_view_status()
            if self.mode == "trained" and self.predictions and now - self.prediction_time > 1:
                self.predictions = []
                self.draw_boxes()
            if (self.mode == "trained" and CHECKPOINT.is_file() and not self.training
                    and now >= self.next_detection and now - captured_at <= 1
                    and self.future is None):
                self.pending = ("live", frame)
                self.next_detection = now + 1 / DETECTIONS_PER_SECOND

        if self.pending and self.future is None and not self.training:
            kind, frame = self.pending
            self.pending = None
            use_trained = CHECKPOINT.is_file()
            if kind == "suggest" or use_trained:
                self.request = (self.generation, kind, now)
                self.future = self.executor.submit(self.predict, frame, use_trained)
        self.root.after(65, self.refresh)

    def draw_boxes(self):
        self.canvas.delete("label")
        selected = self.listbox.curselection()
        for index, box in enumerate(self.objects):
            color = ("#52c9ff" if self.saved and self.frozen is None
                     else "yellow" if selected == (index,) else "lime")
            self.draw_box(box, color)
        for box in self.predictions:
            self.draw_box(box, "#48ef6e")

    def draw_box(self, box, color):
        label, left, top, right, bottom = box
        left, right = (max(0, min(WIDTH - 1, int(x * WIDTH))) for x in (left, right))
        top, bottom = (max(0, min(HEIGHT - 1, int(y * HEIGHT))) for y in (top, bottom))
        self.canvas.create_rectangle(left, top, right, bottom, outline=color, width=2, tags="label")
        text = self.canvas.create_text(left + 3, top + 3, anchor="nw", fill=color, text=label,
                                       tags="label")
        bounds = self.canvas.bbox(text)
        if bounds and bounds[2] < right and bounds[3] < bottom:
            background = self.canvas.create_rectangle(*bounds, fill="#172127", outline="", tags="label")
            self.canvas.tag_lower(background, text)
        else:
            self.canvas.delete(text)

    def update_boxes(self):
        self.listbox.delete(0, tk.END)
        for label, *_ in self.objects:
            self.listbox.insert(tk.END, label)
        self.draw_boxes()

    def begin_box(self, event):
        if self.frozen is not None:
            self.start = event.x, event.y
            self.drag_box = self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                         outline="yellow", tags="label")

    def drag(self, event):
        if self.drag_box is not None:
            self.canvas.coords(self.drag_box, *self.start, event.x, event.y)

    def end_box(self, event):
        if self.start is None:
            return
        left, right = sorted(max(0, min(WIDTH, x)) / WIDTH for x in (self.start[0], event.x))
        top, bottom = sorted(max(0, min(HEIGHT, y)) / HEIGHT for y in (self.start[1], event.y))
        self.start = self.drag_box = None
        if (right - left) * WIDTH >= 4 and (bottom - top) * HEIGHT >= 4:
            self.objects.append((self.label.get(), left, top, right, bottom))
        self.update_boxes()

    def relabel(self):
        selection = self.listbox.curselection()
        if self.frozen is not None and selection:
            index = selection[0]
            self.objects[index] = (self.label.get(), *self.objects[index][1:])
            self.update_boxes()

    def delete(self):
        selection = self.listbox.curselection()
        if self.frozen is not None and selection:
            del self.objects[selection[0]]
            self.update_boxes()

    def save(self):
        if self.frozen is None:
            return
        count = len(self.objects)
        try:
            if self.saved:
                update_example_labels(self.saved_path, self.objects)
            else:
                save_example(self.mode, self.frozen, self.objects)
        except (OSError, RuntimeError) as error:
            self.status.set(f"Could not save the frame: {error}")
            return
        if self.saved:
            self.saved_objects = tuple(self.objects)
            self.finish_saved_edit()
            self.gallery.refresh()
            self.show_view_status()
            self.status.set(f"Saved {count} boxes for {self.saved_path.stem[:8]}.")
            return
        self.resume(confirm=False)
        self.gallery.refresh()
        self.status.set(f"Saved to {MODES[self.mode]} with {count} boxes.")

    def fit(self):
        if self.training:
            return
        try:
            self.training = subprocess.Popen(
                [sys.executable, "-u", "-m", "Vision.train", "fit"], cwd=DATA_DIR.parent,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as error:
            self.model_status.set(f"Could not start training: {error}")
            return
        self.clear_predictions()
        self.draw_boxes()
        self.model_status.set("Training on CPU…")
        self.update_controls()
        Thread(target=self.read_training, args=(self.training,), daemon=True).start()

    def read_training(self, process):
        with process.stdout:
            for line in process.stdout:
                if line.strip():
                    self.training_messages.put(line.strip())
        self.training_messages.put(process.wait())

    def poll_training(self):
        while True:
            try:
                message = self.training_messages.get_nowait()
            except Empty:
                return
            if isinstance(message, str):
                if not message.startswith("Saved "):
                    self.model_status.set(message)
            else:
                self.training = None
                self.update_controls()
                if message == 0:
                    self.predict_saved()
                    self.model_status.set(f"New model ready. {self.model_status.get()}")
                else:
                    self.model_status.set(f"Training did not finish. {self.model_status.get()}")

    def reset(self):
        if self.training or not CHECKPOINT.is_file():
            return
        if not messagebox.askyesno("Reset model", "Remove the trained model? Saved images and labels will stay.",
                                   parent=self.root):
            return
        try:
            reset_model()
        except (OSError, RuntimeError) as error:
            self.model_status.set(str(error))
            return
        self.clear_predictions()
        self.draw_boxes()
        self.update_controls()
        self.show_model_status()

    def close(self):
        if self.training:
            messagebox.showinfo("Training in progress", "Wait for training to finish before closing.",
                                parent=self.root)
        elif self.discard_frozen():
            self.root.destroy()


def label_frames(split, suggestions):
    cv2.setNumThreads(CPU_THREADS)
    names = load_classes()
    frames, messages = deque(maxlen=1), SimpleQueue()
    stopped = Event()
    root = tk.Tk()
    workspace = Workspace(root, split, names, frames, messages, suggestions)
    reader = Thread(target=read_camera, args=(frames, stopped, messages))
    reader.start()
    try:
        root.mainloop()
    finally:
        stopped.set()
        reader.join()
        workspace.executor.shutdown(cancel_futures=True)
