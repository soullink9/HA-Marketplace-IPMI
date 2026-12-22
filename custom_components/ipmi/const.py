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

# The Configure form's Home Lab dashboard section: what the dashboard shows for this server where IPMI has no data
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
NETFN_SENSOR = 0x04
NETFN_APP = 0x06
NETFN_STORAGE = 0x0A
NETFN_TRANSPORT = 0x0C
NETFN_DCMI = 0x2C

BMC_OWNER = 0x20  # the BMC's own address: the sensors it reads itself (others need bridging, which IPMI doesn't do)

# Chassis (section 28)
CMD_GET_CHASSIS_STATUS = 0x01
CMD_CHASSIS_CONTROL = 0x02
CMD_CHASSIS_IDENTIFY = 0x04
CMD_SET_POWER_RESTORE_POLICY = 0x06
CMD_SET_BOOT_OPTIONS = 0x08
CMD_GET_BOOT_OPTIONS = 0x09
CMD_GET_POH_COUNTER = 0x0F

# Application (sections 20 and 22)
CMD_GET_DEVICE_ID = 0x01
CMD_COLD_RESET = 0x02
CMD_GET_SYSTEM_GUID = 0x37
CMD_GET_CHANNEL_INFO = 0x42
CMD_GET_SYSTEM_INFO = 0x59
CURRENT_CHANNEL = 0x0E  # "the channel this request came in on"

# Sensors (section 35)
CMD_GET_SENSOR_THRESHOLDS = 0x27
CMD_GET_SENSOR_READING = 0x2D

# Storage: FRU, SDR repository and event log (sections 34, 33 and 31)
CMD_GET_FRU_INFO = 0x10
CMD_READ_FRU = 0x11
CMD_GET_SDR_REPOSITORY_INFO = 0x20
CMD_RESERVE_SDR = 0x22
CMD_GET_SDR = 0x23
CMD_GET_SEL_INFO = 0x40
CMD_RESERVE_SEL = 0x42
CMD_GET_SEL_ENTRY = 0x43
CMD_CLEAR_SEL = 0x47
CMD_GET_SEL_TIME = 0x48
MAX_SDR_RECORDS = 1024  # more than any BMC has; stops a repository that never ends
MAX_SEL_RECORDS = 4096  # the most a 64 KiB event log holds

# Transport: the BMC's network settings (section 23.2, table 23-4)
CMD_GET_LAN_CONFIG = 0x02
LAN_PARAMETER_IP = 3
LAN_PARAMETER_MAC = 5
LAN_PARAMETER_NETMASK = 6

# DCMI (DCMI 1.5 specification, section 6.6.1)
CMD_DCMI_GET_POWER_READING = 0x02
DCMI_GROUP = 0xDC

# A session idle longer than this is replaced before use: BMCs close one after about 60 s without traffic.
SESSION_IDLE_LIMIT = 45

# Chassis Control (table 28-4), by the client's power actions
CHASSIS_CONTROLS = {"off": 0x00, "on": 0x01, "cycle": 0x02, "reset": 0x03, "diag": 0x04, "shutdown": 0x05}

# Power restore policy, as Get Chassis Status reports it (bits 6:5 of byte 1) and Set Power Restore Policy takes it
RESTORE_POLICIES = {0: "always_off", 1: "previous", 2: "always_on"}

# Chassis identify state (bits 5:4 of byte 3)
IDENTIFY_STATES = {0: "off", 1: "temporary", 2: "on"}

# Boot device override (system boot options, table 28-14): the select's options, and the device selector byte each
# sends (bits 5:2 of boot flags data 2)
BOOT_FLAGS_PARAMETER = 5
BOOT_INFO_ACK_PARAMETER = 3
BOOT_DEVICES = {
    "default": 0x00,
    "network": 0x04,
    "hard_disk": 0x08,
    "safe_mode": 0x0C,
    "optical": 0x14,
    "removable": 0x3C,
    "bios_setup": 0x18,
}
# The device selector (bits 5:2) as the BMC reports it, back to the select's options; the remote media selectors
# (7-11) have no option and show as unknown
BOOT_DEVICE_NAMES = {
    0x0: "default",
    0x1: "network",
    0x2: "hard_disk",
    0x3: "safe_mode",
    0x5: "optical",
    0x6: "bios_setup",
    0xF: "removable",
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
