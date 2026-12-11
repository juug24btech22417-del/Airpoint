import sys

sys.path.insert(0, ".")

from airpoint.config import GestureSettings
from airpoint.gestures.defs import GESTURES
from airpoint.gestures.recognizer import GestureRecognizer
from airpoint.tracking.hand_geometry import compute_metrics
from tests.synthetic import make_hand, make_result


def settings():
    s = GestureSettings()
    s.enabled = {gid: spec.enabled for gid, spec in GESTURES.items()}
    return s


print("--- ratios by builder gap ---")
for gap in (None, 0.10, 0.20, 0.28, 0.34, 0.40, 0.50):
    m = compute_metrics(make_hand("Right", extended=("index", "middle"),
                                  **({} if gap is None else {"pinch_middle": gap})), 16 / 9)
    print(f"gap={gap!s:>5}  thumb_middle_ratio={m.thumb_middle_ratio:.3f} "
          f"thumb_index_ratio={m.thumb_index_ratio:.3f} extended={m.extended_count()}")

print("\n--- double click timing ---")
rec = GestureRecognizer(settings())
t = 0.0
pinch = make_hand("Right", extended=("index",), pinch_index=0.10)
openh = make_hand("Right", extended=("index",), pinch_index=0.9)
for hand, dur in ((pinch, 200), (openh, 300), (pinch, 200), (openh, 300)):
    for _ in range(max(1, int(dur // 33))):
        out = rec.process(make_result([hand]), t)
        for e in out.events:
            if e.action:
                print(f"t={t:7.0f}  {e.action:12s} pressed={rec.click.pressed} "
                      f"last_click={rec.click._last_click_at}")
        t += 33
print("double_click_ms =", rec.click.double_click_ms)
