"""Secuencias sintéticas de cajas de persona para los self-tests (8 fps, con ruido de detector).

No son video real: modelan cómo se mueven las cajas en cada situación (caminar, abrazarse, pelear...),
con ruido gaussiano en cada borde para imitar el temblor del detector. Sirven para comprobar que la
lógica separa los casos por las razones esperadas y para ver el margen frente al ruido, NO para estimar
la precisión con cámaras reales (eso solo lo da el piloto en modo en seco)."""

from __future__ import annotations

import math

import numpy as np

FPS = 8
H = 140  # altura de persona en píxeles
W = 50


def _box(cx: float, cy: float, w: float, h: float) -> tuple[float, float, float, float]:
    return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2


def jitter(boxes, rng: np.random.Generator, sigma: float):
    """Temblor del detector: cada borde se mueve ~N(0, sigma * altura)."""
    out = []
    for x1, y1, x2, y2 in boxes:
        s = sigma * (y2 - y1)
        n = rng.normal(0, s, 4)
        out.append(tuple(int(round(v)) for v in (x1 + n[0], y1 + n[1], x2 + n[2], y2 + n[3])))
    return out


def sequence(frame_fn, seconds: float, sigma: float = 0.02, seed: int = 0):
    """[(t, cajas)] a FPS; frame_fn(t, rng) devuelve las cajas sin ruido."""
    rng = np.random.default_rng(seed)
    return [(i / FPS, jitter(frame_fn(i / FPS, rng), rng, sigma)) for i in range(int(seconds * FPS))]


# ------------------------------------------------------------------ situaciones normales


def conversation(t, rng, gap=0.2):
    """De pie, juntos, con un gesto de brazo de vez en cuando (la caja se ensancha medio segundo)."""
    gesture = 0.25 * H if (t % 2.5) < 0.5 else 0.0
    return [_box(300, 200, W + gesture, H), _box(300 + W + gap * H, 200, W, H)]


def hug(t, rng):
    sway = 2 * math.sin(2 * math.pi * 0.5 * t)
    return [_box(300 + sway, 200, W, H), _box(330 + sway, 200, W, H)]


def walking_side(t, rng, speed=0.8):
    """De perfil: el par se desplaza y el ancho de cada caja late con los pasos (2 Hz)."""
    x = 150 + speed * H * t
    return [_box(x + k * (W + 10), 200, W + 0.11 * H * (1 + math.sin(2 * math.pi * 2 * t + k)), H) for k in (0, 1)]


def walking_towards(t, rng):
    """Hacia la cámara: crecen de a poco, el ancho casi no late."""
    h = H * (0.85 + 0.08 * t)
    return [_box(300 + k * 60, 200, W * h / H + 0.03 * h * math.sin(2 * math.pi * 2 * t), h) for k in (0, 1)]


def bench(t, rng):
    """Sentados quietos lado a lado."""
    return [_box(300, 220, 60, 100), _box(365, 220, 60, 100)]


# ------------------------------------------------------------------ pelea y parecidos


class Brawl:
    """Dos personas en el lugar: embestidas y retrocesos bruscos, brazos que se extienden (la caja se
    ensancha de golpe) y agacharse (la caja se acorta). Nuevo "golpe" cada 0.25-0.5 s."""

    def __init__(self, strength: float = 1.0, drift: float = 0.0):
        self.strength, self.drift = strength, drift
        self.state = [dict(dx=0.0, dw=0.0, dh=0.0, next=0.0) for _ in range(2)]

    def __call__(self, t, rng):
        boxes = []
        for k, s in enumerate(self.state):
            if t >= s["next"]:
                s.update(dx=rng.uniform(-0.3, 0.3) * H * self.strength, dw=rng.uniform(0, 0.6) * H * self.strength,
                         dh=rng.uniform(-0.15, 0.05) * H * self.strength, next=t + rng.uniform(0.25, 0.5))
            x = 300 + k * (W + 5) + self.drift * H * t + s["dx"]
            boxes.append(_box(x, 200 - s["dh"] / 2, W + s["dw"], H + s["dh"]))
        return boxes


def dancing(t, rng):
    """Bailar en pareja en el lugar: movimiento amplio y rítmico (esperado: SÍ alerta, falso positivo)."""
    return [_box(300 + 0.25 * H * math.sin(2 * math.pi * 1.5 * t + k * math.pi), 200,
                 W + 0.3 * H * abs(math.sin(2 * math.pi * 1.5 * t + k)), H) for k in (0, 1)]


def far_apart(brawl):
    def fn(t, rng):
        a, b = brawl(t, rng)
        return [a, (b[0] + 2.5 * H, b[1], b[2] + 2.5 * H, b[3])]
    return fn


def alone(brawl):
    return lambda t, rng: brawl(t, rng)[:1]


# ------------------------------------------------------------------ persona en el suelo


def falls_at(t_fall: float, stands_at: float | None = None):
    def fn(t, rng):
        lying = t >= t_fall and (stands_at is None or t < stands_at)
        return [_box(300, 250, 150, 45)] if lying else [_box(300, 200, W, H)]
    return fn
