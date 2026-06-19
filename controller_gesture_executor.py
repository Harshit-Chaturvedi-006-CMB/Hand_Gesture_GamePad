import cv2
import mediapipe as mp
import yaml
import time
import threading
import queue
import sys
import vgamepad as vg
import subprocess

# --- Setup and Initialization ---

# 1. Load Configuration
try:
    with open('controller_gestures.yaml', 'r') as file:
        CONFIG = yaml.safe_load(file)
except FileNotFoundError:
    print("FATAL: controller_gestures.yaml not found. Please create the YAML file.")
    sys.exit()

# 2. Defensive Initialization (Ensure sections are dicts, not None)
if CONFIG is None:
    CONFIG = {}
CONFIG['SINGLE_HAND_COMMANDS'] = CONFIG.get('SINGLE_HAND_COMMANDS') or {}
CONFIG['COMBO_HAND_COMMANDS'] = CONFIG.get('COMBO_HAND_COMMANDS') or {}
CONFIG['HEAD_COMMANDS'] = CONFIG.get('HEAD_COMMANDS') or {}

# 3. Global and Library Setup
GLOBAL_MIN_TIMEOUT = CONFIG.get('COMMAND_TIMEOUT_MS', 50) / 1000.0

mp_drawing = mp.solutions.drawing_utils
mp_hands = mp.solutions.hands.Hands(
    static_image_mode=False,
    max_num_hands=2,
    min_detection_confidence=0.7,
    min_tracking_confidence=0.5
)
mp_face = mp.solutions.face_mesh.FaceMesh(
    min_detection_confidence=0.7,
    min_tracking_confidence=0.5
)

# Initialize the VIRTUAL GAMEPAD (Using Xbox 360 standard for best compatibility)
gamepad = vg.VX360Gamepad() 
print("INFO: Virtual XBox 360 Gamepad initialized.")

cap = cv2.VideoCapture(0) # *** CHANGE 0 TO 1 OR 2 IF YOUR CAMERA DOES NOT OPEN ***
if not cap.isOpened():
    print("FATAL ERROR: Failed to open video capture device.")
    sys.exit()

# Setup input queue and thread for non-blocking console input
input_queue = queue.Queue()
class InputThread(threading.Thread):
    def __init__(self, input_queue):
        super().__init__()
        self.input_queue = input_queue
        self.daemon = True
    def run(self):
        while True:
            try: self.input_queue.put(input().strip().lower())
            except EOFError: break
input_thread = InputThread(input_queue); input_thread.start()


# --- GLOBAL STATE AND MAPPINGS ---
is_execution_paused = False
last_command_time = time.time() 
last_pause_toggle_time = time.time()

# Mapping for Vgamepad buttons (XInput)
# --- FIX APPLIED: Using the suggested XUSB_GAMEPAD_ prefix ---
GAMEPAD_BUTTON_MAP = {
    'A_BUTTON': vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
    'B_BUTTON': vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
    'X_BUTTON': vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
    'Y_BUTTON': vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
    'LEFT_SHOULDER': vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
    'RIGHT_SHOULDER': vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
    'LEFT_THUMB': vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
    'RIGHT_THUMB': vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
    'START': vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
    'BACK': vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
    'D_UP': vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
    'D_DOWN': vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
    'D_LEFT': vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
    'D_RIGHT': vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
    # Triggers are handled separately, as they use analog values (0 to 255)
    'LEFT_TRIGGER': 'LEFT_TRIGGER',
    'RIGHT_TRIGGER': 'RIGHT_TRIGGER',
}


# --- Core Detection Functions (Same as previous script) ---
def is_finger_extended(landmarks, tip_id, pip_id):
    """Checks if a finger is extended based on landmark positions."""
    return landmarks[tip_id].y < landmarks[pip_id].y

def get_hand_gesture(landmarks):
    """Analyzes landmarks to return a distinct gesture name."""
    if not landmarks: return "UNKNOWN"
    lms = landmarks.landmark
    
    extended = {
        'thumb': lms[4].x < lms[3].x, 
        'index': is_finger_extended(lms, 8, 6),
        'middle': is_finger_extended(lms, 12, 10),
        'ring': is_finger_extended(lms, 16, 14),
        'pinky': is_finger_extended(lms, 20, 18),
    }

    if extended['thumb'] and not extended['index'] and not extended['middle']: return "THUMBS_UP"
    if extended['index'] and not extended['thumb'] and not extended['middle']: return "INDEX_UP"
    if sum(extended.values()) >= 4: return "OPEN_PALM"
    if sum(extended.values()) == 0: return "FIST"
    return "UNKNOWN"

