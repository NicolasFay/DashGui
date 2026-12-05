import time
import sys
from PyQt6.QtCore import pyqtSlot, Qt, QTimer
from PyQt6.QtWidgets import (QMainWindow, QWidget,
                             QLabel, QProgressBar, QVBoxLayout, QHBoxLayout)
from PyQt6.QtGui import QFont

from external_watchdog import sd_notify, watchdog_interval_ms
from can_dashboard_worker import CANDashboardWorker
from ui_builders import UIBuilderMixin
import config as cfg


class DashboardWindow(UIBuilderMixin, QMainWindow): # GUI Thread
    def __init__(self, local_mode_test=False):
        super().__init__()
        self.local_mode_test = local_mode_test
        self.init_gui()
        self.set_mode(self.local_mode_test)
        self.show_motor_no_data()
        self.show_battery_no_data()

        # time last message received, None being no message has been received yet, good for startup
        self.last_motor_rx = None 
        self.last_battery_rx = None 
        # flags to indicate if the last message is stale
        self.motor_stale = True
        self.battery_stale = True

        self.watchdog_timer = QTimer(self) # timer to check for stale messages
        self.watchdog_timer.timeout.connect(self.check_staleness)
        self.watchdog_timer.start(cfg.STALE_CHECK_MS)    # check 10x per second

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

    def init_gui(self):
        self.setWindowTitle("EV Digital Instrument Cluster")
        self.setFixedSize(cfg.SCREEN_WIDTH, cfg.SCREEN_HEIGHT)
        self.setStyleSheet(f"QMainWindow {{ background-color: {cfg.BLACK}; }}")

        central_widget = QWidget()
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(
            cfg.CONTENT_MARGIN_LEFT,
            cfg.CONTENT_MARGIN_TOP,
            cfg.CONTENT_MARGIN_RIGHT,
            cfg.CONTENT_MARGIN_BOTTOM
            )
        main_layout.setSpacing(0)

        # ---- Top zone (always visible): battery | speed | mode + CAN fault ----
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        battery_block = self.wrap_fixed(self.build_battery_block(), cfg.SIDE_WIDTH)
        speed_block = self.wrap_stretch(self.build_speed_block())
        mode_block = self.wrap_fixed(self.build_mode_block(), cfg.SIDE_WIDTH)

        top_row.addWidget(battery_block)
        top_row.addWidget(speed_block, stretch=1)
        top_row.addWidget(mode_block)
        main_layout.addLayout(top_row, stretch=cfg.TOP_ZONE_STRETCH)

        # ---- Bottom zone (partly behind the wheel): secondary readouts ----
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(40)
        thermal_block = self.wrap_stretch(self.build_thermal_block())
        throttle_block = self.wrap_stretch(self.build_throttle_block())

        bottom_row.addWidget(thermal_block, stretch=1)
        bottom_row.addWidget(throttle_block, stretch=1)
        main_layout.addLayout(bottom_row, stretch=cfg.BOTTOM_ZONE_STRETCH)

        self.setCentralWidget(central_widget)

    #-------------- Dashboard options -------------
    def set_mode(self, mode):
        """Show the given drive mode; unknown values display as a grey '--'."""
        text, color = cfg.DRIVE_MODES.get(mode, cfg.DRIVE_MODE_FALLBACK)
        self.mode = mode
        self.mode_value.setText(text)
        self.mode_value.setStyleSheet(f"color: {color};")

    #---------------- PyQT slots ---------------
    @pyqtSlot(float, int, int, int)
    def handle_motor(self, speed, temp, throttle, mode):
        """Runs in the GUI thread whenever the worker emits new motor telemetry."""
        self.last_motor_rx = time.monotonic() # update the last received time for motor stats
        if self.motor_stale:
            self.motor_stale = False # reset the stale flag since we just received a message
            self.show_motor_ok() # reset colors and clear error flags

        # Updating GUI
        self.speed_val.setText(f"{speed:.0f}")
        self.lbl_temp_val.setText(f"{temp}°C")
        self.throttle_value.setText(f"{throttle}%")

        # In local test mode the M key owns the mode display, so ignore CAN's
        if self.local_mode_test:
            self.set_mode(mode)

    @pyqtSlot(int)
    def handle_battery(self, soc):
        """Runs in the GUI thread whenever the worker emits new battery telemetry."""
        # Watchdog Flags
        self.last_battery_rx = time.monotonic() # update the last received time for battery stats

        if self.battery_stale:
            self.battery_stale = False # reset the stale flag since we just received a message
            self.show_battery_ok() # reset colors

        # Updating GUI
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
        if self.local_mode_test and event.key() == Qt.Key.Key_M:
            self.set_mode((self.local_mode_test + 1) % len(cfg.DRIVE_MODES))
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
                    now - self.last_motor_rx > cfg.MOTOR_TIMEOUT_S)
        if motor_timed_out and not self.motor_stale:
            self.motor_stale = True
            self.show_motor_no_data()

        # same for battery_stale
        battery_timed_out = (self.last_battery_rx is None or
                            now - self.last_battery_rx > cfg.BATTERY_TIMEOUT_S)
        if battery_timed_out and not self.battery_stale:
            self.battery_stale = True
            self.show_battery_no_data()

    def schedule_retry(self):
        """will retry the worker after the delay time if app is still open"""
        if not self.closing:
            QTimer.singleShot(cfg.RETRY_DELAY_MS, self.retry_worker)

    def retry_worker(self):
        """retry starting the worker, check that thread isnt running and that app isnt closing"""
        if self.closing:
            return
        if self.worker.isRunning():
            self.schedule_retry() # thread hasn't finished yet, check again later
        else:
            self.worker.start()

    def worker_healthy(self):
        if not self.worker.isRunning():
            return True      # dead or retrying: the dashboard already shows CAN FAULT
        return time.monotonic() - self.worker.heartbeat < cfg.WORKER_STALL_S

    def ping_watchdog(self):
        if self.worker_healthy():
            sd_notify("WATCHDOG=1")

    #----------------- No Data Handlers -----------------
    # set text and text colors to show staleness
    def show_motor_no_data(self):
        self.speed_val.setStyleSheet("color: " + cfg.COLOR_STALE + ";")
        self.throttle_value.setStyleSheet("color: " + cfg.COLOR_STALE + ";")
        self.lbl_temp_val.setStyleSheet("color: " + cfg.COLOR_STALE + ";")
        self.speed_error.setText("ERR: Motor Data Stale") # set error text
        self.set_mode(cfg.UNKNOWN_MODE)

    def show_battery_no_data(self):
        self.progress_soc.setValue(0)
        self.bat_error.setText("ERR: Battery SOC Stale")
        #self.progress_soc.setFormat("--")
        #self.progress_soc.setTextVisible(True)
        #self.progress_soc.setStyleSheet("color: " + COLOR_MUTED + ";")

    def show_motor_ok(self):
        # set normal colors after potential errors
        self.speed_val.setStyleSheet("color: " + cfg.COLOR_THERMAL + ";")
        self.lbl_temp_val.setStyleSheet("color: " + cfg.COLOR_THERMAL + ";")
        self.throttle_value.setStyleSheet("color: " + cfg.COLOR_MUTED + ";")
        self.speed_error.setText("")

    def show_battery_ok(self):
        self.bat_error.setText("")
        self.progress_soc.setFormat("%p%") # resets the format to percentage

