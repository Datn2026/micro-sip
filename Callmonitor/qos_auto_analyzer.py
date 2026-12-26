
import json
import time
import subprocess
import sys

from pathlib import Path
from datetime import datetime, timezone


# =====================================
# CONFIGURATION
# =====================================

BASE_DIR = Path("/opt/callmonitor")
DATA_DIR = BASE_DIR / "data"

COMPLETED_FILE = DATA_DIR / "completed_calls.jsonl"
SAMPLES_FILE = DATA_DIR / "qos_samples.jsonl"
STATE_FILE = DATA_DIR / "auto_analyzer_state.json"
ANALYZER_FILE = BASE_DIR / "qos_analyzer.py"

CHECK_INTERVAL = 2
STABLE_SECONDS = 6


# =====================================
# READ JSONL
# =====================================

def read_jsonl(file_path):
    records = []

    if not file_path.exists():
        return records

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()

                if not line:
                    continue

                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    except OSError as error:
        print(f"[ERROR] Cannot read {file_path}: {error}")

    return records


# =====================================
# STATE MANAGEMENT
# =====================================

def load_state():
    if not STATE_FILE.exists():
        return None

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)

        processed = state.get("processed_calls", [])

        if not isinstance(processed, list):
            raise ValueError("Invalid processed_calls format")

        return {
            "processed_calls": processed
        }

    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"[ERROR] Cannot load state: {error}")
        return None


def save_state(processed):
    state = {
        "processed_calls": sorted(processed)
    }

    temp_file = STATE_FILE.with_suffix(".tmp")

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=4, ensure_ascii=False)

    temp_file.replace(STATE_FILE)


# =====================================
# CALL VALIDATION
# =====================================

def is_answered(call):
    result = str(call.get("result", "")).upper()
    dial_status = str(call.get("dial_status", "")).upper()

    return (
        result in ("ANSWERED", "ANSWER")
        or dial_status in ("ANSWERED", "ANSWER")
        or bool(call.get("answer_time"))
    )


def parse_time(value):
    if not value:
        return None

    try:
        timestamp = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)

        return timestamp.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


# =====================================
# RUN QOS ANALYZER
# =====================================

def run_analyzer(call_id):
    print(f"[AUTO] Starting analysis: {call_id}")

    try:
        result = subprocess.run(
            [sys.executable, str(ANALYZER_FILE)],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            timeout=120
        )

        if result.stdout:
            print(result.stdout.strip())

        if result.stderr:
            print(result.stderr.strip())

        if result.returncode == 0:
            print(f"[AUTO] Analysis completed: {call_id}")
            return True

        print(
            f"[ERROR] Analyzer returned code "
            f"{result.returncode}: {call_id}"
        )

    except subprocess.TimeoutExpired:
        print(f"[ERROR] Analyzer timeout: {call_id}")

    except Exception as error:
        print(f"[ERROR] Cannot run analyzer: {error}")

    return False


# =====================================
# INITIALIZE
# =====================================

def initialize_state():
    state = load_state()

    if state is not None:
        processed = set(state["processed_calls"])
        print(f"[INIT] Loaded {len(processed)} processed calls.")
        return processed

    # First startup: ignore calls that already existed.
    old_calls = read_jsonl(COMPLETED_FILE)

    processed = {
        call["call_id"]
        for call in old_calls
        if call.get("call_id")
    }

    save_state(processed)

    print(f"[INIT] Ignored {len(processed)} existing calls.")
    print("[INIT] Waiting for new calls...")

    return processed


# =====================================
# MAIN MONITORING LOOP
# =====================================

def main():
    print("====================================")
    print("          QOS AUTO ANALYZER")
    print("====================================")
    print(f"Completed calls: {COMPLETED_FILE}")
    print(f"QoS samples: {SAMPLES_FILE}")
    print(f"Check interval: {CHECK_INTERVAL}s")
    print()

    processed = initialize_state()

    while True:
        try:
            calls = read_jsonl(COMPLETED_FILE)
            samples = read_jsonl(SAMPLES_FILE)

            # Group QoS samples by call ID.
            sample_groups = {}

            for sample in samples:
                call_id = sample.get("call_id")

                if call_id:
                    sample_groups.setdefault(
                        call_id, []
                    ).append(sample)

            # Check completed calls.
            for call in calls:
                call_id = call.get("call_id")

                if not call_id or call_id in processed:
                    continue

                # Skip unanswered calls.
                if not is_answered(call):
                    processed.add(call_id)
                    save_state(processed)

                    print(f"[SKIP] Not answered: {call_id}")
                    continue

                # Wait until QoS samples are available.
                call_samples = sample_groups.get(call_id, [])

                if not call_samples:
                    continue

                timestamps = []

                for sample in call_samples:
                    timestamp = parse_time(
                        sample.get("timestamp")
                    )

                    if timestamp:
                        timestamps.append(timestamp)

                if not timestamps:
                    continue

                latest_sample = max(timestamps)

                elapsed = (
                    datetime.now(timezone.utc) - latest_sample
                ).total_seconds()

                # Wait for the last QoS samples to settle.
                if elapsed < STABLE_SECONDS:
                    continue

                # Analyze and save state only after success.
                if run_analyzer(call_id):
                    processed.add(call_id)
                    save_state(processed)

        except KeyboardInterrupt:
            print("\n[STOP] QoS Auto Analyzer stopped.")
            break

        except Exception as error:
            print(f"[ERROR] Monitoring error: {error}")

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()

