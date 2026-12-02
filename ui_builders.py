# UI Block Builders
from PyQt6.QtWidgets import (QWidget, QLabel, QProgressBar, QVBoxLayout)
from PyQt6.QtGui import QFont
from PyQt6.QtCore import Qt
import config as cfg

class UIBuilderMixin:
    def build_error_block(self):
        """CAN fault text; lives in the top zone (under MODE) so it is never hidden."""
        error_block = QVBoxLayout()

        self.error_value = QLabel("")
        self.error_value.setFont(QFont("Courier", 11))
        self.error_value.setStyleSheet("color: " + cfg.COLOR_ERROR + ";")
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
        lbl_speed_unit.setStyleSheet("color: " + cfg.COLOR_MUTED + ";")
        lbl_speed_unit.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.speed_error = QLabel("")
        self.speed_error.setFont(QFont("Courier", 13))
        self.speed_error.setStyleSheet("color: " + cfg.COLOR_ERROR + ";")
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
        mode_title.setStyleSheet("color: " + cfg.COLOR_TITLE + ";")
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
        lbl_bat.setStyleSheet("color: " + cfg.COLOR_TITLE + ";")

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
        self.bat_error.setStyleSheet("color: " + cfg.COLOR_ERROR + ";")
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
        lbl_temp_title.setStyleSheet("color: " + cfg.COLOR_TITLE + ";")
        lbl_temp_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.lbl_temp_val = QLabel("0°C")
        self.lbl_temp_val.setFont(QFont("sans-serif", 28, QFont.Weight.Bold))
        self.lbl_temp_val.setStyleSheet("color: " + cfg.COLOR_THERMAL + ";")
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
        throttle_title.setStyleSheet("color: " + cfg.COLOR_TITLE + ";")
        throttle_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.throttle_value = QLabel("0%")
        self.throttle_value.setFont(QFont("sans-serif", 28, QFont.Weight.Bold))
        self.throttle_value.setStyleSheet("color: " + cfg.COLOR_MUTED + ";")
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
        if cfg.DEBUG_BORDERS:
            widget.setObjectName("dbgBox")
            widget.setStyleSheet("QWidget#dbgBox { border: 1px solid #FF00FF; }")