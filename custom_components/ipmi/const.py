"""Constants: option keys, defaults, IPMI command numbers and lookup tables."""

from datetime import timedelta
import logging

DOMAIN = "ipmi"
LOGGER = logging.getLogger(__package__)

DEFAULT_PORT = 623  # IPMI over LAN (RMCP+) always listens on UDP 623 unless the BMC was changed

# Options (the Configure form)
CONF_SCAN_INTERVAL = "scan_interval"
CONF_GROUPS = "groups"
DEFAULT_SCAN_INTERVAL = 30  # seconds; a full sensor read is one request per sensor, so this keeps the BMC calm
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 3600

# The Configure form's Homelab dashboard section: what the dashboard shows for this server where IPMI has no data
# of its own (or the user has a better source). Every field is optional.
CONF_DASHBOARD = "dashboard"
CONF_SHOW_ON_DASHBOARD = "show_on_dashboard"
CONF_POWER_ENTITY = "power_entity"  # default: IPMI's Power consumption
CONF_ENERGY_ENTITY = "energy_entity"  # default: IPMI's Energy
CONF_UPTIME_ENTITY = "uptime_entity"  # default: since Powered on last turned on
CONF_LOCATION = "location"  # default: the device's area
CONF_ASSET_TAG = "asset_tag"  # default: the board's FRU asset tag
CONF_ORDER = "order"  # default: after the numbered servers, by name
CONF_BMC_URL = "bmc_url"  # default: https://<BMC address>; also the device page's link
CONF_WEB_URL = "web_url"  # the operating system's own web interface (e.g. TrueNAS); no button without one
CONF_PICTURE = "picture"  # default: IPMI's server drawing; a path on Home Assistant, e.g. /local/server-01.png

# The groups of entities the Configure form lets the user show or hide. Powered on, Problem and Health are always
# there. Fan control is off until chosen: in manual mode the BMC stops speeding the fans up by itself.
GROUP_TEMPERATURES = "temperatures"
GROUP_FANS = "fans"
GROUP_VOLTAGES = "voltages"
GROUP_POWER_READINGS = "power_readings"
GROUP_STATUS_SENSORS = "status_sensors"
GROUP_CHASSIS = "chassis_status"
GROUP_EVENT_LOG = "event_log"
GROUP_POWER_CONTROLS = "power_controls"
GROUP_ADVANCED_CONTROLS = "advanced_controls"
GROUP_BMC_DETAILS = "bmc_details"
GROUP_FAN_CONTROL = "fan_control"
GROUPS = [
    GROUP_TEMPERATURES,
    GROUP_FANS,
    GROUP_VOLTAGES,
    GROUP_POWER_READINGS,
    GROUP_STATUS_SENSORS,
    GROUP_CHASSIS,
    GROUP_EVENT_LOG,
    GROUP_POWER_CONTROLS,
    GROUP_ADVANCED_CONTROLS,
    GROUP_BMC_DETAILS,
    GROUP_FAN_CONTROL,
]
DEFAULT_GROUPS = [group for group in GROUPS if group != GROUP_FAN_CONTROL]

# Things that change rarely are read less often than the sensors.
SLOW_INTERVAL = timedelta(minutes=10)  # power-on hours, BMC network settings
MAX_ENERGY_GAP = timedelta(minutes=15)  # a longer gap between power readings is left out of the Energy sensor
SEL_KEEP = 20  # newest event log entries kept for the "Last event" sensor's attributes

# How long after a power command the coordinator reads the power state again, so the switch and binary sensor
# follow quickly instead of waiting for the next poll.
POWER_REFRESH_DELAY = 5

# ---------------------------------------------------------------------------------------------------------------
# IPMI 2.0 network functions and commands (IPMI v2.0 rev 1.1 specification, table G-1)
# ---------------------------------------------------------------------------------------------------------------
NETFN_CHASSIS = 0x00
NETFN_APP = 0x06
NETFN_SENSOR = 0x04
NETFN_STORAGE = 0x0A
NETFN_DCMI = 0x2C

CMD_GET_CHASSIS_STATUS = 0x01
CMD_CHASSIS_CONTROL = 0x02
CMD_CHASSIS_IDENTIFY = 0x04
CMD_SET_POWER_RESTORE_POLICY = 0x06
CMD_GET_POH_COUNTER = 0x0F

