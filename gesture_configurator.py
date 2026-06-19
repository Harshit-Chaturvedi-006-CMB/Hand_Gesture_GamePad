import cv2
import mediapipe as mp
import pyautogui
import yaml
import webbrowser
import subprocess
import time
import threading
import queue
import sys
import numpy as np

# --- Setup and Initialization ---
try:
    with open('gestures.yaml', 'r') as file:
        CONFIG = yaml.safe_load(file)
except FileNotFoundError:
    print("FATAL: gestures.yaml not found. Please create the YAML file.")
    sys.exit()

# === FIX START: Ensure all main configuration keys are dictionaries ===
# This prevents 'NoneType' errors if a section in YAML is empty or missing.
if CONFIG is None:
    CONFIG = {}
CONFIG['SINGLE_HAND_COMMANDS'] = CONFIG.get('SINGLE_HAND_COMMANDS') or {}
CONFIG['COMBO_HAND_COMMANDS'] = CONFIG.get('COMBO_HAND_COMMANDS') or {}
CONFIG['HEAD_COMMANDS'] = CONFIG.get('HEAD_COMMANDS') or {}
# === FIX END ===

# Global default timeout (used only if a specific gesture config lacks timeout_ms)
GLOBAL_MIN_TIMEOUT = CONFIG.get('COMMAND_TIMEOUT_MS', 50) / 1000.0

# Initialize MediaPipe solutions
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

cap = cv2.VideoCapture(0) # *** CHANGE 0 TO 1 OR 2 IF YOUR CAMERA DOES NOT OPEN ***
if not cap.isOpened():
    print("FATAL ERROR: Failed to open video capture device. Check index (0, 1, 2) and permissions.")
    sys.exit()

# Initialize queue and thread for non-blocking console input
input_queue = queue.Queue()

class InputThread(threading.Thread):
    """A thread that waits for console input without blocking the main loop."""
    def __init__(self, input_queue):
        super().__init__()
        self.input_queue = input_queue
        self.daemon = True
    def run(self):
        while True:
            try:
                user_input = input()
                self.input_queue.put(user_input.strip().lower())
            except EOFError:
                break
input_thread = InputThread(input_queue)
input_thread.start()


# --- GLOBAL EXECUTION STATE ---
is_execution_paused = False
last_command_time = time.time() # Stores the time of the last executed command (any command)
last_pause_toggle_time = time.time() # Stores the time of the last pause toggle
# -----------------------------


# --- Core Logic Functions ---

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
    
    # 

    if extended['thumb'] and not extended['index'] and not extended['middle']: return "THUMBS_UP"
    if extended['index'] and not extended['thumb'] and not extended['middle']: return "INDEX_UP"
    if sum(extended.values()) >= 4: return "OPEN_PALM"
    if sum(extended.values()) == 0: return "FIST"
    
    return "UNKNOWN"

def get_head_movement(face_landmarks):
    """Detects Roll (TILT), and Yaw (LOOK), and the NEUTRAL state."""
    if not face_landmarks: return "NONE"
    
    lms = face_landmarks.landmark
    
    # Landmarks for detection (normalized coordinates):
    # Tilt (Roll): Eye corners (133/359) Y-axis difference
    # Look (Yaw): Left/Right ear (234/454) vs Nose Tip (1) X-axis difference
    
    # 1. Yaw (LOOK LEFT/RIGHT) detection
    left_ear_x = lms[234].x
    right_ear_x = lms[454].x
    nose_x = lms[1].x
    YAW_THRESHOLD = 0.08
    
    dist_nose_left_ear = abs(nose_x - left_ear_x)
    dist_nose_right_ear = abs(nose_x - right_ear_x)
    
    if (dist_nose_left_ear - dist_nose_right_ear) > YAW_THRESHOLD: return "LOOK_LEFT"
    elif (dist_nose_right_ear - dist_nose_left_ear) > YAW_THRESHOLD: return "LOOK_RIGHT"
        
    # 2. Tilt (Roll) detection
    TILT_THRESHOLD = 0.05
    right_eye_y = lms[133].y
    left_eye_y = lms[359].y
    
    if (right_eye_y - left_eye_y) > TILT_THRESHOLD: return "TILT_LEFT"
    elif (left_eye_y - right_eye_y) > TILT_THRESHOLD: return "TILT_RIGHT"
    
    # 3. Equilibrium State
    NEUTRAL_THRESHOLD = 0.04
    if abs(dist_nose_left_ear - dist_nose_right_ear) < NEUTRAL_THRESHOLD and abs(right_eye_y - left_eye_y) < NEUTRAL_THRESHOLD:
        return "NEUTRAL"

    return "NONE"

