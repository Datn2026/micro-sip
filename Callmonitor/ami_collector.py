
import socket
import getpass 
import json 
import os 
import time

from datetime import datetime


# =========================
# AMI CONFIGURATION
# =========================

AMI_HOST = "127.0.0.1"
AMI_PORT = 5039
AMI_USERNAME = "callmonitor"

BASE_DIR = "/opt/callmonitor/data"

ACTIVE_FILE = os.path.join(BASE_DIR, "active_calls.json")
COMPLETED_FILE = os.path.join(BASE_DIR, "completed_calls.jsonl")
CONFERENCES_FILE = os.path.join(BASE_DIR, "conference_sessions.json")


WATCH_EVENTS = {
    "Newchannel",
    "Newstate",
    "DialBegin",
    "DialEnd",
    "BridgeCreate",
    "BridgeEnter",
    "BridgeLeave",
    "BridgeDestroy",
    "ConfbridgeJoin",
    "ConfbridgeLeave",
    "Hangup",
}


# =========================
# TIME UTILITIES
# =========================

def current_time():
    return datetime.now().astimezone()


def time_string(value):
    return value.isoformat(timespec="seconds")


def valid_extension(value):
    if not value:
        return None

    value = str(value).strip()

    if value.lower() in {
        "",
        "<unknown>",
        "unknown",
        "anonymous",
        "unavailable",
        "none",
    }:
        return None

    return value

# =========================
# AMI MESSAGE HANDLING
# =========================

def read_message(reader):
    lines = []

    while True:
        line = reader.readline()

        if not line:
            return None

        line = line.decode("utf-8", errors="replace").rstrip("\r\n")

        if line == "":
            break

        lines.append(line)

    message = {}

    for line in lines:
        if ":" not in line:
            continue

        key, value = line.split(":", 1)
        message[key.strip()] = value.strip()

    return message


def send_action(sock, action):
    sock.sendall((action + "\r\n\r\n").encode("utf-8"))


# =========================
# CALL STATE MANAGER
# =========================