def get_head_movement(face_landmarks):
    """Detects Roll (TILT) and Yaw (LOOK)."""
    if not face_landmarks: return "NONE"
    lms = face_landmarks.landmark
    left_ear_x, right_ear_x, nose_x = lms[234].x, lms[454].x, lms[1].x
    YAW_THRESHOLD = 0.08
    dist_nose_left_ear, dist_nose_right_ear = abs(nose_x - left_ear_x), abs(nose_x - right_ear_x)
    if (dist_nose_left_ear - dist_nose_right_ear) > YAW_THRESHOLD: return "LOOK_LEFT"
    elif (dist_nose_right_ear - dist_nose_left_ear) > YAW_THRESHOLD: return "LOOK_RIGHT"
    
    TILT_THRESHOLD = 0.05
    right_eye_y, left_eye_y = lms[133].y, lms[359].y
    if (right_eye_y - left_eye_y) > TILT_THRESHOLD: return "TILT_LEFT"
    elif (left_eye_y - right_eye_y) > TILT_THRESHOLD: return "TILT_RIGHT"
    
    NEUTRAL_THRESHOLD = 0.04
    if abs(dist_nose_left_ear - dist_nose_right_ear) < NEUTRAL_THRESHOLD and abs(right_eye_y - left_eye_y) < NEUTRAL_THRESHOLD:
        return "NEUTRAL"
    return "NONE"


# --- Command Execution Function (NEW) ---

def execute_command(command_config):
    global is_execution_paused, last_pause_toggle_time

    action_type = command_config['type']
    action_value = command_config['value']
    
    # 1. PAUSE TOGGLE LOGIC
    if action_type == 'pause_toggle' and action_value == 'toggle':
        toggle_timeout = command_config.get('timeout_ms', 500) / 1000.0
        if (time.time() - last_pause_toggle_time) > toggle_timeout:
            is_execution_paused = not is_execution_paused
            last_pause_toggle_time = time.time()
            print(f"[{time.time():.2f}] EXECUTION {'PAUSED' if is_execution_paused else 'RESUMED'}")
            return True
        return False
        
    # 2. GAMEPAD ACTION LOGIC
    if action_type == 'gamepad_press':
        button_code = GAMEPAD_BUTTON_MAP.get(action_value)
        
        if button_code is None:
            print(f"ERROR: Unknown gamepad button value: '{action_value}'")
            return False
            
        # Determine duration based on command timeout
        duration = command_config.get('timeout_ms', 50) / 1000.0 * 0.5 # Execute for 50% of debounce time
        
        # Triggers (Analog)
        if button_code == 'LEFT_TRIGGER':
            gamepad.set_left_trigger(value=255) # Max press (0-255)
            gamepad.update()
            time.sleep(duration)
            gamepad.set_left_trigger(value=0)
            gamepad.update()
            print(f"[{time.time():.2f}] Executed: LEFT_TRIGGER (Analog)")
        elif button_code == 'RIGHT_TRIGGER':
            gamepad.set_right_trigger(value=255) # Max press (0-255)
            gamepad.update()
            time.sleep(duration)
            gamepad.set_right_trigger(value=0)
            gamepad.update()
            print(f"[{time.time():.2f}] Executed: RIGHT_TRIGGER (Analog)")
        
        # Buttons and D-Pad (Digital)
        else:
            gamepad.press_button(button=button_code)
            gamepad.update()
            time.sleep(duration)
            gamepad.release_button(button=button_code)
            gamepad.update()
            print(f"[{time.time():.2f}] Executed: Gamepad Button '{action_value}'")
            
        return True
    
    # Placeholder for non-controller actions (e.g., links, scripts)
    elif action_type == 'link':
        subprocess.Popen(['powershell', '-c', f'start {action_value}'])
        print(f"[{time.time():.2f}] Executed: Link '{action_value}'")
        return True
    elif action_type == 'script':
        try:
            subprocess.Popen(['python', action_value])
            print(f"[{time.time():.2f}] Executed: Script '{action_value}'")
        except FileNotFoundError:
            print(f"ERROR: Script not found at {action_value}")
            return False
        
    return False


