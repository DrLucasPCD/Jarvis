#!/usr/bin/env python3
"""
Controla o mouse no macOS usando a câmera e MediaPipe Hands.
- Ponta do indicador move o cursor com suavização
- Gesto de pinça (polegar perto do indicador) faz clique
- Pressione 'q' para sair
"""

import math
import time

import cv2
import mediapipe as mp
import pyautogui


# Configuração geral
CAM_INDEX = 0
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720

# Suavização do cursor: quanto maior, mais suave (e menos responsivo)
SMOOTHING = 5.0

# Região útil da câmera (margem para reduzir tremores nas bordas)
FRAME_MARGIN = 100

# Limiar de pinça em pixels (distância entre ponta do polegar e indicador)
PINCH_THRESHOLD = 35

# Evita múltiplos cliques por pinça contínua
CLICK_COOLDOWN_SEC = 0.35

# Confiança mínima da detecção/rastreamento
MIN_DETECTION_CONFIDENCE = 0.7
MIN_TRACKING_CONFIDENCE = 0.7


if not hasattr(mp, "solutions"):
    raise RuntimeError(
        "Sua instalação do MediaPipe não contém 'mediapipe.solutions'. "
        "Use Python 3.10-3.12 (recomendado: 3.11), recrie o venv e reinstale: "
        "'python3.11 -m venv .venv && source .venv/bin/activate && "
        "pip install --upgrade pip && pip install mediapipe opencv-python pyautogui'."
    )

mp_hands = mp.solutions.hands
mp_draw = mp.solutions.drawing_utils


def clamp(value, min_value, max_value):
    return max(min_value, min(value, max_value))


def lerp(current, target, factor):
    """Interpolação linear para suavização."""
    return current + (target - current) / factor


def main():
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0.0

    screen_w, screen_h = pyautogui.size()

    cap = cv2.VideoCapture(CAM_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

    if not cap.isOpened():
        raise RuntimeError("Não foi possível abrir a câmera.")

    smooth_x, smooth_y = pyautogui.position()
    last_click_time = 0.0
    pinch_active = False

    with mp_hands.Hands(
        max_num_hands=1,
        model_complexity=1,
        min_detection_confidence=MIN_DETECTION_CONFIDENCE,
        min_tracking_confidence=MIN_TRACKING_CONFIDENCE,
    ) as hands:
        while True:
            ok, frame = cap.read()
            if not ok:
                break

            frame = cv2.flip(frame, 1)
            h, w, _ = frame.shape

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            result = hands.process(rgb)

            cv2.rectangle(
                frame,
                (FRAME_MARGIN, FRAME_MARGIN),
                (w - FRAME_MARGIN, h - FRAME_MARGIN),
                (80, 255, 80),
                2,
            )

            if result.multi_hand_landmarks:
                hand_lm = result.multi_hand_landmarks[0]
                mp_draw.draw_landmarks(frame, hand_lm, mp_hands.HAND_CONNECTIONS)

                index_tip = hand_lm.landmark[8]
                thumb_tip = hand_lm.landmark[4]

                idx_x = int(index_tip.x * w)
                idx_y = int(index_tip.y * h)

                th_x = int(thumb_tip.x * w)
                th_y = int(thumb_tip.y * h)

                # Limita área de controle e mapeia para tela
                cam_x = clamp(idx_x, FRAME_MARGIN, w - FRAME_MARGIN)
                cam_y = clamp(idx_y, FRAME_MARGIN, h - FRAME_MARGIN)

                target_x = (cam_x - FRAME_MARGIN) / (w - 2 * FRAME_MARGIN) * screen_w
                target_y = (cam_y - FRAME_MARGIN) / (h - 2 * FRAME_MARGIN) * screen_h

                smooth_x = lerp(smooth_x, target_x, SMOOTHING)
                smooth_y = lerp(smooth_y, target_y, SMOOTHING)

                pyautogui.moveTo(smooth_x, smooth_y)

                pinch_dist = math.hypot(idx_x - th_x, idx_y - th_y)

                # Clique ao fechar pinça, com debounce
                now = time.time()
                if pinch_dist < PINCH_THRESHOLD:
                    if (not pinch_active) and (now - last_click_time > CLICK_COOLDOWN_SEC):
                        pyautogui.click()
                        last_click_time = now
                    pinch_active = True
                else:
                    pinch_active = False

                cv2.circle(frame, (idx_x, idx_y), 8, (255, 0, 255), cv2.FILLED)
                cv2.circle(frame, (th_x, th_y), 8, (0, 255, 255), cv2.FILLED)
                cv2.line(frame, (idx_x, idx_y), (th_x, th_y), (255, 255, 0), 2)
                cv2.putText(
                    frame,
                    f"Pinch: {pinch_dist:.1f}px",
                    (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (255, 255, 255),
                    2,
                )

            cv2.putText(
                frame,
                "Pressione 'q' para sair",
                (20, h - 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (255, 255, 255),
                2,
            )

            cv2.imshow("Hand Mouse (MediaPipe)", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
