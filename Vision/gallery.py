"""Tk thumbnail sidebar for local training and test images."""

import tkinter as tk
from tkinter import ttk

import cv2

from .training_data import load_examples

FILTERS = {"All saved images": ("train", "val"), "Training images": ("train",),
           "Test images": ("val",)}
PAGE_SIZE = 10
THUMB_WIDTH = 96
THUMB_HEIGHT = 54


def photo_image(frame, width, height):
    resized = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return tk.PhotoImage(data=header + rgb.tobytes(), format="PPM")


class Gallery:
    def __init__(self, parent, names, on_select):
        self.names, self.on_select = names, on_select
        self.page = 0
        self.selected = None
        self.buttons = {}
        self.filter = tk.StringVar(value="All saved images")
        self.frame = ttk.Frame(parent, padding=(10, 6))
        ttk.Label(self.frame, text="Saved images", style="Heading.TLabel").pack(anchor="w")
        filters = ttk.Combobox(self.frame, state="readonly", textvariable=self.filter,
                               values=tuple(FILTERS), width=19)
        filters.pack(fill="x", pady=(5, 7))
        filters.bind("<<ComboboxSelected>>", self.filter_changed)
        self.thumbnails = ttk.Frame(self.frame)
        self.thumbnails.pack()
        # Reserve a full page even when the active filter has few or no examples.
        placeholder = tk.PhotoImage(width=THUMB_WIDTH, height=THUMB_HEIGHT)
        sample = ttk.Button(self.thumbnails, image=placeholder, text="✓ Train · 99 boxes\n00000000",
                            compound="top")
        self.thumbnails.configure(width=2 * (sample.winfo_reqwidth() + 4),
                                  height=(PAGE_SIZE // 2) * (sample.winfo_reqheight() + 4))
        sample.destroy()
        self.thumbnails.grid_propagate(False)
        self.navigation = ttk.Frame(self.frame)
        self.navigation.pack(fill="x", pady=6)
        self.previous = ttk.Button(self.navigation, text="<", width=3,
                                   command=lambda: self.turn_page(-1))
        self.previous.pack(side="left")
        self.next = ttk.Button(self.navigation, text=">", width=3,
                               command=lambda: self.turn_page(1))
        self.next.pack(side="right")
        self.count = ttk.Label(self.navigation)
        self.count.pack()
        self.refresh()

    def filter_changed(self, _event):
        self.page = 0
        self.refresh()

    def turn_page(self, direction):
        self.page += direction
        self.refresh()

    def select(self, path):
        self.selected = path
        for file, (button, caption) in self.buttons.items():
            button.configure(text=f"✓ {caption}" if file == path else caption)

    def refresh(self):
        examples = [(path, objects, split) for split in FILTERS[self.filter.get()]
                    for path, objects in load_examples(split, self.names)]
        examples.sort(key=lambda example: example[0].stat().st_mtime_ns, reverse=True)
        self.page = min(self.page, max(0, (len(examples) - 1) // PAGE_SIZE))
        start = self.page * PAGE_SIZE
        for widget in self.thumbnails.winfo_children():
            widget.destroy()
        self.buttons.clear()
        for index, (path, objects, split) in enumerate(examples[start:start + PAGE_SIZE]):
            frame = cv2.imread(str(path))
            if frame is None:
                continue
            image = photo_image(frame, THUMB_WIDTH, THUMB_HEIGHT)
            label = "Train" if split == "train" else "Test"
            caption = f"{label} · {len(objects)} boxes\n{path.stem[:8]}"
            button = ttk.Button(
                self.thumbnails, image=image, compound="top",
                command=lambda file=path, boxes=objects, group=split: self.on_select(file, boxes, group),
            )
            button.thumbnail = image
            self.buttons[path] = button, caption
            button.grid(row=index // 2, column=index % 2, padx=2, pady=2, sticky="ew")
        self.select(self.selected)
        self.count.configure(text=f"{start + 1}–{min(start + PAGE_SIZE, len(examples))} / {len(examples)}"
                             if examples else "No saved images")
        self.previous.configure(state="normal" if self.page else "disabled")
        self.next.configure(state="normal" if start + PAGE_SIZE < len(examples) else "disabled")
