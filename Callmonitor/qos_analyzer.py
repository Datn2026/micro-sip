
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean

DATA_DIR = Path("/opt/callmonitor/data")
INPUT_FILE = DATA_DIR / "qos_samples.jsonl"
OUTPUT_FILE = DATA_DIR / "qos_reports.json"

LONG_INTERVAL_THRESHOLD = 6.0
MINIMUM_VALID_SAMPLES = 2


def load_samples():
    samples = []

    if not INPUT_FILE.exists():
        print("QoS samples file not found.")
        return samples

    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    samples.append(json.loads(line))
                except json.JSONDecodeError:
                    print("Skipping invalid JSON line.")

    return samples


def parse_timestamp(value):
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def calculate_p95(values):
    if not values:
        return None

    sorted_values = sorted(values)

    if len(sorted_values) == 1:
        return round(sorted_values[0], 3)

    position = (len(sorted_values) - 1) * 0.95
    lower_index = int(position)
    upper_index = min(lower_index + 1, len(sorted_values) - 1)

    fraction = position - lower_index

    result = (
        sorted_values[lower_index] * (1 - fraction)
        + sorted_values[upper_index] * fraction
    )

    return round(result, 3)


def summarize_metric(values, exclude_zero=False):
    zero_count = sum(
        value == 0 for value in values if value is not None
    )

    valid_values = [
        value for value in values
        if value is not None
        and not (exclude_zero and value == 0)
    ]

    if not valid_values:
        return {
            "average": None,
            "minimum": None,
            "maximum": None,
            "p95": None,
            "valid_sample_count": 0,
            "zero_sample_count": zero_count
        }

    return {
        "average": round(mean(valid_values), 3),
        "minimum": min(valid_values),
        "maximum": max(valid_values),
        "p95": calculate_p95(valid_values),
        "valid_sample_count": len(valid_values),
        "zero_sample_count": zero_count
    }


def analyze_data_quality(samples):
    timestamps = []
    invalid_timestamp_count = 0

    for sample in samples:
        timestamp = parse_timestamp(sample.get("timestamp"))

        if timestamp is None:
            invalid_timestamp_count += 1
        else:
            timestamps.append(timestamp)

    duplicate_timestamp_count = (
        len(timestamps) - len(set(timestamps))
    )

    timestamps.sort()

    intervals = []

    for previous, current in zip(timestamps, timestamps[1:]):
        interval = (current - previous).total_seconds()

        if interval > 0:
            intervals.append(interval)

    long_intervals = [
        interval for interval in intervals
        if interval > LONG_INTERVAL_THRESHOLD
    ]

    valid_sample_count = len(timestamps)

    if valid_sample_count < MINIMUM_VALID_SAMPLES:
        status = "INSUFFICIENT"
    elif (
        invalid_timestamp_count > 0
        or duplicate_timestamp_count > 0
        or long_intervals
    ):
        status = "WARNING"
    else:
        status = "GOOD"

    return {
        "data_quality_status": status,
        "total_sample_count": len(samples),
        "valid_timestamp_count": valid_sample_count,
        "invalid_timestamp_count": invalid_timestamp_count,
        "duplicate_timestamp_count": duplicate_timestamp_count,
        "valid_interval_count": len(intervals),
        "long_interval_count": len(long_intervals),
        "long_interval_threshold_sec": LONG_INTERVAL_THRESHOLD,
        "maximum_interval_sec": (
            round(max(intervals), 3) if intervals else None
        )
    }


def summarize_sampling_interval(samples):
    timestamps = []

    for sample in samples:
        timestamp = parse_timestamp(sample.get("timestamp"))

        if timestamp is not None:
            timestamps.append(timestamp)

    timestamps.sort()

    intervals = []

    for previous, current in zip(timestamps, timestamps[1:]):
        interval = (current - previous).total_seconds()

        if interval > 0:
            intervals.append(interval)

    if not intervals:
        return {
            "average_sec": None,
            "minimum_sec": None,
            "maximum_sec": None,
            "p95_sec": None,
            "valid_interval_count": 0
        }

    return {
        "average_sec": round(mean(intervals), 3),
        "minimum_sec": round(min(intervals), 3),
        "maximum_sec": round(max(intervals), 3),
        "p95_sec": calculate_p95(intervals),
        "valid_interval_count": len(intervals)
    }


def calculate_loss_rate(samples, direction):
    count_key = f"{direction}_count"
    lost_key = f"{direction}_lost"

    total_count = 0
    total_lost = 0
    interval_rates = []
    valid_intervals = 0
    skipped_intervals = 0

    for previous, current in zip(samples, samples[1:]):
        delta_count = current[count_key] - previous[count_key]
        delta_lost = current[lost_key] - previous[lost_key]

        if delta_count < 0 or delta_lost < 0:
            skipped_intervals += 1
            continue

        total_count += delta_count
        total_lost += delta_lost

        denominator = delta_count + delta_lost

        if denominator > 0:
            interval_rates.append(
                delta_lost / denominator * 100
            )
            valid_intervals += 1

    denominator = total_count + total_lost

    overall_rate = (
        total_lost / denominator * 100
        if denominator > 0 else None
    )

    return {
        "total_packets": total_count,
        "total_lost": total_lost,
        "overall_loss_rate_pct": (
            round(overall_rate, 5)
            if overall_rate is not None else None
        ),
        "average_interval_loss_rate_pct": (
            round(mean(interval_rates), 5)
            if interval_rates else None
        ),
        "maximum_interval_loss_rate_pct": (
            round(max(interval_rates), 5)
            if interval_rates else None
        ),
        "valid_intervals": valid_intervals,
        "skipped_intervals": skipped_intervals
    }


def summarize_channel(samples):
    samples.sort(
        key=lambda x: parse_timestamp(x.get("timestamp"))
        or datetime.min
    )

    receive_jitter = [
        s.get("receive_jitter_ms") for s in samples
    ]

    transmit_jitter = [
        s.get("transmit_jitter_ms") for s in samples
    ]

    rtt = [
        s.get("rtt_ms") for s in samples
    ]

    return {
        "channel": samples[0]["channel"],
        "sample_count": len(samples),
        "codec": samples[0]["codec"],

        "data_quality": analyze_data_quality(samples),

        "sampling_interval": summarize_sampling_interval(
            samples
        ),

        "receive_jitter": summarize_metric(
            receive_jitter
        ),

        "transmit_jitter": summarize_metric(
            transmit_jitter
        ),

        "rtt": summarize_metric(
            rtt,
            exclude_zero=True
        ),

        "receive_packet_loss": calculate_loss_rate(
            samples, "receive"
        ),

        "transmit_packet_loss": calculate_loss_rate(
            samples, "transmit"
        )
    }


def analyze():
    samples = load_samples()

    if not samples:
        print("No QoS samples to analyze.")
        return

    grouped = defaultdict(lambda: defaultdict(list))

    for sample in samples:
        call_id = sample.get("call_id")
        channel = sample.get("channel")

        if call_id and channel:
            grouped[call_id][channel].append(sample)

    reports = []

    for call_id, channels in grouped.items():
        channel_reports = []

        for channel_samples in channels.values():
            channel_reports.append(
                summarize_channel(channel_samples)
            )

        reports.append({
            "call_id": call_id,
            "channel_count": len(channel_reports),
            "channels": channel_reports
        })

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(
            reports,
            f,
            ensure_ascii=False,
            indent=4
        )

    print("QoS analysis completed.")
    print("Calls analyzed:", len(reports))
    print("Reports saved to:", OUTPUT_FILE)


if __name__ == "__main__":
    analyze()
