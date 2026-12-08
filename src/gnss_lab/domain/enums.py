"""Domain enumerations."""

from enum import Enum


class DeviceBackend(Enum):
    MOCK = "Mock"
    HACKRF = "HackRF"
    BLADERF = "BladeRF"


class DeviceState(Enum):
    DISCONNECTED = "Disconnected"
    CONNECTED = "Connected"
    RUNNING = "Running"
    ERROR = "Error"


class FixQuality(Enum):
    NO_FIX = "No Fix"
    GPS_FIX = "GPS Fix"
    DGPS_FIX = "DGPS Fix"
    RTK_FIX = "RTK Fix"
    FLOAT_RTK = "Float RTK"
    ESTIMATED = "Estimated"
    MANUAL = "Manual"
    SIMULATION = "Simulation"


class Constellation(Enum):
    GPS = "GPS"
    GLONASS = "GLONASS"
    BEIDOU = "BeiDou"
    GALILEO = "Galileo"
    MULTI = "Multi-GNSS"
    UNKNOWN = "Unknown"


class SimulatorStatus(Enum):
    DISCONNECTED = "Disconnected"
    CONNECTED = "Connected"
    RUNNING = "Running"
    STOPPED = "Stopped"
    ERROR = "Error"