def prompt_and_save_command(gesture_label, current_hand_side):
    """Simplified prompt for controller script, focusing on gamepad_press."""
    global CONFIG
    
    if gesture_label in ["UNKNOWN", "NONE", "NEUTRAL"]:
        print("Please hold a recognizable gesture to assign a command.")
        return

    print(f"\n--- Assigning command for GESTURE: {gesture_label} ({current_hand_side} Hand) ---")
    print("Available types: gamepad_press, pause_toggle (Value: 'toggle'), link, script")
    print(f"Available Gamepad Values: {list(GAMEPAD_BUTTON_MAP.keys())}")
    
    action_type = input("Enter command type (default: gamepad_press): ").lower() or 'gamepad_press'
    
    value = None
    if action_type == 'gamepad_press':
        value = input("Enter Gamepad Value (e.g., 'A_BUTTON', 'RIGHT_TRIGGER'): ")
    elif action_type == 'pause_toggle':
        value = 'toggle'
    elif action_type == 'link':
        value = input("Enter URL (e.g., 'https://google.com'): ")
    elif action_type == 'script':
        value = input("Enter full path to Python script: ")
    else:
        print("Invalid command type. Assignment cancelled.")
        return

    default_timeout = CONFIG.get('COMMAND_TIMEOUT_MS', 50)
    timeout_ms = input(f"Enter command timeout in ms (default is {default_timeout}): ")
    try:
        timeout_ms = int(timeout_ms)
        if timeout_ms < 10: raise ValueError
    except ValueError:
        timeout_ms = default_timeout
        
    new_command = {'type': action_type, 'value': value, 'timeout_ms': timeout_ms}
    
    # Determine where to save the command (using robust CONFIG structure)
    if current_hand_side == 'NO_FACE': 
        CONFIG['HEAD_COMMANDS']['NO_FACE_DETECTED'] = new_command
        final_label = 'NO_FACE_DETECTED'
    elif gesture_label.startswith(('TILT_', 'NOD_', 'LOOK_', 'NEUTRAL')):
        CONFIG['HEAD_COMMANDS'][gesture_label] = new_command
        final_label = gesture_label
    elif current_hand_side == 'LEFT_RIGHT':
         print("WARNING: Combos must be defined manually in controller_gestures.yaml.")
         final_label = "COMBO_TO_BE_MANUALLY_DEFINED"
    else:
        final_label = f"{current_hand_side.upper()}_{gesture_label}"
        CONFIG['SINGLE_HAND_COMMANDS'][final_label] = new_command
        
    with open('controller_gestures.yaml', 'w') as file:
        yaml.dump(CONFIG, file, default_flow_style=False)
        
    print(f"SUCCESS! Command for {final_label} saved.")


# --- Main Loop ---

print("\n--- CONTROLLER GESTURE EXECUTOR Running ---")
print("Press 'q' in the video window to quit. Type 'add' in the console to configure.")

