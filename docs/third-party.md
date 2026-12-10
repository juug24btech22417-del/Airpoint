# Third-party notices

Airpoint's own source code is MIT licensed (see `LICENSE`). It depends on the
following projects, which keep their own licenses.

| Component | License | Notes |
|---|---|---|
| MediaPipe (Google) | Apache 2.0 | Hand and Face Landmarker Tasks. Model files are downloaded from Google's public MediaPipe model storage. |
| MediaPipe model assets | Apache 2.0 | `hand_landmarker.task`, `face_landmarker.task` (float16 v1). Not committed to git. |
| OpenCV (`opencv-python`, pulled in with `opencv-contrib-python` by MediaPipe) | Apache 2.0 | Camera capture and image conversion. |
| NumPy | BSD-3-Clause | Array maths. |
| PySide6 / Qt for Python | LGPL-3.0 (Qt itself LGPLv3/GPLv3/commercial) | GUI. Redistributing a PyInstaller build means shipping the Qt libraries under LGPL terms; keep the license texts with the installer. |
| pytest, pytest-qt | MIT | Test only. |
| Inno Setup | Inno Setup License (free) | Installer, not linked into the product. |

## One Euro filter

The `OneEuroFilter` in `airpoint/cursor/smoothing.py` is an independent
implementation of the method published by G. Casiez, N. Roussel and D. Vogel in
"1€ Filter: A Simple Speed-based Low-pass Filter for Noisy Input in Interactive
Systems" (CHI 2012). It is written from the paper, not copied from a library.

## Word list

`assets/words_common.txt` is a short list of common English words assembled for
this project. It contains no third-party dictionary content.