def execute_command(command_config):
    global is_execution_paused, last_pause_toggle_time

    action_type = command_config['type']
    action_value = command_config['value']
    
    # --- PAUSE TOGGLE LOGIC ---
    if action_type == 'pause_toggle' and action_value == 'toggle':
        # Apply debounce to the toggle
        toggle_timeout = command_config.get('timeout_ms', 500) / 1000.0
        if (time.time() - last_pause_toggle_time) > toggle_timeout:
            is_execution_paused = not is_execution_paused
            last_pause_toggle_time = time.time()
            if is_execution_paused:
                print(f"[{time.time():.2f}] EXECUTION PAUSED (by OPEN_PALM)")
            else:
                print(f"[{time.time():.2f}] EXECUTION RESUMED (by OPEN_PALM)")
            return True # Return True to indicate execution occurred
        return False
        
    # --- Standard command execution ---
    if action_value == '':
        # print(f"[{time.time():.2f}] INFO: Gesture '{action_type}' detected but has no command value.")
        return False # Do not count as execution if value is blank
        
    if action_type == 'key_press':
        # New code using keyDown/keyUp for duration
        pyautogui.keyDown(action_value)
# Adjust this sleep duration if necessary (e.g., 0.05 seconds)
        time.sleep(0.01) 
        pyautogui.keyUp(action_value)
        print(f"[{time.time():.2f}] Executed: Key '{action_value}'")
    elif action_type == 'combo_key':
        # Ensure value is treated as an iterable sequence (list/tuple)
        if isinstance(action_value, str):
            # If loaded as a single string (e.g., 'alt+tab') split it. This is defensive.
            action_value = action_value.split('+') 
        pyautogui.hotkey(*action_value)
        print(f"[{time.time():.2f}] Executed: Combo Key '{'+'.join(action_value)}'")
    elif action_type == 'link':
        webbrowser.open(action_value)
        print(f"[{time.time():.2f}] Executed: Link '{action_value}'")
    elif action_type == 'script':
        try:
            subprocess.Popen(['python', action_value])
            print(f"[{time.time():.2f}] Executed: Script '{action_value}'")
        except FileNotFoundError:
            print(f"ERROR: Script not found at {action_value}")
    
    return True # Return True to indicate successful execution

