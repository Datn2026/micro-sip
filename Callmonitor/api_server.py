
import json
from pathlib import Path
from datetime import datetime, timezone

from flask import Flask, jsonify, request, render_template

app = Flask(__name__)

DATA_DIR = Path("/opt/callmonitor/data")

ACTIVE_FILE = DATA_DIR / "active_calls.json"
COMPLETED_FILE = DATA_DIR / "completed_calls.jsonl"
QOS_SAMPLES_FILE = DATA_DIR / "qos_samples.jsonl"
QOS_REPORTS_FILE = DATA_DIR / "qos_reports.json"
CONFERENCES_FILE = DATA_DIR / "conference_sessions.json"


# --------------------------------------------------
# DATA READING FUNCTIONS
# --------------------------------------------------

def read_json_file(path, default=None):
    if default is None:
        default = []

    try:
        if not path.exists():
            return default

        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    except (json.JSONDecodeError, OSError):
        app.logger.exception("Cannot read JSON file: %s", path)
        return default


def read_jsonl_file(path):
    records = []

    if not path.exists():
        return records

    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue

                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    except OSError:
        app.logger.exception("Cannot read JSONL file: %s", path)

    return records


def get_active_calls():
    data = read_json_file(ACTIVE_FILE, [])
    return data if isinstance(data, list) else []


def get_completed_calls():
    return read_jsonl_file(COMPLETED_FILE)


def get_qos_samples():
    return read_jsonl_file(QOS_SAMPLES_FILE)


def get_qos_reports():
    data = read_json_file(QOS_REPORTS_FILE, [])
    return data if isinstance(data, list) else []


def get_conference_sessions():
    data = read_json_file(CONFERENCES_FILE, {})
    return data if isinstance(data, dict) else {}


def parse_datetime(value):
    if not value:
        return None

    try:
        result = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)

        return result.astimezone(timezone.utc)

    except (ValueError, TypeError):
        return None


def report_sort_key(report):
    # Ưu tiên thời điểm kết thúc cuộc gọi.
    end_time = parse_datetime(report.get("end_time"))

    if end_time:
        return end_time.timestamp()

    # Nếu thiếu end_time, sử dụng start_time.
    start_time = parse_datetime(report.get("start_time"))

    if start_time:
        return start_time.timestamp()

    # Dự phòng: call_id hiện tại có phần đầu là Unix timestamp.
    try:
        return float(str(report.get("call_id", "")).split(".")[0])
    except (ValueError, IndexError):
        return 0


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.route("/api/health", methods=["GET"])
def health():
    files = {
        "active_calls": ACTIVE_FILE,
        "completed_calls": COMPLETED_FILE,
        "qos_samples": QOS_SAMPLES_FILE,
        "qos_reports": QOS_REPORTS_FILE
    }

    file_status = {}

    for name, path in files.items():
        file_status[name] = {
            "exists": path.exists(),
            "readable": path.exists() and path.is_file()
        }

    return jsonify({
        "status": "ok",
        "service": "CallMonitor API",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "files": file_status
    })


# --------------------------------------------------
# ACTIVE CALLS
# --------------------------------------------------

@app.route("/api/calls/active", methods=["GET"])
def active_calls():
    calls = get_active_calls()

    return jsonify({
        "count": len(calls),
        "calls": calls
    })


# --------------------------------------------------
# CALL HISTORY
# --------------------------------------------------

@app.route("/api/calls/history", methods=["GET"])
def call_history():
    calls = get_completed_calls()

    extension = request.args.get("extension")

    if extension:
        calls = [
            call for call in calls
            if extension in (
                str(call.get("caller", "")),
                str(call.get("callee", ""))
            )
        ]

    result = request.args.get("result")

    if result:
        calls = [
            call for call in calls
            if str(call.get("result", "")).upper()
            == result.upper()
        ]

    calls.sort(
        key=lambda x: parse_datetime(
            x.get("start_time")
        ) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True
    )

    try:
        limit = int(request.args.get("limit", 50))
        limit = max(1, min(limit, 500))
    except ValueError:
        limit = 50

    total = len(calls)

    return jsonify({
        "total": total,
        "limit": limit,
        "calls": calls[:limit]
    })

# --------------------------------------------------
# CONFERENCE SESSIONS
# --------------------------------------------------

