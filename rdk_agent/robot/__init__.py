from .base import Chassis
from .can_chassis import CanChassis
from .virtual_chassis import VirtualChassis

__all__ = ["Chassis", "CanChassis", "VirtualChassis"]

# RBIDEPRO_V10_2_RX_ONLY_TOF: no changes to CAN TX, motors or LED.
from .tof_compat import enable_tof_observer
enable_tof_observer(CanChassis)

# RBIDEPRO_V104_WHEEL_NOFLASH_V2: passive CAN command monitor; no F407 changes.
from .wheel_feedback import enable_wheel_observer
enable_wheel_observer(CanChassis)