def prompt_and_save_command(gesture_label, current_hand_side):
    """Interactive console prompt to assign a command, including dynamic timeout, and save it."""
    global CONFIG
    
    if gesture_label in ["UNKNOWN", "NONE", "NEUTRAL"]:
        print("Please hold a recognizable gesture to assign a command.")
        return

    print(f"\n--- Assigning command for GESTURE: {gesture_label} ({current_hand_side} Hand) ---")
    print("Available types: key_press, combo_key, link, script, pause_toggle (Value: 'toggle')")
    action_type = input("Enter command type: ").lower()
    
    value = None
    if action_type == 'key_press':
        value = input("Enter single key (e.g., 'space', 'enter', 'd' or leave blank): ")
    elif action_type == 'combo_key':
        value_str = input("Enter key combo (comma separated, e.g., 'alt, tab'): ")
        value = [k.strip() for k in value_str.split(',')]
    elif action_type == 'link':
        value = input("Enter URL (e.g., 'https://google.com'): ")
    elif action_type == 'script':
        value = input("Enter full path to Python script (e.g., 'C:/scripts/run.py'): ")
    elif action_type == 'pause_toggle':
        value = 'toggle'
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
        print(f"Invalid or empty timeout. Using default: {timeout_ms}ms")
        
    new_command = {'type': action_type, 'value': value, 'timeout_ms': timeout_ms}
    
    # Determine where to save the command in the YAML structure
    if current_hand_side == 'NO_FACE': 
        CONFIG['HEAD_COMMANDS']['NO_FACE_DETECTED'] = new_command
        final_label = 'NO_FACE_DETECTED'
    elif gesture_label.startswith(('TILT_', 'NOD_', 'LOOK_', 'NEUTRAL')):
        CONFIG['HEAD_COMMANDS'][gesture_label] = new_command
        final_label = gesture_label
    elif current_hand_side == 'LEFT_RIGHT':
         print("WARNING: Combos must be defined manually in gestures.yaml (e.g., INDEX_UP_THUMBS_UP).")
         final_label = "COMBO_TO_BE_MANUALLY_DEFINED"
    else:
        final_label = f"{current_hand_side.upper()}_{gesture_label}"
        CONFIG['SINGLE_HAND_COMMANDS'][final_label] = new_command
        
    # Save the updated configuration to YAML
    with open('gestures.yaml', 'w') as file:
        yaml.dump(CONFIG, file, default_flow_style=False)
        
    print(f"SUCCESS! Command for {final_label} saved.")


# --- Main Loop ---

print("\n--- Gesture Configurator Running ---")
print("Type 'add' in the console and press Enter to assign a new command.")
print("To assign an action for 'no face', press 'add' when your face is NOT in view.")
print("Use the RIGHT_HAND_OPEN_PALM gesture to PAUSE/RESUME execution.")
print("Press 'q' in the video window to quit.")

