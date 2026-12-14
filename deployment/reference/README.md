# Historical deployment reference / 历史部署参考

These files are selected from the previously used RBIDEPRO deployment tools. They are preserved for developer study and comparison with the actual RDK runtime. They are not a universal installer, are not a vendor camera SDK, and do not prove that a new target is compatible. The actual device files may be newer.

- `rdk/camera_boot_v4.py`: mono-camera recovery/startup reference, from the mono boot V4 package.
- `rdk/can_boot_v4.py`: bounded CAN startup settle reference, from the later CAN boot settle package.
- `rdk/eth_inventory.py`: direct Ethernet read-only device inventory reference.
- `rdk/remote_connect.sh`: historical connection handoff with PC reachability preflight.
- `rdk/remote_camera_recover.sh`: camera frame/health recovery helper.

These files assume the historical board layout, local user, service names, and paths. Do not execute them without reviewing target-specific dependencies and maintaining motor-power isolation. In particular, the camera recovery references expect an existing installed camera capture/codec/viewer stack; they do not contain or install that complete stack. The historical network helper may still need WebSocket registration diagnostics on a different PC/network.

They are deliberately kept separate from the core Agent source. No live device configuration, private keys, or Wi-Fi passwords should be included here.

- `windows/read_inventory.ps1`: minimal, read-only direct-link discovery example for PowerShell 5.1. It intentionally does not require a live camera, change network settings, or attempt SSH handoff. It expects the inventory service and its original protocol on the selected RDK.
