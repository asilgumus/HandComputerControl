# Hand Gesture Detection and Control Project

This project implements a real-time hand gesture recognition system using Python, OpenCV, and MediaPipe. It detects various hand gestures and uses them for interactive control on the computer, such as volume adjustment and triggering web actions.

---

## Features

- Real-time hand gesture detection using webcam input.
- Recognition of individual finger states (thumb, index, middle, ring, pinky) and combinations.
- Gesture identification includes:
  - Fist (all fingers closed)
  - Open fingers or specific fingers open (e.g. thumb and middle finger)
  - Instagram gesture (ring finger and thumb open, others closed)
- Volume control using pinch gestures (thumb and index finger distance) on Windows OS.
- Opening YouTube by holding a fist gesture for a certain duration.
- Opening Instagram by performing a quick fist/ clench gesture.
- Visual feedback via OpenCV window showing detected hand landmarks and gesture names.
- Face landmark detection to filter out gestures when the hand is too close to the face.
- Gesture cooldowns and stable detection to avoid flickering or false positives.

---

## How It Works / Design

- Utilizes [MediaPipe Hands](https://google.github.io/mediapipe/solutions/hands) and [MediaPipe GestureRecognizer](https://google.github.io/mediapipe/solutions/gesture_recognizer) for hand landmark detection.
- Hand landmarks are analyzed to determine finger states (open/closed) based on relative landmark positions.
- Gestures are classified depending on which fingers are extended or clenched.
- The pinch gesture (distance between thumb and index finger) is used to control the system audio volume dynamically (only supported on Windows).
- Face landmarks (chin position) are used to exclude unintended gestures when the hand is near the face, increasing robustness.
- Gesture activation includes cooldown times and debounce logic to prevent rapid toggle and jitter.
- When specific gestures are detected persistently or quickly (like a quick clench or a hold), corresponding actions are triggered such as opening YouTube or Instagram URLs via the system browser.
- OpenCV displays the video feed live with annotated hand landmarks and recognized gesture labels.

---

## Requirements

- Python 3.7+
- OpenCV (`opencv-python`)
- MediaPipe (`mediapipe`)
- NumPy (`numpy`)
- For Windows volume control:
  - pycaw (Python Core Audio Windows Library)
  - comtypes

---

## Installation

Install the required packages via pip:

```bash
pip install opencv-python mediapipe numpy
```

For Windows audio control features, also install:

```bash
pip install pycaw comtypes
```

---

## Usage

Run the main control script using Python:

```bash
python model.py
```

The webcam will open and start detecting your hand gestures. The following controls are supported:

- Hold a **fist** gesture (all fingers closed) for about 0.4 seconds to open YouTube in your browser.
- Perform a **quick fist clench** gesture to open Instagram.
- Use the **pinch gesture** (thumb and index finger distance) to control the system volume dynamically (Windows only).
- The video window displays real-time hand landmarks and recognized gesture names.
- Press **'q'** to quit the program.

---

## Notes

- The program requires access to a webcam.
- Volume control is currently implemented only for Windows OS.
- The program uses cooldown and distance thresholds for stable gesture detection.
- For best results, ensure good lighting and a visible hand region in front of the camera.

---

## File Overview

- `model.py`: Advanced gesture recognition and control with MediaPipe GestureRecognizer, face mesh filtering, and system actions (volume, opening URLs).
- `gesture_recognizer.task`: MediaPipe task model file used by `model.py`.

---

This project demonstrates how to combine computer vision with real-time interaction using hand gestures for practical desktop control commands.
