# TimeOut and Stall Times for Sensors, Software auto restarts, and external watchdog
'''
TODO: Find out how often the motor controller and BMS actually send 0x100 and 0x101. 
values are placeholders, and the timeout should be roughly 
3-5x the real period so one dropped frame doesnt blank the display.
'''
MOTOR_TIMEOUT_S = 0.5     # <<<placeholder
BATTERY_TIMEOUT_S = 2.0   # <<<placeholder
RETRY_DELAY_MS = 2000 
WORKER_STALL_S = 1.0     # worker loop must tick at least this often
STALE_CHECK_MS = 100

# Drive modes: value -> (label, color)
# The numeric values are what arrives on the bus; the tuple is what we display.

SCREEN_WIDTH = 800
SCREEN_HEIGHT = 480

# The steering wheel hides roughly the bottom third of the screen, so the
# layout is split into a "safe" top zone (critical data) and a bottom zone
# (secondary data). TOP_ZONE_STRETCH : BOTTOM_ZONE_STRETCH sets the split.
TOP_ZONE_STRETCH = 2
BOTTOM_ZONE_STRETCH = 1

CONTENT_MARGIN_LEFT = 40
CONTENT_MARGIN_TOP = 12
CONTENT_MARGIN_RIGHT = 40
CONTENT_MARGIN_BOTTOM = 12

SIDE_WIDTH = 210  # width of the left (battery) and right (mode) columns

UNKNOWN_MODE = -1 # car mode when -1 shows a blank '--'
DRIVE_MODE_FALLBACK = ("--", "#8A8A9F")
# While testing on the virtual bus, press M to cycle modes locally.
# Set to False once the real mode comes in over CAN.
DEBUG_BORDERS = True

# Drive modes: value -> (label, color)
# The numeric values are what arrives on the bus; the tuple is what we display.
MODE_ECO, MODE_NORMAL, MODE_SPORT = 0, 1, 2
DRIVE_MODES = {
    MODE_ECO:    ("ECO",    "#55FF88"),
    MODE_NORMAL: ("NORMAL", "#FFFFFF"),
    MODE_SPORT:  ("SPORT",  "#FF5555"),
}

COLOR_TITLE = "#8A8A9F"
COLOR_MUTED = "#707080"
COLOR_THERMAL = "#FF5555"
COLOR_ERROR = "#FF0000"
COLOR_STALE = "#F9B330"
BLACK = "#000000"
WHITE = "#FFFFFF"
BAR_BG = "#1A1A24"
BAR_BORDER = "#3A3A4A"
BAR_GREEN = "#55FF88"
DEBUG = "#FF00FF"

# -------- CAN bus configuration ---------
# 'virtual' is python-can's in-process test bus; swap for 'socketcan' (and a
# real channel like 'can0') when running on the vehicle hardware.
CAN_INTERFACE = 'virtual'
CAN_CHANNEL = 'dashboard_test'
CAN_BITRATE = 500000

# Arbitration IDs of the messages this dashboard listens for
ID_MOTOR_STATS = 0x100
ID_BATTERY_STATS = 0x101