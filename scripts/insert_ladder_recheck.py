"""One-off insert between the style queue and Phase 1.

Why this exists (measured 2026-11-23, run boldness_ladder_v2): the M4 rungs
rendered nearly identically — the rung delta was hidden because the silk robe
stayed on the shoulders at waist-up framing — and A6_L4 added a cover-up, so
boldness was not cumulative. LADDER_V2 was corrected in scripts/boldness_ladder.py
(robe moves to the waist at L4 and is gone at L5; A6_L4 is cover-up-free; A6 palette
held constant) and the catalog regenerated. This re-runs only the corrected bases
into a NEW run dir (never overwriting the old evidence), then hands over to
after_queue_chain for Phase 1.

  python scripts/insert_ladder_recheck.py
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import after_queue_chain as aq

THEMES = "M4_L3,M4_L4,M4_L5,A6_L3,A6_L4,A6_L5"
RUN = "ladder_v2_fix"
LOG = aq.EXPERIMENTS / "ladder_recheck.log"


def main() -> int:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        aq.log("ladder recheck armed; waiting for the style queue to exit", fh)
        deadline = time.time() + 16 * 3600
        while aq.queue_alive():
            if time.time() > deadline:
                aq.log("queue still running after 16h; giving up", fh)
                return 2
            time.sleep(60)
        aq.log("queue finished; starting the corrected M4/A6 ladder", fh)
        if not aq.ensure_comfy(fh):
            aq.log("ComfyUI did not come up; ladder recheck aborted", fh)
            return 3
        rc = subprocess.call(
            [str(aq.PY), "scripts/benchmark_visual_style_range.py",
             "--catalog", "visual_style_boldness_ladder_v2.yaml",
             "--profiles", "visual_style_boldness_profiles.yaml",
             "--themes", THEMES, "--run", RUN],
            cwd=aq.REPO)
        aq.log(f"ladder recheck exited {rc}", fh)
        subprocess.call([str(aq.PY), "scripts/boldness_ladder.py", "board", "--run", RUN],
                        cwd=aq.REPO)
        aq.log("handing over to after_queue_chain --skip-smoke --skip-stages", fh)
    sys.argv = ["after_queue_chain.py", "--skip-smoke", "--skip-stages"]
    return aq.main()


if __name__ == "__main__":
    raise SystemExit(main())
