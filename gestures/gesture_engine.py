"""
Gesture Engine - Reconhece gestos e emite ações abstratas
"""

import time
from collections import deque
from utils import config


class GestureEngine:
    """Reconhece gestos e emite ações abstratas"""
    
    INDEX_TIP = 8
    THUMB_TIP = 4
    MIDDLE_TIP = 12
    RING_TIP = 16
    PINKY_TIP = 20
    INDEX_PIP = 6
    MIDDLE_PIP = 10
    RING_PIP = 14
    PINKY_PIP = 18
    
    # Dedos que contam para velocidade do scroll (polegar excluído): (tip, pip)
    SCROLL_FINGERS = [
        (INDEX_TIP, INDEX_PIP),
        (MIDDLE_TIP, MIDDLE_PIP),
        (RING_TIP, RING_PIP),
        (PINKY_TIP, PINKY_PIP),
    ]
    
    def __init__(self):
        self.history = deque(maxlen=10)
        self.last_click = 0
        self.scroll_active = False
        
        # Delay de confirmação: evita capturar movimento brusco como mudança de scroll
        self.scroll_pending = None  # (direction, velocity, first_seen_at)
        
        self.click_cooldown = config.CLICK_COOLDOWN
        self.pinch_threshold = config.PINCH_THRESHOLD
        self.swipe_threshold = config.SWIPE_THRESHOLD
        self.swipe_velocity_threshold = config.SWIPE_VELOCITY_THRESHOLD
        self.scroll_direction_threshold = config.SCROLL_DIRECTION_THRESHOLD
        self.scroll_confirm_delay = config.SCROLL_CONFIRM_DELAY
    
    def update(self, landmarks):
        """Atualiza com novos landmarks e retorna lista de ações"""
        actions = []
        
        index_tip = landmarks.landmark[self.INDEX_TIP]
        thumb_tip = landmarks.landmark[self.THUMB_TIP]
        
        actions.append(("MOVE", index_tip.x, index_tip.y))
        
        dist = abs(index_tip.x - thumb_tip.x) + abs(index_tip.y - thumb_tip.y)
        if dist < self.pinch_threshold and time.time() - self.last_click > self.click_cooldown:
            actions.append(("CLICK",))
            self.last_click = time.time()
        
        swipe_action = self._detect_swipe(index_tip)
        if swipe_action:
            actions.append(swipe_action)
        
        scroll_result = self._detect_scroll_gesture(landmarks)
        if scroll_result:
            gesture_type, direction, velocity = scroll_result
            if gesture_type == "STOP_SCROLL" and self.scroll_active:
                actions.append(("STOP_SCROLL",))
                self.scroll_active = False
                self.scroll_pending = None
            elif gesture_type == "START_SCROLL" and not self.scroll_active:
                actions.append(("START_SCROLL", direction, velocity))
                self.scroll_active = True
            elif gesture_type == "UPDATE_SCROLL" and self.scroll_active:
                actions.append(("UPDATE_SCROLL", direction, velocity))
        
        self.history.append((index_tip.x, index_tip.y, time.time()))
        return actions
    
    def _detect_swipe(self, index_tip):
        """Detecta swipe horizontal baseado no histórico"""
        if len(self.history) < 3:
            return None
        
        initial_x, _, initial_time = self.history[0]
        current_x = index_tip.x
        current_time = time.time()
        
        dx = current_x - initial_x
        dt = current_time - initial_time
        
        if dt == 0:
            return None
        
        velocity = abs(dx) / dt
        
        if abs(dx) > self.swipe_threshold and velocity > self.swipe_velocity_threshold:
            return ("SWIPE_RIGHT",) if dx > 0 else ("SWIPE_LEFT",)
        
        return None
    
    def _detect_open_hand(self, landmarks):
        """
        Detecta mão aberta com dedos espalhados.
        Funciona com palma ou dorso da mão (orientação independente).
        """
        extended_min = config.OPEN_HAND_EXTENDED_MIN
        spread_min = config.OPEN_HAND_SPREAD_MIN
        
        # Todos os 4 dedos estendidos? (distância tip-pip em 2D, independente da orientação)
        extended_count = 0
        for tip_idx, pip_idx in self.SCROLL_FINGERS:
            tip = landmarks.landmark[tip_idx]
            pip = landmarks.landmark[pip_idx]
            dist = ((tip.x - pip.x) ** 2 + (tip.y - pip.y) ** 2) ** 0.5
            if dist >= extended_min:
                extended_count += 1
        
        if extended_count < 4:
            return False
        
        # Dedos espalhados? (indicador e mindinho distantes)
        index_tip = landmarks.landmark[self.INDEX_TIP]
        pinky_tip = landmarks.landmark[self.PINKY_TIP]
        spread = ((index_tip.x - pinky_tip.x) ** 2 + (index_tip.y - pinky_tip.y) ** 2) ** 0.5
        return spread >= spread_min
    
    def _get_scroll_pose(self, landmarks):
        """Retorna (direction, velocity) se pose de scroll válida, senão None."""
        index_tip = landmarks.landmark[self.INDEX_TIP]
        index_pip = landmarks.landmark[self.INDEX_PIP]
        dy_index = index_tip.y - index_pip.y

        if dy_index < -self.scroll_direction_threshold:
            direction = "UP"
        elif dy_index > self.scroll_direction_threshold:
            direction = "DOWN"
        else:
            return None

        extended_count = 0
        for tip_idx, pip_idx in self.SCROLL_FINGERS:
            tip = landmarks.landmark[tip_idx]
            pip = landmarks.landmark[pip_idx]
            if direction == "UP":
                extended = tip.y < pip.y - self.scroll_direction_threshold * 0.5
            else:
                extended = tip.y > pip.y + self.scroll_direction_threshold * 0.5
            if extended:
                extended_count += 1

        if extended_count == 0:
            return None

        velocity = (extended_count / 4.0)
        return (direction, velocity)
    
    def _detect_scroll_gesture(self, landmarks):
        """
        Detecta gesto de scroll com:
        - Mão aberta (palma ou dorso) → PARA TUDO na hora.
        - Mudanças de direção/velocidade → delay de confirmação (evita movimento brusco).
        """
        # 1. Mão aberta = parada imediata, sempre
        if self._detect_open_hand(landmarks):
            if self.scroll_active:
                return ("STOP_SCROLL", None, None)
            return None

        # 2. Pose de scroll válida?
        scroll_pose = self._get_scroll_pose(landmarks)
        
        if scroll_pose is None:
            # Orientação ambígua → para
            self.scroll_pending = None
            if self.scroll_active:
                return ("STOP_SCROLL", None, None)
            return None

        direction, velocity = scroll_pose
        now = time.time()
        
        # 3. Delay de confirmação: mesma pose por um tempo antes de aplicar
        if self.scroll_pending:
            pending_dir, pending_vel, first_seen = self.scroll_pending
            if pending_dir == direction and abs(pending_vel - velocity) < 0.01:
                if now - first_seen >= self.scroll_confirm_delay:
                    self.scroll_pending = (direction, velocity, now)
                    if not self.scroll_active:
                        return ("START_SCROLL", direction, velocity)
                    return ("UPDATE_SCROLL", direction, velocity)
            else:
                self.scroll_pending = (direction, velocity, now)
        else:
            self.scroll_pending = (direction, velocity, now)
        
        return None
    
    def reset(self):
        """Reseta o estado do engine"""
        self.history.clear()
        self.last_click = 0
        self.scroll_active = False
        self.scroll_pending = None

