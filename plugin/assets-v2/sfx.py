"""Seeded one-shots and ambience at the same rate as the music renderer."""

import array
import math
import random

from runtime import AssetError

DEFAULT_SECONDS = {
    "click": 0.06, "pop": 0.14, "coin": 0.36, "thud": 0.32,
    "footstep": 0.38, "whoosh": 0.65, "rain": 5, "wind": 5,
}


def synthesize(request, rate):
    effect = request["effect"]
    if effect not in DEFAULT_SECONDS:
        raise AssetError("Unknown effect. Use " + ", ".join(DEFAULT_SECONDS) + ".")
    seconds = request.get("seconds", DEFAULT_SECONDS[effect])
    seed = request.get("seed", 0)
    if type(seconds) not in (float, int) or not 0.02 <= seconds <= 30:
        raise AssetError("Use 0.02–30 seconds for a sound effect.")
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise AssetError("Use an integer seed from 0 to 4294967295.")

    random_value = random.Random(seed).random
    count = round(seconds * rate)
    # Vary the tuning subtly between takes without changing their length.
    tune = math.tau * (0.98 + 0.04 * random_value())
    slow = fast = band = phase = drop = pitch = 0.0
    samples = array.array("f")
    for i in range(count):
        t = i / rate
        u = i / (count - 1)
        noise = 2 * random_value() - 1
        slow += 0.045 * (noise - slow)
        fast += 0.42 * (noise - fast)
        if effect == "click":
            value = (noise - fast + math.sin(tune * 2300 * t)) * math.exp(-10 * u)
        elif effect == "pop":
            # A short upward chirp with a rounded attack.
            value = math.sin(tune * t * (290 + 450 * u)) * (1 - math.exp(-60 * u)) * math.exp(-6 * u)
        elif effect == "coin":
            # Two struck partials, then a jump up a fifth.
            start = 0 if u < 0.32 else 0.32
            age = u - start
            phase = tune * age * seconds * (1046 if not start else 1568)
            value = (math.sin(phase) + 0.3 * math.sin(2.4 * phase)) * math.exp(-5 * age)
            value *= min(1, age * 100, (0.32 - u) * 100 if not start else 1)
        elif effect == "thud":
            phase += tune * (63 + 128 * math.exp(-22 * u)) / rate
            value = (math.sin(phase) + 2 * slow) * math.exp(-7 * u)
        elif effect == "footstep":
            # A heel strike followed by the softer roll onto the toes.
            pressure = math.exp(-16 * u) + 0.65 * math.exp(-12 * abs(u - 0.42))
            value = pressure * (3 * slow + 0.45 * fast + 0.3 * math.sin(tune * 92 * t))
        elif effect == "whoosh":
            # Open a noise band as the source approaches, close it as it passes.
            swell = math.sin(math.pi * u) ** 2
            band += (0.05 + 0.35 * swell) * (noise - band)
            value = (band - slow) * swell
        elif effect == "rain":
            # Broad hiss behind sparse, independently pitched droplet impacts.
            if random_value() < 42 / rate:
                drop = 0.4 + random_value()
                phase = 0.0
                pitch = tune * (900 + 2400 * random_value()) / rate
            if drop:
                phase += pitch
                drop *= 0.992
            value = 0.45 * (noise - slow) + drop * math.sin(phase)
        else:  # wind
            gust = 0.65 + 0.2 * math.sin(2.8 * t) + 0.15 * math.sin(5.1 * t)
            value = gust * (slow + 0.06 * fast)

        edge = min(1, i / 12, (count - 1 - i) / 64)
        samples.append(value * edge)

    # Normalize the finished take, including transients, with headroom
    # matching the note renderer. Every clip begins and ends at zero.
    gain = 24000 / max(map(abs, samples))
    return array.array("h", (round(value * gain) for value in samples))