@app.route("/api/conferences", methods=["GET"])
def conferences():
    sessions = get_conference_sessions()

    completed_calls = get_completed_calls()
    active_calls = get_active_calls()

    # Gộp dữ liệu cuộc gọi đang hoạt động và đã kết thúc.
    all_calls = active_calls + completed_calls

    # Tra cứu cuộc gọi theo conference_session_id.
    calls_by_session = {}

    for call in all_calls:
        session_id = call.get("conference_session_id")

        if session_id:
            calls_by_session.setdefault(session_id, []).append({
                "call_id": call.get("call_id"),
                "caller": call.get("caller"),
                "callee": call.get("callee"),
                "status": call.get("status"),
                "result": call.get("result"),
                "duration_sec": call.get("duration_sec")
            })

    result = []

    for session_id, session in sessions.items():
        participants = list(
            session.get("participants", {}).values()
        )

        result.append({
            **session,
            "participant_count": len(participants),
            "joined_count": sum(
                1 for p in participants
                if p.get("status") == "JOINED"
            ),
            "calls": calls_by_session.get(session_id, [])
        })

    # Phiên mới nhất đứng đầu.
    result.sort(
        key=lambda x: x.get("start_time", ""),
        reverse=True
    )

    return jsonify({
        "count": len(result),
        "conferences": result
    })

# --------------------------------------------------
# QOS REPORTS
# --------------------------------------------------

@app.route("/api/qos/reports", methods=["GET"])
def qos_reports():
    reports = get_qos_reports()
    completed_calls = get_completed_calls()

    # Tạo bảng tra cứu thông tin cuộc gọi.
    call_lookup = {
        str(call.get("call_id")): call
        for call in completed_calls
        if call.get("call_id")
    }

    # Bổ sung thông tin lịch sử vào từng báo cáo.
    enriched_reports = []

    for report in reports:
        item = dict(report)

        call_id = str(item.get("call_id", ""))
        call = call_lookup.get(call_id, {})

        item["caller"] = call.get("caller")
        item["callee"] = call.get("callee")
        item["start_time"] = call.get("start_time")
        item["answer_time"] = call.get("answer_time")
        item["end_time"] = call.get("end_time")
        item["duration_sec"] = call.get("duration_sec")
        item["call_result"] = call.get("result")

        enriched_reports.append(item)

    # Lọc theo call_id nếu được yêu cầu.
    call_id = request.args.get("call_id")

    if call_id:
        enriched_reports = [
            report for report in enriched_reports
            if report.get("call_id") == call_id
        ]

    # Sắp xếp báo cáo.
    sort_order = request.args.get("sort", "newest").lower()

    enriched_reports.sort(
        key=report_sort_key,
        reverse=(sort_order != "oldest")
    )

    return jsonify({
        "count": len(enriched_reports),
        "sort": sort_order,
        "reports": enriched_reports
    })

# --------------------------------------------------
# QOS SAMPLES FOR HISTORICAL CHARTS
# --------------------------------------------------

@app.route("/api/qos/samples", methods=["GET"])
def qos_samples():
    call_id = request.args.get("call_id", "").strip()
    channel = request.args.get("channel", "").strip()

    if not call_id:
        return jsonify({
            "error": "call_id is required",
            "samples": []
        }), 400

    samples = get_qos_samples()

    results = [
        sample for sample in samples
        if str(sample.get("call_id", "")) == call_id
        and (
            not channel
            or str(sample.get("channel", "")) == channel
        )
    ]

    results.sort(
        key=lambda item: str(item.get("timestamp", ""))
    )

    return jsonify({
        "call_id": call_id,
        "channel": channel or None,
        "count": len(results),
        "samples": results
    })



# --------------------------------------------------
# LIVE QOS
# --------------------------------------------------

@app.route("/api/qos/live", methods=["GET"])
def live_qos():
    active_calls = get_active_calls()
    samples = get_qos_samples()

    active_call_ids = {
        str(call.get("call_id"))
        for call in active_calls
        if call.get("call_id") is not None
    }

    live_samples = [
        sample for sample in samples
        if str(sample.get("call_id")) in active_call_ids
    ]

    latest_samples = {}

    for sample in live_samples:
        key = (
            str(sample.get("call_id")),
            str(sample.get("channel"))
        )

        previous = latest_samples.get(key)

        if (
            previous is None
            or sample.get("timestamp", "")
            > previous.get("timestamp", "")
        ):
            latest_samples[key] = sample

    results = list(latest_samples.values())

    results.sort(
        key=lambda x: (
            x.get("call_id", ""),
            x.get("channel", "")
        )
    )

    return jsonify({
        "active_call_count": len(active_calls),
        "channel_count": len(results),
        "samples": results
    })


# --------------------------------------------------
# FRONTEND
# --------------------------------------------------

@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


# --------------------------------------------------
# START SERVER
# --------------------------------------------------

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False,
        threaded=True
    )
