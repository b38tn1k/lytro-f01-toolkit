# First run on Linux

This fork adds an English photo editor and an experimental USB reader for the first-generation 8 GB Lytro. It was tested on x86-64 Linux with Python 3.12 and firmware 1.2.2. The original macOS camera bridge is separate. Use the terminal for USB transfers in this fork.

From the repository root, create a Python environment and start the local editor.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r codigo/requirements.txt
.venv/bin/python codigo/interface.py --porta 18765
```

Open [the local editor](http://127.0.0.1:18765/) if the browser does not open automatically. Keep this terminal open. Use Ctrl+C to stop the server.

## Copy a photo

Connect the camera with a USB data cable and turn it on. In another terminal, from the same repository root, run one command.

```sh
./linux/lytro-import        # Last photo in the camera index
./linux/lytro-import --all  # All remaining photos
```

Linux must expose the camera as a SCSI generic device with read and write access for your account. The reader sends file requests and does not delete photos or update firmware. It uses the protocol documented in [Lyli](https://github.com/martin-pr/lyli/blob/master/lib/camera.cpp). The first transfer also copies about 1 GB of factory calibration frames. Keep the camera connected until the command finishes. Only the single-photo transfer and calibration were tested on hardware.

Refresh the gallery, select a photo and choose **Extract light field**. When processing finishes, drag the **Refocus** slider. For animation, draw an anchor around a sharp edge and choose **Orbit**. Generate a depth map before creating a point cloud. Video encoding requires FFmpeg.

Use a separate checkout for each camera. The reader records the camera identity locally and skips previously imported filenames. Back up your originals before reusing file numbers or resetting the camera. Keep the server on localhost and keep your photos, calibration files and camera identity private.