class CallStateManager:

    def __init__(self):
        self.calls = {}
        self.channel_to_call = {}
        self.conference_sessions = {}

        os.makedirs(BASE_DIR, exist_ok=True)

        self.load_conference_sessions()
        self.save_active_calls()

    def load_conference_sessions(self):
        if not os.path.exists(CONFERENCES_FILE):
            self.save_conference_sessions()
            return

        try:
            with open(CONFERENCES_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)

            if isinstance(data, dict):
                self.conference_sessions = data

        except (json.JSONDecodeError, OSError):
            print("Warning: Cannot load conference sessions.")
            self.conference_sessions = {}

    def save_conference_sessions(self):
        temp_file = CONFERENCES_FILE + ".tmp"

        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(
                self.conference_sessions,
                f,
                indent=4,
                ensure_ascii=False
            )

        os.replace(temp_file, CONFERENCES_FILE)

    def get_conference_session(self, event):
        bridge_id = event.get("BridgeUniqueid")

        if not bridge_id:
            return None

        channel = event.get("Channel", "")

        # Ignore Local channels used by Paging.
        if not channel.startswith("PJSIP/"):
            return None

        room = valid_extension(event.get("Conference"))

        if not room:
            return None

        session = self.conference_sessions.get(bridge_id)

        if session is None:
            now = current_time()

            session = {
                "session_id": bridge_id,
                "bridge_id": bridge_id,
                "room": room,
                "status": "ACTIVE",
                "start_time": time_string(now),
                "end_time": None,
                "participants": {}
            }

            self.conference_sessions[bridge_id] = session
        else:
            session["room"] = room

        return session


    def update_conference_participant(self, event):
        event_name = event.get("Event")

        if event_name not in {"ConfbridgeJoin", "ConfbridgeLeave", "BridgeLeave"}:
            return

        bridge_id = event.get("BridgeUniqueid")

        if event_name == "ConfbridgeJoin":
            session = self.get_conference_session(event)
        else:
            session = self.conference_sessions.get(bridge_id)

        if session is None:
            return

        uniqueid = event.get("Uniqueid")
        linkedid = event.get("Linkedid")
        channel_name = event.get("Channel")

        participant_key = uniqueid or channel_name

        if not participant_key:
            return

        participants = session["participants"]
        participant = participants.get(participant_key)

        if participant is None and event_name in {"ConfbridgeLeave", "BridgeLeave"}:
            if channel_name:
                for existing in participants.values():
                    if existing.get("channel") == channel_name:
                        participant = existing
                        break

        if event_name == "ConfbridgeJoin":
            extension = valid_extension(
                event.get("CallerIDNum")
            )

            if participant is None:
                participant = {
                    "uniqueid": uniqueid,
                    "linkedid": linkedid,
                    "channel": channel_name,
                    "extension": extension,
                    "status": "JOINED",
                    "join_time": time_string(current_time()),
                    "leave_time": None
                }

                participants[participant_key] = participant

            else:
                participant.update({
                    "uniqueid": uniqueid or participant.get("uniqueid"),
                    "linkedid": linkedid or participant.get("linkedid"),
                    "channel": channel_name or participant.get("channel"),
                    "extension": extension or participant.get("extension"),
                    "status": "JOINED",
                    "leave_time": None
                })

        elif event_name in {"ConfbridgeLeave", "BridgeLeave"}:
            if participant is not None:
                if participant.get("status") == "JOINED":
                    participant["status"] = "LEFT"
                    participant["leave_time"] = time_string(current_time())

            # Do not reopen a completed conference session.
            if session.get("status") != "COMPLETED":
                session["status"] = "ACTIVE"
                session["end_time"] = None

        self.save_conference_sessions()

    def finish_conference_session(self, bridge_id):
        if not bridge_id:
            return

        session = self.conference_sessions.get(bridge_id)

        if session is None:
            return

        now = time_string(current_time())

        for participant in session["participants"].values():
            if participant.get("status") == "JOINED":
                participant["status"] = "LEFT"
                participant["leave_time"] = now

        session["status"] = "COMPLETED"
        session["end_time"] = now

        self.save_conference_sessions()


    def get_call(self, event):

        uniqueid = event.get("Uniqueid")
        linkedid = event.get("Linkedid")

        if not linkedid and uniqueid:
            linkedid = self.channel_to_call.get(uniqueid)

        if not linkedid and uniqueid:
            linkedid = uniqueid

        if not linkedid:
            return None

        if linkedid not in self.calls:

            now = current_time()

            self.calls[linkedid] = {
                "call_id": linkedid,
                "caller": None,
                "callee": None,

                "call_type": "DIRECT_CALL",
                "conference_room": None,
                "conference_participants": {},

                "status": "RINGING",
                "result": None,

                "start_epoch": time.time(),
                "answer_epoch": None,
                "end_epoch": None,

                "start_time": time_string(now),
                "answer_time": None,
                "end_time": None,

                "bridge_id": None,
                "dial_status": None,

                "hangup_cause": None,
                "hangup_cause_text": None,

                "channels": {}
            }

        call = self.calls[linkedid]

        if uniqueid:
            self.channel_to_call[uniqueid] = linkedid

        return call

    def update_event(self, event):

        event_name = event.get("Event")

        if event_name not in WATCH_EVENTS:
            return

        # Finish conference session when its bridge is destroyed.
        if event_name == "BridgeDestroy":
            bridge_id = event.get("BridgeUniqueid")

            if bridge_id in self.conference_sessions:
                self.finish_conference_session(bridge_id)
                self.save_active_calls()

            return

        # Handle conference membership independently from call records.
        if event_name in {"ConfbridgeLeave", "BridgeLeave"}:
            bridge_id = event.get("BridgeUniqueid")

            # Only process BridgeLeave when it belongs to a known conference.
            if (
                event_name == "ConfbridgeLeave"
                or bridge_id in self.conference_sessions
            ):
                self.update_conference_participant(event)
                self.save_active_calls()
                return

        if event_name == "ConfbridgeJoin":
            print("CONF DEBUG:", {
                key: event.get(key)
                for key in (
                    "Conference",
                    "BridgeName",
                    "BridgeUniqueid",
                    "Channel",
                    "CallerIDNum",
                    "Uniqueid"
                )
            })

            self.update_conference_participant(event)

        call = self.get_call(event)

        if call is None:
            return

        # Link this call record to its conference session.
        if event_name == "ConfbridgeJoin":
            bridge_id = event.get("BridgeUniqueid")
            session = self.conference_sessions.get(bridge_id)

            if session:
                call["conference_session_id"] = bridge_id
                call["call_type"] = "CONFERENCE"
                call["bridge_id"] = bridge_id
                call["conference_room"] = session.get("room")
                call["callee"] = session.get("room")

        uniqueid = event.get("Uniqueid")
        channel_name = event.get("Channel")

        # Track individual channels
        if uniqueid:

            channels = call["channels"]

            if uniqueid not in channels:
                channels[uniqueid] = {
                    "uniqueid": uniqueid,
                    "channel": channel_name,
                    "state": None,
                    "state_desc": None,
                    "hungup": False
                }

            channel = channels[uniqueid]

            if channel_name:
                channel["channel"] = channel_name

            if event.get("ChannelState"):
                channel["state"] = event["ChannelState"]

            if event.get("ChannelStateDesc"):
                channel["state_desc"] = event["ChannelStateDesc"]

        if event_name == "DialBegin":

            caller = valid_extension(
                event.get("CallerIDNum")
            )

            callee = valid_extension(
                event.get("ConnectedLineNum")
            )

            if not callee:
                callee = valid_extension(
                    event.get("DestCallerIDNum")
                )

            # Fallback: extract extension from destination channel.
            if not callee:
                dest_channel = event.get("DestChannel", "")
                if "/" in dest_channel:
                    callee = valid_extension(
                        dest_channel.split("/", 1)[1].split("-", 1)[0]
                    )

            if caller and not call["caller"]:
                call["caller"] = caller

            if callee and not call["callee"]:
                call["callee"] = callee

            # Track destination channel as well
            dest_id = event.get("DestUniqueid")
            dest_channel = event.get("DestChannel")

            if dest_id:
                self.channel_to_call[dest_id] = call["call_id"]

                if dest_id not in call["channels"]:
                    call["channels"][dest_id] = {
                        "uniqueid": dest_id,
                        "channel": dest_channel,
                        "state": None,
                        "state_desc": None,
                        "hungup": False
                    }


        # Update call state
        if event_name == "Newstate":

            if event.get("ChannelStateDesc") == "Up":
                self.mark_answered(call)

        if event_name == "DialEnd":

            dial_status = event.get("DialStatus")

            dest_id = event.get("DestUniqueid")

            if dest_id and dest_id in call["channels"]:
                call["channels"][dest_id]["dial_status"] = dial_status

            # Do not let other ringing branches overwrite an answered call.
            if dial_status and call["answer_epoch"] is None:
                call["dial_status"] = dial_status

            if dial_status == "ANSWER":
                self.mark_answered(call)

        # Track bridge and conference
        if event_name in {"BridgeEnter", "BridgeCreate", "BridgeLeave"}:

            bridge_id = event.get("BridgeUniqueid")

            # Detect ConfBridge
            is_confbridge = (
                event.get("BridgeCreator") == "ConfBridge"
            )

            if event_name in {"BridgeEnter", "BridgeCreate"}:

                if bridge_id:
                    call["bridge_id"] = bridge_id

                if is_confbridge:
                    call["call_type"] = "CONFERENCE"

                    room = valid_extension(
                        event.get("BridgeName")
                    )

                    if room:
                        call["conference_room"] = room

            # Track conference participants
            if (
                call["call_type"] == "CONFERENCE"
                and event_name in {"BridgeEnter", "BridgeLeave"}
            ):

                # Only process the Bridge associated with this call
                if (
                    bridge_id
                    and call["bridge_id"]
                    and bridge_id == call["bridge_id"]
                ):

                    participant = valid_extension(
                        event.get("CallerIDNum")
                    )

                    participant_key = uniqueid or channel_name

                    if participant_key and participant:

                        participants = call["conference_participants"]

                        if event_name == "BridgeEnter":

                            participants[participant_key] = {
                                "extension": participant,
                                "status": "JOINED",
                                "channel": channel_name,
                                "uniqueid": uniqueid
                            }

                            if not call["caller"]:
                                call["caller"] = participant

                        elif event_name == "BridgeLeave":

                            if participant_key in participants:
                                participants[participant_key]["status"] = "LEFT"


        # Track hangup
        if event_name == "Hangup":

            if uniqueid and uniqueid in call["channels"]:
                call["channels"][uniqueid]["hungup"] = True

            if event.get("Cause"):
                call["hangup_cause"] = event["Cause"]

            if event.get("Cause-txt"):
                call["hangup_cause_text"] = event["Cause-txt"]

            if not call["hangup_cause"] and event.get("Cause"):
                call["hangup_cause"] = event["Cause"]

            if not call["hangup_cause_text"] and event.get("Cause-txt"):
                call["hangup_cause_text"] = event["Cause-txt"]

            self.check_call_finished(call)

        self.save_active_calls()

        self.print_event(event, call)

    def mark_answered(self, call):

        if call["answer_epoch"] is not None:
            return

        now = current_time()

        call["answer_epoch"] = time.time()
        call["answer_time"] = time_string(now)
        call["status"] = "ANSWERED"

    def check_call_finished(self, call):

        channels = call["channels"]

        if not channels:
            return

        # Finish only after every tracked channel has hung up
        if not all(ch["hungup"] for ch in channels.values()):
            return

        now = current_time()

        call["end_epoch"] = time.time()
        call["end_time"] = time_string(now)

        call["status"] = "COMPLETED"

        if call["answer_epoch"] is not None:
            call["result"] = "ANSWERED"
            call["duration_sec"] = round(
                call["end_epoch"] - call["answer_epoch"], 2
            )
            call["setup_time_sec"] = round(
                call["answer_epoch"] - call["start_epoch"], 2
            )

        else:
            branch_statuses = [
                ch.get("dial_status")
                for ch in channels.values()
                if ch.get("dial_status")
            ]

            if branch_statuses and all(
                status == "BUSY" for status in branch_statuses
            ):
                call["result"] = "BUSY"

            elif "NOANSWER" in branch_statuses:
                call["result"] = "NOANSWER"

            elif "CANCEL" in branch_statuses:
                call["result"] = "CANCEL"

            elif branch_statuses:
                call["result"] = branch_statuses[-1]

            else:
                call["result"] = call["dial_status"] or "NO_ANSWER"

            call["duration_sec"] = 0
            call["setup_time_sec"] = None

        call["total_duration_sec"] = round(
            call["end_epoch"] - call["start_epoch"], 2
        )

        self.save_completed_call(call)

        print("\n" + "=" * 60)
        print("CALL COMPLETED")
        print("Call ID:", call["call_id"])
        print("Caller:", call["caller"])
        print("Callee:", call["callee"])
        print("Result:", call["result"])
        print("Duration:", call["duration_sec"], "seconds")
        print("=" * 60 + "\n")

        # Remove finished call from active memory
        linkedid = call["call_id"]

        for uid in call["channels"]:
            self.channel_to_call.pop(uid, None)

        self.calls.pop(linkedid, None)

    # =========================
    # DATA STORAGE
    # =========================

    def export_call(self, call):

        data = {
            key: value
            for key, value in call.items()
            if key not in {"start_epoch", "answer_epoch", "end_epoch"}
        }

        return data

    def save_active_calls(self):

        data = [
            self.export_call(call)
            for call in self.calls.values()
        ]

        temp_file = ACTIVE_FILE + ".tmp"

        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

        os.replace(temp_file, ACTIVE_FILE)

    def save_completed_call(self, call):

        data = self.export_call(call)

        with open(COMPLETED_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")

    # =========================
    # TERMINAL DISPLAY
    # =========================

    def print_event(self, event, call):

        event_name = event.get("Event")

        now = current_time().strftime("%H:%M:%S")

        print(
            f"[{now}] {event_name:<14} "
            f"Caller={call['caller']} "
            f"Callee={call['callee']} "
            f"Status={call['status']} "
            f"CallID={call['call_id']}"
        )


# =========================
# MAIN COLLECTOR
# =========================

def main():

    secret = getpass.getpass(
        "AMI password for callmonitor: "
    )

    sock = None

    manager = CallStateManager()

    try:

        print(f"\nConnecting to {AMI_HOST}:{AMI_PORT}...")

        sock = socket.create_connection(
            (AMI_HOST, AMI_PORT),
            timeout=5
        )

        sock.settimeout(None)

        reader = sock.makefile("rb")

        banner = reader.readline().decode(
            "utf-8", errors="replace"
        ).strip()

        print("AMI Banner:", banner)

        login = (
            "Action: Login\r\n"
            f"Username: {AMI_USERNAME}\r\n"
            f"Secret: {secret}\r\n"
            "Events: on"
        )

        send_action(sock, login)

        # Wait for authentication response
        while True:

            response = read_message(reader)

            if response is None:
                raise ConnectionError("AMI disconnected")

            if response.get("Response") == "Success":
                print("AMI login successful.")
                break

            if response.get("Response") == "Error":
                raise PermissionError(
                    response.get("Message", "Login failed")
                )

        print("\nCall State Manager is running.")
        print("Press Ctrl+C to stop.\n")

        while True:

            event = read_message(reader)

            if event is None:
                raise ConnectionError("AMI disconnected")

            if "Event" in event:
                manager.update_event(event)

    except KeyboardInterrupt:

        print("\nStopping Collector...")

    except Exception as error:

        print("\nCollector error:", error)

    finally:

        manager.save_active_calls()

        if sock is not None:

            try:
                send_action(sock, "Action: Logoff")
            except OSError:
                pass

            sock.close()

        print("Collector stopped.")


if __name__ == "__main__":
    main()


