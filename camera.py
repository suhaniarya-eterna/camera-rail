import cv2
import numpy as np
import time
import math

import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

# -------------------------
# MediaPipe Setup
# -------------------------
BaseOptions = python.BaseOptions
HandLandmarker = vision.HandLandmarker
HandLandmarkerOptions = vision.HandLandmarkerOptions
VisionRunningMode = vision.RunningMode

options = HandLandmarkerOptions(
    base_options=BaseOptions(model_asset_path="hand_landmarker.task"),
    running_mode=VisionRunningMode.VIDEO,
    num_hands=2
)

detector = HandLandmarker.create_from_options(options)

# -------------------------
# Setup
# -------------------------
cap = cv2.VideoCapture(0)
canvas = None

# tracking state
tracks = {}       # {id: (x, y)}
missing = {}      # {id: frames since last seen}
next_id = 0

MAX_DISTANCE = 120   # looser matching so IDs don’t swap
MAX_MISSING = 8      # keep drawing for a few frames if lost
SMOOTH_ALPHA = 0.45  # higher = smoother

# bright, visible colors
COLORS = [
    (255, 0, 255),   # magenta
    (0, 255, 255),   # cyan
    (0, 255, 0),     # green
    (255, 255, 0),   # yellow
]

def get_color(tid):
    return COLORS[tid % len(COLORS)]

def smooth(px, py, x, y, a=SMOOTH_ALPHA):
    return int(px + a * (x - px)), int(py + a * (y - py))

# -------------------------
# Main Loop
# -------------------------
while True:
    ret, frame = cap.read()
    if not ret:
        break

    frame = cv2.flip(frame, 1)

    if canvas is None:
        canvas = np.zeros_like(frame)

    # ---- detection uses real frame ----
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

    timestamp = int(time.time() * 1000)
    result = detector.detect_for_video(mp_image, timestamp)

    new_tracks = {}
    used = set()

    # collect fingertip points
    points = []
    if result.hand_landmarks:
        h, w, _ = frame.shape
        for hand in result.hand_landmarks:
            x = int(hand[8].x * w)
            y = int(hand[8].y * h)
            points.append((x, y))

    # ---- match existing tracks to new detections ----
    for tid, (px, py) in tracks.items():
        best_dist = float('inf')
        best_idx = -1

        for i, (x, y) in enumerate(points):
            if i in used:
                continue
            d = math.hypot(x - px, y - py)
            if d < best_dist:
                best_dist = d
                best_idx = i

        if best_idx != -1 and best_dist < MAX_DISTANCE:
            x, y = points[best_idx]
            used.add(best_idx)

            sx, sy = smooth(px, py, x, y)

            # thickness: keep a strong minimum so it never looks broken
            speed = math.hypot(sx - px, sy - py)
            thickness = int(np.clip(10 + speed * 0.4, 10, 28))

            color = get_color(tid)

            # draw a solid core line + endpoint orb
            cv2.line(canvas, (px, py), (sx, sy), color, thickness, cv2.LINE_AA)
            cv2.circle(canvas, (sx, sy), thickness // 2 + 2, color, -1, cv2.LINE_AA)

            new_tracks[tid] = (sx, sy)
            missing[tid] = 0
        else:
            # keep continuity for a few frames (no gaps)
            if missing.get(tid, 0) < MAX_MISSING:
                new_tracks[tid] = (px, py)
                missing[tid] = missing.get(tid, 0) + 1

    # add any new hands as tracks
    for i, (x, y) in enumerate(points):
        if i not in used:
            new_tracks[next_id] = (x, y)
            missing[next_id] = 0
            next_id += 1

    tracks = new_tracks

    # -------------------------
    # Glow (consistent & strong)
    # -------------------------
    # multi-scale blur = soft outer glow + bright inner bloom
    blur_small = cv2.GaussianBlur(canvas, (21, 21), 0)
    blur_big   = cv2.GaussianBlur(canvas, (61, 61), 0)

    glow = cv2.addWeighted(blur_small, 0.7, blur_big, 0.9, 0)
    combined = cv2.add(canvas, glow)  # additive = punchy neon

    # overlay on real camera
    output = cv2.add(frame, combined)

    # gentle fade (don’t over-fade or it looks broken)
    canvas = (canvas * 0.96).astype(np.uint8)

    # UI
    cv2.putText(output, "Dual Neon | C: clear | ESC: exit",
                (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                (255, 255, 255), 2, cv2.LINE_AA)

    cv2.imshow("Anime Glow Trails", output)

    key = cv2.waitKey(1) & 0xFF
    if key == ord('c'):
        canvas = np.zeros_like(frame)
        tracks = {}
        missing = {}
    elif key == 27:
        break

cap.release()
cv2.destroyAllWindows()