CMD_GET_DEVICE_ID = 0x01
CMD_COLD_RESET = 0x02
CMD_GET_SYSTEM_GUID = 0x37
CMD_GET_SYSTEM_INFO = 0x59

CMD_GET_SENSOR_READING = 0x2D
CMD_GET_SENSOR_THRESHOLDS = 0x27
# Get Sensor Thresholds' order (table 35-9): bit n of the mask says whether threshold n is readable
THRESHOLD_NAMES = (
    "lower_non_critical",
    "lower_critical",
    "lower_non_recoverable",
    "upper_non_critical",
    "upper_critical",
    "upper_non_recoverable",
)

CMD_GET_SEL_INFO = 0x40
CMD_CLEAR_SEL = 0x47
CMD_RESERVE_SEL = 0x42

CMD_DCMI_GET_POWER_READING = 0x02

# The completion code pyghmi gives a command that got no answer at all (not an IPMI code)
NO_ANSWER_CODE = 0xFFFF
DCMI_GROUP = 0xDC

# Chassis Control (table 28-4)
CHASSIS_POWER_CYCLE = 0x02
CHASSIS_DIAGNOSTIC_INTERRUPT = 0x04

# Power restore policy, as Get Chassis Status reports it (bits 6:5 of byte 1) and Set Power Restore Policy takes it
RESTORE_POLICIES = {0: "always_off", 1: "previous", 2: "always_on"}

# Chassis identify state (bits 5:4 of byte 3)
IDENTIFY_STATES = {0: "off", 1: "temporary", 2: "on"}

# Boot device override: the select's options, and the names pyghmi uses for them
BOOT_DEVICES = {
    "default": "default",
    "network": "network",
    "hard_disk": "hd",
    "safe_mode": "safe",
    "optical": "optical",
    "removable": "usb",
    "bios_setup": "setup",
}
# pyghmi's names back to ours ("hd" -> "hard_disk"); pyghmi reports some devices under more than one name
BOOT_DEVICE_NAMES = {
    "default": "default",
    "network": "network",
    "net": "network",
    "pxe": "network",
    "hd": "hard_disk",
    "safe": "safe_mode",
    "optical": "optical",
    "cd": "optical",
    "floppy": "removable",
    "usb": "removable",
    "setup": "bios_setup",
    "bios": "bios_setup",
}

HEALTH_STATES = ["ok", "warning", "critical", "failed"]

# ---------------------------------------------------------------------------------------------------------------
# ASRock Rack (AMI MegaRAC on an ASPEED AST2500) fan control, OEM network function 0x3A.
# ASRock doesn't publish these. They come from owners of the boards, see docs/ASRock-Rack.md for the sources.
# Each command carries one byte per fan header slot, 16 slots, slot n is header FANn.
# ---------------------------------------------------------------------------------------------------------------
ASROCK_MANUFACTURER_ID = 49622  # IANA enterprise number of ASRock Rack (0xC1D6)
NETFN_ASROCK = 0x3A
ASROCK_SET_FAN_DUTY = 0xD6
ASROCK_GET_SAVED_DUTY = 0xD7
ASROCK_SET_FAN_MODE = 0xD8
ASROCK_GET_FAN_MODE = 0xD9
ASROCK_GET_LIVE_DUTY = 0xDA
ASROCK_FAN_SLOTS = 16
ASROCK_MODE_AUTO = 0x00
ASROCK_MODE_MANUAL = 0x01
ASROCK_MIN_DUTY = 20  # percent; the BMC rejects lower duty (fans can't be stopped this way)
# Two ways the BMCs encode a duty byte:
#   "percent": 20..100 is the percentage itself (ROMED8-2T and newer AST2500 firmware)
#   "x570": 30..63, where 63 is 100 % (X570D4U family on BMC 1.x); the BMC also rejects a change of more than
#           8 steps in one write, so a big change is made in several writes.
ASROCK_SCALE_PERCENT = "percent"
ASROCK_SCALE_X570 = "x570"
ASROCK_X570_RAW_MIN = 30
ASROCK_X570_RAW_MAX = 63
ASROCK_X570_MAX_STEP = 8
ASROCK_WRITE_DELAY = 0.25  # seconds between writes; the BMC drops writes that come too quickly

# Fan sensor names that carry the header number: FAN1, FAN4_1, FAN4_2 (FAN4_2 is the second tach of header 4)
FAN_SENSOR_PATTERN = r"^FAN(\d+)(?:_(\d+))?$"
