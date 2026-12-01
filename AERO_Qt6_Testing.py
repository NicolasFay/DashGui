import sys
import can
from PyQt6.QtCore import QThread, pyqtSignal, pyqtSlot, Qt, QTimer
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget,
                             QLabel, QProgressBar, QVBoxLayout, QHBoxLayout)
from PyQt6.QtGui import QFont
import time
from external_watchdog import sd_notify, watchdog_interval_ms

# CAN bus configuration
# 'virtual' is python-can's in-process test bus; swap for 'socketcan' (and a
# real channel like 'can0') when running on the vehicle hardware.
CAN_INTERFACE = 'virtual'
CAN_CHANNEL = 'dashboard_test'

# Arbitration IDs of the messages this dashboard listens for
ID_MOTOR_STATS = 0x100
ID_BATTERY_STATS = 0x101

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

SIDE_WIDTH = 210          # width of the left (battery) and right (mode) columns

# While testing on the virtual bus, press M to cycle modes locally.
# Set to False once the real mode comes in over CAN.
LOCAL_MODE_TEST = True
DEBUG_BORDERS = False


class CANDashboardWorker(QThread): # Worker
    """Background thread that reads CAN frames and forwards decoded values.
 
    CAN reads block, so they run off the GUI thread. The worker never touches
    widgets directly; it only emits signals, which Qt delivers safely to the
    GUI thread.
    """
    bus_opened = pyqtSignal()
    motor_updated = pyqtSignal(float, int, int, int)   # speed, temp, throttle, mode
    battery_updated = pyqtSignal(int)                  # soc
    #TODO Need battery voltage
    #TODO Need Battery cell data (min and max voltage, temperatures)
    #TODO Need instantaneous current draw from the accumulator
    #TODO Need motor controller voltage
    #TODO Need Current State of precharge Delays 
    error_raised = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.running = False
        self.heartbeat = time.monotonic()

    def run(self):
        self.heartbeat = time.monotonic()
        self.running = True
        bus = None

        try:
            bus = can.interface.Bus(interface=CAN_INTERFACE, channel=CAN_CHANNEL, bitrate=500000)
            self.bus_opened.emit()

            while self.running:
                self.heartbeat = time.monotonic() # loop is still running
                # Short timeout so the loop can notice running=False quickly
                message = bus.recv(timeout=0.05)
                if message is None:
                    continue
                     
                # Process the received CAN message based on its arbitration ID
                if message.arbitration_id == ID_MOTOR_STATS:
                    if len(message.data) < 5:
                        continue          # bad frame: skip it, keep the thread alive

                    # speed is two bytes combined into one 16-bit number and scaled by 0.1
                    speed = ((message.data[0] << 8) | message.data[1]) * 0.1
                    self.motor_updated.emit(speed, message.data[2], message.data[3], message.data[4])
                elif message.arbitration_id == ID_BATTERY_STATS:
                    if len(message.data) < 1:
                        continue
                    self.battery_updated.emit(message.data[0])

        except Exception as e:
            # Any failure (bus won't open, bad frame, etc.) ends the thread
            # and is reported to the GUI as a string.
            self.error_raised.emit(f"{type(e).__name__}: {e}")
        finally:
            if bus:
                bus.shutdown()

    def stop(self):
        self.running = False
        self.wait()


