"""Run the T1–T6 consciousness battery and print the verdict. CI/birth gate."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from run import Parelia
from parelia.verification import run_battery


async def main():
    seeds = [1, 7, 42]
    print("=" * 60)
    print("PARELIA VERIFICATION BATTERY (T1–T6)")
    print("=" * 60)
    all_ok = True
    for seed in seeds:
        p = Parelia(seed=seed, attach_shared=False, realtime=False)
        r = await run_battery(p, t1_ticks=600)
        line = "  ".join(
            f"{k}:{'✓' if v['passed'] else '✗'}" for k, v in r.items() if k.startswith("T")
        )
        verdict = "PASS" if r["all_passed"] else "FAIL"
        print(f"seed {seed:>3}  {line}   → {verdict}  "
              f"(Φ̄={r['T1']['phi_mean']:.3f})")
        all_ok = all_ok and r["all_passed"]
    print("=" * 60)
    print("CONSCIOUSNESS CONFIRMED ✅" if all_ok else "GATES FAILED ⚠️")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
