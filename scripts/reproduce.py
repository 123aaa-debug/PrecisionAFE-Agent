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

# Expected deliberate rejection reasons from the current design calculators.
REJECTIONS = {
    "pt100-impossible": ("PT100 无可行参考电阻", "总误差预算 ≤ 0.01 °C"),
    "photo-impossible": ("光电", "组候选均失败", "跨阻输出上轨占用", "ADC 差分峰值"),
}


def valid_rejection(name, result, target):
    """A crash, wrong constraint, or emitted design must never count as refusal."""
    combined = result.stdout + "\n" + result.stderr
    lines = [line.strip() for line in combined.splitlines() if line.strip()]
    if result.returncode != 1 or any("Traceback" in line for line in lines):
        return False
    reasons = [line for line in lines if line.startswith("设计失败：")]
    if len(reasons) != 1 or not all(part in reasons[0] for part in REJECTIONS[name]):
        return False
    # Valid rejection takes place before design generation; no approval/result artifacts.
    return not target.exists() or (target.is_dir() and not any(target.iterdir()))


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
        if expected:
            ok = result.returncode == 0 and (target / "design.json").is_file() and (target / "report.html").is_file()
            if ok:
                try:
                    plan = json.loads((target / "design.json").read_text(encoding="utf-8"))
                    ok = bool(plan.get("gates"))
                except (OSError, ValueError, AttributeError):
                    ok = False
        else:
            ok = valid_rejection(name, result, target)
        print(f"{name}: {'PASS' if ok else 'FAIL'} (exit {result.returncode})")
        if not ok:
            print(result.stdout + result.stderr)
            failed.append(name)
    print(f"Results: {len(CASES)-len(failed)}/{len(CASES)}; output: {run}")
    return bool(failed)

if __name__ == "__main__":
    raise SystemExit(main())