while cap.isOpened():
    # --- NON-BLOCKING INPUT CHECK ---
    try:
        user_input = input_queue.get_nowait()
        
        if user_input == 'q':
            break
        elif user_input == 'add':
            print("\n!!! VIDEO PAUSED FOR ASSIGNMENT - Check Console !!!")
            
            # Special case: check for No Face Detected to allow assignment
            if face_results.multi_face_landmarks is None:
                prompt_and_save_command('NO_FACE_DETECTED', 'NO_FACE')
            else:
                side = 'LEFT_RIGHT' if 'LEFT' in current_gestures and 'RIGHT' in current_gestures else active_hand_side
                prompt_and_save_command(active_gesture, side)
            
            print("!!! RESUMING VIDEO STREAM !!!")

    except queue.Empty:
        pass

    # --- Video and Gesture Processing ---
    success, image = cap.read()
    if not success: continue

    image = cv2.flip(image, 1) 
    image.flags.writeable = False
    image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

    hand_results = mp_hands.process(image)
    face_results = mp_face.process(image)
    
    image.flags.writeable = True
    image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)

    current_gestures = {} 
    
    # 1. Hand Detection and Drawing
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
        head_landmarks = face_results.multi_face_landmarks[0]
        head_gesture = get_head_movement(head_landmarks)
        
        # Draw Face Mesh Landmarks
        mp_drawing.draw_landmarks(
            image=image,
            landmark_list=head_landmarks,
            connections=mp.solutions.face_mesh.FACEMESH_CONTOURS,
            landmark_drawing_spec=mp_drawing.DrawingSpec(color=(0, 0, 255), thickness=1, circle_radius=1),
            connection_drawing_spec=mp.solutions.drawing_utils.DrawingSpec(color=(255, 255, 255), thickness=1, circle_radius=1)
        )
        cv2.putText(image, f'Head: {head_gesture}', (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
    
    # --- Update Active Gesture for Prompt ---
    if 'RIGHT' in current_gestures and current_gestures['RIGHT'] != 'UNKNOWN':
        active_gesture = current_gestures['RIGHT']
        active_hand_side = "RIGHT"
    elif 'LEFT' in current_gestures and current_gestures['LEFT'] != 'UNKNOWN':
        active_gesture = current_gestures['LEFT']
        active_hand_side = "LEFT"
    elif head_gesture != "NONE":
        active_gesture = head_gesture
        active_hand_side = "HEAD"
    else:
        active_gesture = "NONE"
        active_hand_side = "NONE"

    # --- 3. Command Execution and Debounce ---
    
    commands_to_execute = [] 
    
    # 3.1 PRIORITY: PAUSE/RESUME TOGGLE (Always check)
    if 'RIGHT' in current_gestures and current_gestures['RIGHT'] == 'OPEN_PALM':
        toggle_cmd = CONFIG['SINGLE_HAND_COMMANDS'].get('RIGHT_HAND_OPEN_PALM')
        if toggle_cmd:
            commands_to_execute.append(toggle_cmd)
    
    # --- 3.2 If paused, prevent all other command lookups and execution ---
    if is_execution_paused and not any(cmd.get('type') == 'pause_toggle' for cmd in commands_to_execute):
        cv2.putText(image, "EXECUTION PAUSED", (image.shape[1] // 2 - 150, image.shape[0] // 2), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 3)
        cv2.imshow('Gesture Configurator', image)
        if cv2.waitKey(5) & 0xFF == ord('q'): break
        continue
    
    # 3.3 Check for 'No Face Detected'
    if face_results.multi_face_landmarks is None:
        no_face_cmd = CONFIG['HEAD_COMMANDS'].get('NO_FACE_DETECTED')
        if no_face_cmd:
            commands_to_execute.append(no_face_cmd)

    # 3.4 Check for Combo Commands
    if 'LEFT' in current_gestures and 'RIGHT' in current_gestures:
        combo_label = f"{current_gestures['LEFT']}_{current_gestures['RIGHT']}"
        # --- FIX APPLIED HERE: COMBO_HAND_COMMANDS is guaranteed to be a dict ---
        combo_cmd = CONFIG['COMBO_HAND_COMMANDS'].get(combo_label) 
        if combo_cmd:
            commands_to_execute.append(combo_cmd)

    # 3.5 Check for Head Commands (excluding NEUTRAL and NONE)
    if head_gesture in CONFIG['HEAD_COMMANDS'] and head_gesture not in ["NONE", "NEUTRAL"]:
        head_cmd = CONFIG['HEAD_COMMANDS'].get(head_gesture)
        if head_cmd:
             commands_to_execute.append(head_cmd)

    # 3.6 Check for Single Hand Commands (Parallel Execution)
    for hand_side, gesture_name in current_gestures.items():
        single_label = f"{hand_side}_{gesture_name}"
        single_cmd = CONFIG['SINGLE_HAND_COMMANDS'].get(single_label)
        
        # Only add if it's not the pause toggle (already handled)
        if single_cmd and single_cmd.get('type') != 'pause_toggle':
            commands_to_execute.append(single_cmd)

    # --- EXECUTE ALL DETECTED COMMANDS (Respected Individual Debounce) ---
    execution_occurred = False
    
    # Use a set to prevent checking the same command configuration multiple times
    for command in {frozenset(cmd.items()) for cmd in commands_to_execute}:
        cmd_dict = dict(command)
        
        # Get the specific timeout for this command, or fall back to global
        command_timeout_ms = cmd_dict.get('timeout_ms', CONFIG.get('COMMAND_TIMEOUT_MS', 50))
        
        # Execute only if the specific command timeout has elapsed
        # NOTE: This uses the global last_command_time for simplicity, meaning 
        # execution of ANY command resets the timer for ALL commands.
        if (time.time() - last_command_time) > (command_timeout_ms / 1000.0):
            if execute_command(cmd_dict):
                last_command_time = time.time()
                execution_occurred = True

    # Display the feed
    cv2.imshow('Gesture Configurator', image)
    
    if cv2.waitKey(5) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()