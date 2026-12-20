# Camera vision prototype

From the repository root, using the Python environment you want to run in:

```powershell
python -m pip install -r Vision/requirements.txt
```

Set the camera URL in `localdata/vision.ini`:

```ini
[camera]
rtsp_url = rtsp://USER:PASSWORD@CAMERA_IP:554/ch1
```

`Vision/config.py` points to the Git-ignored `localdata` folder. Keep camera
credentials and saved frames there. The first run downloads the MobileNet-SSD
model into `localdata/models/`; detection runs locally on the CPU.

```powershell
python -m Vision.detect            # Live preview; press Q or Esc to quit
python -m Vision.detect --snapshot # Save one annotated frame under localdata/
```

The live preview saves no images. It displays new video frames while detection
runs separately, at most twice a second on a 300 × 300 input. To reduce CPU
use further, lower `DETECTIONS_PER_SECOND` in `Vision/config.py`. The model can
recognize common objects such as people, dogs, cats, and bicycles. It does not
send commands to the robot.

Snapshot mode saves the full frame as `localdata/vision_snapshot.jpg`. Object
labels and confidence scores appear on a dark background inside each bounding
box. It prints the number of boxes drawn, which can be zero.

## Train on household objects

Install the CPU training dependencies in the same environment as OpenCV:

```powershell
python -m pip install -r Vision/training-requirements.txt
```

Open the workspace:

```powershell
python -m Vision.train app
```

1. In **Training**, click **Freeze frame** to pause on a useful camera view.
   Review the suggested boxes, or pick a class and drag to draw a new box.
   Select a box in the list to relabel or delete it. **Save reviewed frame**
   saves the image and its boxes.
2. On a separate drive, switch to **Test Images** and label held-out frames
   the same way. Test frames are used for evaluation only. Include some empty
   frames to check for false positives.
3. Click **Train model**. Progress and the validation result appear at the
   bottom of the window. Training starts with public pretrained weights.
4. Switch to **Trained View** to try the saved model on live video or a saved
   picture. On a saved picture, blue boxes are your labels and green boxes are
   the model's predictions.

The **Saved images** sidebar is available in every mode. Click a thumbnail to
open it, or use **Back to live** to return to the camera. A saved image stays
selected when you switch modes, so you can compare the same test image in
**Test Images** and **Trained View**. The selected thumbnail has a check mark,
and its short ID appears above the image.

To correct a saved annotation, open the thumbnail in **Training** or **Test
Images**, choose **Edit saved labels**, and then **Save label changes**.
This updates the labels on the original example without duplicating the photo.
**Trained View** is read-only.

Use one tight box per object instance. A picture can have several boxes with
the same label or different labels. For example, draw two `shoe` boxes around
two separate shoes, rather than drawing two boxes around one shoe.

The starting classes are `shoe`, `toy`, `chair`, and `person`. The labeler
creates `localdata/training/classes.txt` on its first run; edit this file to
choose your classes before collecting frames. Keep any names already used in
saved annotations. The labeler does not label floors or walls as surfaces.
Use `python -m Vision.train label --no-suggestions` if you want to open the
workspace without automatic box suggestions.

**Reset model** removes the trained checkpoint and keeps your labeled frames.
The same train, preview, and reset actions are also available from PowerShell:

```powershell
python -m Vision.train fit --epochs 8
python -m Vision.detect --trained
python -m Vision.train reset-model
```

This deletes `localdata/training/trained_model.pt` and keeps your labeled
frames and pretrained weights. Every `fit` starts from the public pretrained
weights. Camera frames, labels, and checkpoints stay under Git-ignored
`localdata/`. Camera frames are not uploaded for labeling or training.

## Learn a specific floor

```powershell
python -m Vision.floor
```

1. Move the camera by hand and click **Freeze frame** when you have a good view.
2. Paint **My floor** (blue) on a few clear patches of your floor. Paint
   **Not my floor** (red) on nearby rugs, walls, furniture, or other surfaces.
   You can leave most of the picture unpainted. Use **Erase** or **Undo stroke**
   to correct a mark.
3. Click **Save corrections**. Repeat in a few different places and lighting
   conditions, then click **Train floor model**.
4. Look for the green overlay on live video. Freeze a view where it gets
   something wrong, paint the missed floor or the incorrectly highlighted
   surface, save, and train again.

The CPU model learns from color and local texture, not from where a patch sits
in the image. It starts with no training examples and needs no pretrained model
download. Only frames you save and their painted masks go into
`localdata/floor/examples/`; the model is stored in `localdata/floor/floor_model.xml`.
**Reset floor model** removes the model but keeps the corrections. The overlay
shows what resembles your floor; the app does not drive the robot.
