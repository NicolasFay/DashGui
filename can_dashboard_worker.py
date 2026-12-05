import time
import can
from PyQt6.QtCore import QThread, pyqtSignal
import config as cfg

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
        bus = None

        try:
            bus = can.interface.Bus(interface=cfg.CAN_INTERFACE, channel=cfg.CAN_CHANNEL, bitrate=cfg.CAN_BITRATE)
            self.bus_opened.emit()

            while not self.isInterruptionRequested():
                self.heartbeat = time.monotonic() # loop is still running
                # Short timeout so the loop can notice running=False quickly
                message = bus.recv(timeout=0.05)
                if message is None:
                    continue
                     
                # Process the received CAN message based on its arbitration ID
                if message.arbitration_id == cfg.ID_MOTOR_STATS:
                    if len(message.data) < 5:
                        continue          # bad frame: skip it, keep the thread alive

                    # speed is two bytes combined into one 16-bit number and scaled by 0.1
                    speed = ((message.data[0] << 8) | message.data[1]) * 0.1
                    self.motor_updated.emit(speed, message.data[2], message.data[3], message.data[4])
                elif message.arbitration_id == cfg.ID_BATTERY_STATS:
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
        self.requestInterruption()
        self.wait()