while cap.isOpened():
    # --- NON-BLOCKING INPUT CHECK ---
    try:
        user_input = input_queue.get_nowait()
        if user_input == 'q': break
        elif user_input == 'add':
            print("\n!!! VIDEO PAUSED FOR ASSIGNMENT - Check Console !!!")
            # Determine active gesture/side for prompt
            if face_results.multi_face_landmarks is None:
                active_gesture = 'NO_FACE_DETECTED'
                side = 'NO_FACE'
            elif 'RIGHT' in current_gestures and current_gestures['RIGHT'] != 'UNKNOWN':
                active_gesture = current_gestures['RIGHT']
                side = 'RIGHT'
            elif 'LEFT' in current_gestures and current_gestures['LEFT'] != 'UNKNOWN':
                active_gesture = current_gestures['LEFT']
                side = 'LEFT'
            elif head_gesture != 'NONE':
                active_gesture = head_gesture
                side = 'HEAD'
            else:
                active_gesture = "NONE"
                side = "NONE"
            
            prompt_and_save_command(active_gesture, side)
            print("!!! RESUMING VIDEO STREAM !!!")
    except queue.Empty: pass

    # --- Video and Gesture Processing ---
    success, image = cap.read()
    if not success: continue

    image = cv2.flip(image, 1) 
    image.flags.writeable = False; image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    hand_results = mp_hands.process(image)
    face_results = mp_face.process(image)
    image.flags.writeable = True; image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)

    current_gestures = {}; commands_to_execute = [] 
    
    # 1. Hand Detection and Drawing (updates current_gestures)
    if hand_results.multi_hand_landmarks:
        for hand_landmarks, handedness in zip(hand_results.multi_hand_landmarks, hand_results.multi_handedness):
            hand_label = handedness.classification[0].label.upper() 
            gesture_name = get_hand_gesture(hand_landmarks)
            current_gestures[hand_label] = gesture_name
            
            mp_drawing.draw_landmarks(image, hand_landmarks, mp.solutions.hands.HAND_CONNECTIONS) 
            cv2.putText(image, f'{hand_label}: {gesture_name}', (int(hand_landmarks.landmark[0].x * image.shape[1]), int(hand_landmarks.landmark[0].y * image.shape[0]) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

    # 2. Head Movement Detection and Drawing
    head_gesture = "NONE"
    if face_results.multi_face_landmarks:
        head_gesture = get_head_movement(face_results.multi_face_landmarks[0])
        mp_drawing.draw_landmarks(image=image, landmark_list=face_results.multi_face_landmarks[0], connections=mp.solutions.face_mesh.FACEMESH_CONTOURS)
        cv2.putText(image, f'Head: {head_gesture}', (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
    
    # Update active_gesture for the 'add' prompt (needs improvement for prompt context)
    # This section is mostly for debugging the 'add' logic.

    # --- 3. Command Execution and Debounce ---
    
    # 3.1 PRIORITY: PAUSE/RESUME TOGGLE
    if 'RIGHT' in current_gestures and current_gestures['RIGHT'] == 'OPEN_PALM':
        toggle_cmd = CONFIG['SINGLE_HAND_COMMANDS'].get('RIGHT_HAND_OPEN_PALM')
        if toggle_cmd: commands_to_execute.append(toggle_cmd)
    
    if is_execution_paused and not any(cmd.get('type') == 'pause_toggle' for cmd in commands_to_execute):
        cv2.putText(image, "EXECUTION PAUSED", (image.shape[1] // 2 - 150, image.shape[0] // 2), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 3)
        cv2.imshow('CONTROLLER EXECUTOR', image)
        if cv2.waitKey(5) & 0xFF == ord('q'): break
        continue
    
    # 3.2 Check for No Face Detected
    if face_results.multi_face_landmarks is None:
        no_face_cmd = CONFIG['HEAD_COMMANDS'].get('NO_FACE_DETECTED')
        if no_face_cmd: commands_to_execute.append(no_face_cmd)

    # 3.3 Check for Combo Commands
    if 'LEFT' in current_gestures and 'RIGHT' in current_gestures:
        combo_label = f"{current_gestures['LEFT']}_{current_gestures['RIGHT']}"
        combo_cmd = CONFIG['COMBO_HAND_COMMANDS'].get(combo_label)
        if combo_cmd: commands_to_execute.append(combo_cmd)

    # 3.4 Check for Head Commands
    if head_gesture in CONFIG['HEAD_COMMANDS'] and head_gesture not in ["NONE", "NEUTRAL"]:
        head_cmd = CONFIG['HEAD_COMMANDS'].get(head_gesture)
        if head_cmd: commands_to_execute.append(head_cmd)

    # 3.5 Check for Single Hand Commands (Parallel Execution)
    for hand_side, gesture_name in current_gestures.items():
        single_label = f"{hand_side}_{gesture_name}"
        single_cmd = CONFIG['SINGLE_HAND_COMMANDS'].get(single_label)
        if single_cmd and single_cmd.get('type') != 'pause_toggle': commands_to_execute.append(single_cmd)

    # 4. EXECUTE ALL DETECTED COMMANDS
    for command in {frozenset(cmd.items()) for cmd in commands_to_execute}:
        cmd_dict = dict(command)
        command_timeout_ms = cmd_dict.get('timeout_ms', CONFIG.get('COMMAND_TIMEOUT_MS', 50))
        
        if (time.time() - last_command_time) > (command_timeout_ms / 1000.0):
            if execute_command(cmd_dict):
                last_command_time = time.time() # Reset timer upon execution

    # Display the feed
    cv2.imshow('CONTROLLER EXECUTOR', image)
    
    if cv2.waitKey(5) & 0xFF == ord('q'): break

cap.release()
cv2.destroyAllWindows()