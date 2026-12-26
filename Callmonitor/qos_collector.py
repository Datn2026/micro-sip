
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path("/opt/callmonitor/data")
ACTIVE_FILE = BASE_DIR / "active_calls.json"
OUTPUT_FILE = BASE_DIR / "qos_samples.jsonl"

POLL_INTERVAL = 2


def current_time():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def load_active_calls():
    try:
        with open(ACTIVE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def get_channel_id(channel_name):
    """PJSIP/100-00000017 -> 100-00000017"""
    return channel_name.rsplit("/", 1)[-1]


def get_channel_stats():

    try:
        result = subprocess.run(
            [
                "ssh",
                "-i", "/root/.ssh/id_ed25519_datn",
                "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=5",
                "-o", "StrictHostKeyChecking=yes",
                "root@100.121.180.35",
                "asterisk -rx 'pjsip show channelstats'"
            ],
            capture_output=True,
            text=True,
            timeout=10
        )

        if result.returncode != 0:
            print("Remote Asterisk CLI error:", result.stderr)
            return []

        stats = []

        for line in result.stdout.splitlines():
            fields = line.split()

            # Một dòng dữ liệu có 13 trường
            if len(fields) != 13:
                continue

            try:
                row = {
                    "bridge_id": fields[0],
                    "channel_id": fields[1],
                    "uptime": fields[2],
                    "codec": fields[3],

                    "receive_count": int(fields[4]),
                    "receive_lost": int(fields[5]),
                    "receive_loss_pct": float(fields[6]),
                    "receive_jitter_ms": float(fields[7]) * 1000,

                    "transmit_count": int(fields[8]),
                    "transmit_lost": int(fields[9]),
                    "transmit_loss_pct": float(fields[10]),
                    "transmit_jitter_ms": float(fields[11]) * 1000,

                    "rtt_ms": float(fields[12]) * 1000
                }

                stats.append(row)

            except (ValueError, IndexError):
                continue

        return stats

    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        print("Remote Asterisk CLI error:", e)
        return []




def collect_qos():
    active_calls = load_active_calls()

    # Chỉ theo dõi cuộc gọi đã được trả lời
    answered_calls = [
        call for call in active_calls
        if call.get("status") == "ANSWERED"
    ]

    if not answered_calls:
        return 0

    channel_mapping = {}

    # Ánh xạ ChannelId -> thông tin cuộc gọi
    for call in answered_calls:
        for uniqueid, channel_info in call.get("channels", {}).items():

            channel_name = channel_info.get("channel")

            if not channel_name:
                continue

            channel_id = get_channel_id(channel_name)

            channel_mapping[channel_id] = {
                "call_id": call.get("call_id"),
                "uniqueid": uniqueid,
                "channel": channel_name,
                "caller": call.get("caller"),
                "callee": call.get("callee"),
                "bridge_id": call.get("bridge_id")
            }

    if not channel_mapping:
        return 0

    stats = get_channel_stats()
    sample_count = 0

    for stat in stats:
        channel_id = stat["channel_id"]

        if channel_id not in channel_mapping:
            continue

        call_info = channel_mapping[channel_id]

        sample = {
            "timestamp": current_time(),

            "call_id": call_info["call_id"],
            "uniqueid": call_info["uniqueid"],
            "channel": call_info["channel"],
            "caller": call_info["caller"],
            "callee": call_info["callee"],

            "bridge_id": stat["bridge_id"],
            "uptime": stat["uptime"],
            "codec": stat["codec"],

            "receive_count": stat["receive_count"],
            "receive_lost": stat["receive_lost"],
            "receive_loss_pct": stat["receive_loss_pct"],
            "receive_jitter_ms": round(
                stat["receive_jitter_ms"], 3
            ),

            "transmit_count": stat["transmit_count"],
            "transmit_lost": stat["transmit_lost"],
            "transmit_loss_pct": stat["transmit_loss_pct"],
            "transmit_jitter_ms": round(
                stat["transmit_jitter_ms"], 3
            ),

            "rtt_ms": round(stat["rtt_ms"], 3)
        }

        with open(OUTPUT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(sample, ensure_ascii=False) + "\n")

        sample_count += 1

    return sample_count


def main():
    BASE_DIR.mkdir(parents=True, exist_ok=True)

    print("QoS Collector started.")
    print("Sampling interval:", POLL_INTERVAL, "seconds")
    print("Output:", OUTPUT_FILE)
    print("Waiting for active answered calls...")

    while True:
        try:
            count = collect_qos()

            if count:
                print(
                    f"[{current_time()}] "
                    f"Collected {count} channel samples"
                )

            time.sleep(POLL_INTERVAL)

        except KeyboardInterrupt:
            print("\nQoS Collector stopped.")
            break

        except Exception as e:
            print("Unexpected error:", e)
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
