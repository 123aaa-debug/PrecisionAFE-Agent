"""Run public, model-free and EDA-free examples in fresh directories."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[1]
CASES = {"pt100": True, "photo": True, "network": True, "network-active": True,
         "coin-ntc": True, "eeg8": True, "air8": True,
         "pt100-impossible": False, "photo-impossible": False}

def main():
    output = ROOT / "out"
    output.mkdir(exist_ok=True)
    run = Path(mkdtemp(prefix="public-repro-", dir=output))
    failed = []
    for name, expected in CASES.items():
        target = run / name
        result = subprocess.run([sys.executable, "-X", "utf8", "agent.py", "--spec",
                                 str(ROOT / "examples" / (name+".json")), "--out", str(target), "--no-eda"],
                                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = ((result.returncode == 0) == expected)
        if expected and ok:
            plan = json.loads((target / "design.json").read_text(encoding="utf-8"))
            ok = (target / "report.html").is_file() and bool(plan.get("gates"))
        print(f"{name}: {'PASS' if ok else 'FAIL'} (exit {result.returncode})")
        if not ok:
            print(result.stdout + result.stderr)
            failed.append(name)
    print(f"Results: {len(CASES)-len(failed)}/{len(CASES)}; output: {run}")
    return bool(failed)

if __name__ == "__main__":
    raise SystemExit(main())
