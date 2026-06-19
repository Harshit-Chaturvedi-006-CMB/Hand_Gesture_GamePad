# Hand Gesture GamePad

A local Python-based gesture controller that converts hand and head movements into gamepad actions and application commands.

This project uses MediaPipe for hand and face landmark detection, OpenCV for camera capture, and configurable mappings to drive either a virtual Xbox 360 gamepad or keyboard/browser actions.

---

## Project Overview

The repository contains two main scripts:

- `controller_gesture_executor.py`
  - Executes virtual gamepad commands via `vgamepad`.
  - Designed for gesture-driven gamepad input.
  - Uses a YAML configuration file named `controller_gestures.yaml`.

- `gesture_configurator.py`
  - Enables on-the-fly gesture assignment for keyboard shortcuts, browser links, and Python scripts.
  - Uses `pyautogui` for key presses and `webbrowser` / `subprocess` for command execution.
  - Uses a YAML configuration file named `gestures.yaml`.

---

## Key Concepts and Approaches

### Gesture detection

The system detects simple hand gestures using MediaPipe hand landmarks:

- `THUMBS_UP`
- `INDEX_UP`
- `OPEN_PALM`
- `FIST`
- `UNKNOWN`

The gesture logic is based on whether each finger tip is above its corresponding PIP joint.

### Head movement detection

Face landmarks from MediaPipe FaceMesh are used to infer head movement:

- `LOOK_LEFT` / `LOOK_RIGHT` via relative nose/ear x positions
- `TILT_LEFT` / `TILT_RIGHT` via eye vertical position difference
- `NEUTRAL` when the head is centered
- `NONE` when no clear action is detected

### Command mapping

Configuration is stored in YAML and organized into sections:

- `SINGLE_HAND_COMMANDS`
- `COMBO_HAND_COMMANDS`
- `HEAD_COMMANDS`

Each mapped gesture contains:

- `type` — the kind of command to execute
- `value` — key, button, link, or script target
- `timeout_ms` — debounce / press duration

### Execution modes

`controller_gesture_executor.py` is optimized to send gamepad input through a virtual Xbox 360 controller.

`gesture_configurator.py` is optimized for more general automation commands such as keyboard shortcuts, combos, opening links, and launching scripts.

---

## Dependencies

Install the required packages with pip.

For `controller_gesture_executor.py`:

```bash
pip install opencv-python mediapipe pyyaml vgamepad
```

For `gesture_configurator.py`:

```bash
pip install opencv-python mediapipe pyyaml pyautogui numpy
```

If you want both scripts, install them together:

```bash
pip install opencv-python mediapipe pyyaml vgamepad pyautogui numpy
```

> On Windows, `vgamepad` may require a driver or special runtime. Make sure the package installs cleanly and that you have the appropriate permissions.

---

## Setup

1. Clone or copy the project into a local folder.
2. Open a terminal in the project root.
3. Install the dependencies described above.
4. Create the YAML configuration files if they do not already exist.
5. Connect a webcam or camera device.

If your camera does not open with index `0`, change this line in either script:

```python
cap = cv2.VideoCapture(0)
```

to `1`, `2`, or the correct device index.

---

## Usage

### Run the virtual gamepad executor

```bash
python controller_gesture_executor.py
```

This script reads `controller_gestures.yaml` and sends input through a virtual Xbox 360 gamepad.

### Run the gesture configurator

```bash
python gesture_configurator.py
```

This script reads `gestures.yaml` and lets you assign gesture actions interactively.

---

## Configuration Files

### Example `controller_gestures.yaml`

```yaml
COMMAND_TIMEOUT_MS: 50
SINGLE_HAND_COMMANDS:
  LEFT_THUMBS_UP:
    type: gamepad_press
    value: A_BUTTON
    timeout_ms: 80
  RIGHT_THUMBS_UP:
    type: gamepad_press
    value: B_BUTTON
    timeout_ms: 80
  LEFT_OPEN_PALM:
    type: pause_toggle
    value: toggle
    timeout_ms: 500
HEAD_COMMANDS:
  LOOK_LEFT:
    type: gamepad_press
    value: D_LEFT
    timeout_ms: 50
  LOOK_RIGHT:
    type: gamepad_press
    value: D_RIGHT
    timeout_ms: 50
  NEUTRAL:
    type: gamepad_press
    value: X_BUTTON
    timeout_ms: 50
COMBO_HAND_COMMANDS: {}
```

Supported gamepad button values:

- `A_BUTTON`
- `B_BUTTON`
- `X_BUTTON`
- `Y_BUTTON`
- `LEFT_SHOULDER`
- `RIGHT_SHOULDER`
- `LEFT_THUMB`
- `RIGHT_THUMB`
- `START`
- `BACK`
- `D_UP`
- `D_DOWN`
- `D_LEFT`
- `D_RIGHT`
- `LEFT_TRIGGER`
- `RIGHT_TRIGGER`

### Example `gestures.yaml`

```yaml
COMMAND_TIMEOUT_MS: 50
SINGLE_HAND_COMMANDS:
  LEFT_THUMBS_UP:
    type: key_press
    value: space
    timeout_ms: 60
  RIGHT_INDEX_UP:
    type: combo_key
    value: [ctrl, c]
    timeout_ms: 80
HEAD_COMMANDS:
  LOOK_LEFT:
    type: link
    value: https://google.com
    timeout_ms: 100
  TILT_RIGHT:
    type: script
    value: C:/scripts/open_app.py
    timeout_ms: 100
COMBO_HAND_COMMANDS: {}
```

Supported action types:

- `key_press`
- `combo_key`
- `link`
- `script`
- `pause_toggle`

---

## Gesture Categories

### Single-hand gestures

The code currently detects and labels gestures by hand side and pose, such as:

- `LEFT_THUMBS_UP`
- `RIGHT_THUMBS_UP`
- `LEFT_INDEX_UP`
- `RIGHT_INDEX_UP`
- `LEFT_OPEN_PALM`
- `RIGHT_OPEN_PALM`
- `LEFT_FIST`
- `RIGHT_FIST`

### Head gestures

Supported head gestures are:

- `LOOK_LEFT`
- `LOOK_RIGHT`
- `TILT_LEFT`
- `TILT_RIGHT`
- `NEUTRAL`
- `NO_FACE_DETECTED`

### Combo gestures

The code includes support for `COMBO_HAND_COMMANDS`, though actual combo detection is currently intended to be defined manually in configuration.

---

## Advanced Notes

- `controller_gesture_executor.py` is built around `vgamepad` and provides realistic Xbox controller input to Windows applications.
- `gesture_configurator.py` is more general-purpose and can open URLs or launch Python scripts.
- Both scripts use a background thread for console input so the detection loop stays responsive.
- Timing is managed with `timeout_ms` to prevent commands from firing continuously.

---

## Troubleshooting

- If the camera fails to open, test the camera index and Windows permissions.
- If MediaPipe fails, confirm the `mediapipe` package is installed and compatible with your Python version.
- If `vgamepad` does not work, verify driver support and that the virtual Xbox controller is recognized by your system.
- If YAML parsing fails, ensure the configuration file exists and is valid YAML.

---

## Recommendations

- Start with one gesture mapped to a simple action before expanding the configuration.
- Use the `pause_toggle` command to safely stop/resume gesture execution while you adjust or test.
- Keep gesture names consistent between the YAML and the code’s recognized labels.

---