class DashboardWindow(QMainWindow): # GUI Thread
    def __init__(self):
        super().__init__()
        self.mode = MODE_NORMAL
        self.init_ui()
        self.set_mode(self.mode)
        self.show_motor_no_data()
        self.show_battery_no_data()

        self.last_motor_rx = None # None being no message has been received yet, good for startup
        self.last_battery_rx = None
        self.motor_stale = True # flags to indicate if the last message is stale
        self.battery_stale = True

        self.watchdog_timer = QTimer(self) # timer to check for stale messages
        self.watchdog_timer.timeout.connect(self.check_staleness)
        self.watchdog_timer.start(100)    # check 10x per second

        self.closing = False # flag for if the software is closing

        self.worker = CANDashboardWorker() # Worker Thread
        self.worker.motor_updated.connect(self.handle_motor)
        self.worker.battery_updated.connect(self.handle_battery)
        self.worker.error_raised.connect(self.handle_error)
        self.worker.bus_opened.connect(self.clear_error)
        self.worker.start()

        # external watchdog timer connection
        self.sd_timer = QTimer(self)
        self.sd_timer.timeout.connect(self.ping_watchdog)
        self.sd_timer.start(watchdog_interval_ms())

    def init_ui(self):
        self.setWindowTitle("EV Digital Instrument Cluster")
        self.setFixedSize(SCREEN_WIDTH, SCREEN_HEIGHT)
        self.setStyleSheet("QMainWindow { background-color: #000000; }")

        central_widget = QWidget()
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(
            CONTENT_MARGIN_LEFT,
            CONTENT_MARGIN_TOP,
            CONTENT_MARGIN_RIGHT,
            CONTENT_MARGIN_BOTTOM
            )
        main_layout.setSpacing(0)

        # ---- Top zone (always visible): battery | speed | mode + CAN fault ----
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        battery_block = self.wrap_fixed(self.build_battery_block(), SIDE_WIDTH)
        speed_block = self.wrap_stretch(self.build_speed_block())
        mode_block = self.wrap_fixed(self.build_mode_block(), SIDE_WIDTH)

        top_row.addWidget(battery_block)
        top_row.addWidget(speed_block, stretch=1)
        top_row.addWidget(mode_block)
        main_layout.addLayout(top_row, stretch=TOP_ZONE_STRETCH)

        # ---- Bottom zone (partly behind the wheel): secondary readouts ----
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(40)
        thermal_block = self.wrap_stretch(self.build_thermal_block())
        throttle_block = self.wrap_stretch(self.build_throttle_block())

        bottom_row.addWidget(thermal_block, stretch=1)
        bottom_row.addWidget(throttle_block, stretch=1)
        main_layout.addLayout(bottom_row, stretch=BOTTOM_ZONE_STRETCH)

        self.setCentralWidget(central_widget)

    #-------------- Dashboard options -------------
    def set_mode(self, mode):
        """Show the given drive mode; unknown values display as a grey '--'."""
        text, color = DRIVE_MODES.get(mode, ("--", "#8A8A9F"))
        self.mode = mode
        self.mode_value.setText(text)
        self.mode_value.setStyleSheet(f"color: {color};")

    #---------------- PyQT slots ---------------
    @pyqtSlot(float, int, int, int)
    def handle_motor(self, speed, temp, throttle, mode):
        """Runs in the GUI thread whenever the worker emits new motor telemetry."""
        # Watchdog Flags
        self.last_motor_rx = time.monotonic() # update the last received time for motor stats
        self.motor_stale = False # reset the stale flag since we just received a message
        # Updating GUI
        self.speed_val.setText(f"{speed:.0f}")
        self.speed_error.setText("")
        self.lbl_temp_val.setText(f"{temp}°C")
        self.throttle_value.setText(f"{throttle}%")
        # set normal colors after potential errors
        self.speed_val.setStyleSheet("color: " + COLOR_THERMAL + ";")
        self.lbl_temp_val.setStyleSheet("color: " + COLOR_THERMAL + ";")
        self.throttle_value.setStyleSheet("color: " + COLOR_MUTED + ";")
        # In local test mode the M key owns the mode display, so ignore CAN's
        if not LOCAL_MODE_TEST and mode != self.mode:
            self.set_mode(mode)

    @pyqtSlot(int)
    def handle_battery(self, soc):
        """Runs in the GUI thread whenever the worker emits new battery telemetry."""
        # Watchdog Flags
        self.last_battery_rx = time.monotonic() # update the last received time for battery stats
        self.battery_stale = False # reset the stale flag since we just received a message
        # Updating GUI
        self.bat_error.setText("")
        self.progress_soc.setFormat("%p%") # resets the format to percentage
        self.progress_soc.setValue(soc)

    @pyqtSlot(str)
    def handle_error(self, err_msg):
        self.error_value.setText(f"{err_msg}")
        self.schedule_retry()
        print(f"CAN FAULT: {str(err_msg)}", file=sys.stderr)

    @pyqtSlot()
    def clear_error(self):
        self.error_value.clear()

    #--------------- Life Cycle Functions -------------
    def keyPressEvent(self, event):
        """Test hook: M cycles ECO -> NORMAL -> SPORT while LOCAL_MODE_TEST is on."""
        if LOCAL_MODE_TEST and event.key() == Qt.Key.Key_M:
            self.set_mode((self.mode + 1) % len(DRIVE_MODES))
        else:
            super().keyPressEvent(event) # let Qt handle all other keys

    def closeEvent(self, event):
        """Stop the CAN thread cleanly before the window closes."""
        sd_notify("STOPPING=1") # notify external watchdog
        self.closing = True
        self.worker.stop()
        event.accept()

    #----------------- Error Handler Functions
    def check_staleness(self):
        now = time.monotonic()

        # motor_stale is True if the last motor message was received more than MOTOR_TIMEOUT_S seconds ago
        motor_timed_out = (self.last_motor_rx is None or
                    now - self.last_motor_rx > MOTOR_TIMEOUT_S)
        if motor_timed_out and not self.motor_stale:
            self.motor_stale = True
            self.show_motor_no_data()

        # same for battery_stale
        battery_timed_out = (self.last_battery_rx is None or
                            now - self.last_battery_rx > BATTERY_TIMEOUT_S)
        if battery_timed_out and not self.battery_stale:
            self.battery_stale = True
            self.show_battery_no_data()

    def schedule_retry(self):
        """will retry the worker after the delay time if app is still open"""
        if not self.closing:
            QTimer.singleShot(RETRY_DELAY_MS, self.retry_worker)

    def retry_worker(self):
        """retry starting the worker, check that thread isnt running and that app isnt closing"""
        if self.closing:
            return
        if self.worker.isRunning():
            self.schedule_retry()      # thread hasn't finished yet, check again later
        else:
            self.worker.start()

    def worker_healthy(self):
        if not self.worker.isRunning():
            return True      # dead or retrying: the dashboard already shows CAN FAULT
        return time.monotonic() - self.worker.heartbeat < WORKER_STALL_S

    def ping_watchdog(self):
        if self.worker_healthy():
            sd_notify("WATCHDOG=1")

    #----------------- UI Block Builders -----------------
    def build_error_block(self):
        """CAN fault text; lives in the top zone (under MODE) so it is never hidden."""
        error_block = QVBoxLayout()

        self.error_value = QLabel("")
        self.error_value.setFont(QFont("Courier", 11))
        self.error_value.setStyleSheet("color: " + COLOR_ERROR + ";")
        self.error_value.setWordWrap(True)
        self.error_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)

        error_block.addWidget(self.error_value)
        return error_block

    def build_speed_block(self):
        speed_block = QVBoxLayout()
        speed_block.setSpacing(0)

        self.speed_val = QLabel("0")
        self.speed_val.setFont(QFont("sans-serif", 120, QFont.Weight.Bold))
        self.speed_val.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)

        lbl_speed_unit = QLabel("MPH")
        lbl_speed_unit.setFont(QFont("sans-serif", 18))
        lbl_speed_unit.setStyleSheet("color: " + COLOR_MUTED + ";")
        lbl_speed_unit.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.speed_error = QLabel("")
        self.speed_error.setFont(QFont("Courier", 13))
        self.speed_error.setStyleSheet("color: " + COLOR_ERROR + ";")
        self.speed_error.setAlignment(Qt.AlignmentFlag.AlignCenter)

        speed_block.addWidget(self.speed_val)
        speed_block.addWidget(lbl_speed_unit)
        speed_block.addWidget(self.speed_error)
        speed_block.addStretch(1)
        return speed_block

    def build_mode_block(self):
        """Drive mode on top, CAN fault text directly beneath it."""
        mode_block = QVBoxLayout()
        mode_block.setSpacing(2)

        mode_title = QLabel("MODE")
        mode_title.setFont(QFont("sans-serif", 11, QFont.Weight.Bold))
        mode_title.setStyleSheet("color: " + COLOR_TITLE + ";")
        mode_title.setAlignment(Qt.AlignmentFlag.AlignRight)

        self.mode_value = QLabel("NORMAL")
        self.mode_value.setFont(QFont("sans-serif", 24, QFont.Weight.Bold))
        self.mode_value.setAlignment(Qt.AlignmentFlag.AlignRight)

        mode_block.addWidget(mode_title)
        mode_block.addWidget(self.mode_value)
        mode_block.addSpacing(12)
        mode_block.addLayout(self.build_error_block())
        mode_block.addStretch(1)
        return mode_block

    def build_battery_block(self):
        battery_block = QVBoxLayout()
        battery_block.setSpacing(2)

        lbl_bat = QLabel("BATTERY %") # battery pack state of charge
        lbl_bat.setFont(QFont("sans-serif", 11, QFont.Weight.Bold))
        lbl_bat.setStyleSheet("color: " + COLOR_TITLE + ";")

        self.progress_soc = QProgressBar()
        self.progress_soc.setRange(0, 100)
        self.progress_soc.setValue(100)
        self.progress_soc.setFixedHeight(40)
        self.progress_soc.setFont(QFont("sans-serif", 16, QFont.Weight.Bold))
        # Styled once here (not per frame) so Qt doesn't re-polish on every update
        self.progress_soc.setStyleSheet(
            "QProgressBar { background-color: #1A1A24; border: 1px solid #3A3A4A;"
            " border-radius: 6px; color: #FFFFFF; text-align: center; }"
            "QProgressBar::chunk { background-color: #55FF88; border-radius: 5px; }"
        )

        self.bat_error = QLabel("")
        self.bat_error.setFont(QFont("Courier", 11))
        self.bat_error.setStyleSheet("color: " + COLOR_ERROR + ";")
        self.bat_error.setWordWrap(True)

        battery_block.addWidget(lbl_bat)
        battery_block.addWidget(self.progress_soc)
        battery_block.addWidget(self.bat_error)
        battery_block.addStretch(1)
        return battery_block

    def build_thermal_block(self):
        thermal_block = QVBoxLayout()
        thermal_block.setSpacing(0)

        lbl_temp_title = QLabel("MOTOR TEMP")
        lbl_temp_title.setFont(QFont("sans-serif", 11, QFont.Weight.Bold))
        lbl_temp_title.setStyleSheet("color: " + COLOR_TITLE + ";")
        lbl_temp_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.lbl_temp_val = QLabel("0°C")
        self.lbl_temp_val.setFont(QFont("sans-serif", 28, QFont.Weight.Bold))
        self.lbl_temp_val.setStyleSheet("color: " + COLOR_THERMAL + ";")
        self.lbl_temp_val.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        thermal_block.addWidget(lbl_temp_title)
        thermal_block.addWidget(self.lbl_temp_val)
        thermal_block.addStretch(1)
        return thermal_block

    def build_throttle_block(self):
        throttle_block = QVBoxLayout()
        throttle_block.setSpacing(0)

        throttle_title = QLabel("THROTTLE")
        throttle_title.setFont(QFont("sans-serif", 11, QFont.Weight.Bold))
        throttle_title.setStyleSheet("color: " + COLOR_TITLE + ";")
        throttle_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.throttle_value = QLabel("0%")
        self.throttle_value.setFont(QFont("sans-serif", 28, QFont.Weight.Bold))
        self.throttle_value.setStyleSheet("color: " + COLOR_MUTED + ";")
        self.throttle_value.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        throttle_block.addWidget(throttle_title)
        throttle_block.addWidget(self.throttle_value)
        throttle_block.addStretch(1)
        return throttle_block

    #----------------- Block Helpers ------------------
    def wrap_fixed(self, layout, width):
        """Put a layout in a fixed-width container so side blocks are symmetric."""
        layout.setContentsMargins(0, 0, 0, 0)
        container = QWidget()
        container.setLayout(layout)
        container.setFixedWidth(width)
        self.debug_border(container)
        return container

    def wrap_stretch(self, layout):
        """Put a layout in a QWidget to add style if needed, 
        currently doesnt do much except debug borders"""
        layout.setContentsMargins(0, 0, 0, 0)
        container = QWidget()
        container.setLayout(layout)
        self.debug_border(container)
        return container
    
    def debug_border(self, widget):
        """Outline a container so layout problems are visible. No-op when off."""
        if DEBUG_BORDERS:
            widget.setObjectName("dbgBox")
            widget.setStyleSheet("QWidget#dbgBox { border: 1px solid #FF00FF; }")
            
    #----------------- No Data Handlers -----------------
    def show_motor_no_data(self):
        # set text colors to show stale
        self.speed_val.setStyleSheet("color: " + COLOR_STALE + ";")
        self.throttle_value.setStyleSheet("color: " + COLOR_STALE + ";")
        self.lbl_temp_val.setStyleSheet("color: " + COLOR_STALE + ";")
        self.speed_error.setText("ERR: Motor Data Stale") # set error text
        self.set_mode(-1) # unknown mode, shows "--" in grey

    def show_battery_no_data(self):
        self.progress_soc.setValue(0)
        self.bat_error.setText("ERR: Battery SOC Stale")
        #self.progress_soc.setFormat("--")
        #self.progress_soc.setTextVisible(True)
        #self.progress_soc.setStyleSheet("color: " + COLOR_MUTED + ";")
        



if __name__ == '__main__':
    app = QApplication(sys.argv)
    dash = DashboardWindow()
    dash.showFullScreen()
    sd_notify("READY=1") # ping external watchdog that it is ready
    sys.exit(app.exec())