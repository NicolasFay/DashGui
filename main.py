import sys
from can_dashboard_worker import CANDashboardWorker
from external_watchdog import sd_notify, watchdog_interval_ms
from dashboard_window import DashboardWindow
from PyQt6.QtWidgets import QApplication

if __name__ == '__main__':
    app = QApplication(sys.argv)
    dash = DashboardWindow()
    dash.showFullScreen()
    sd_notify("READY=1") # ping external watchdog that it is ready
    sys.exit(app.exec())