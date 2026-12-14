# F407 CAN Bootloader

This is the first STM32F407 CAN OTA bootloader for the HGRobot chassis board.

## Flash Layout

- Total Flash from the existing F407_Chassis linker script: 512KB
- Bootloader: `0x08000000` to `0x0800FFFF`, 64KB, sectors 0-3
- App: `0x08010000` to `0x0807FFFF`, 448KB, sectors 4-7

The old F407_Chassis App address was `0x08000000`. The relocated App address is `0x08010000`.

## CAN

- CAN1, classic CAN 2.0, 8-byte frames
- Bitrate: 500000
- Pins: PB8 CAN1_RX, PB9 CAN1_TX

## Protocol IDs

- `0x700`: bootloader command
- `0x701`: bootloader data
- `0x702`: bootloader ACK
- `0x703`: bootloader status
- `0x710`: App command to reset into bootloader
- `0x711`: App ACK for reset into bootloader

## Build

From `D:\RBIDEPRO\firmware\F407_CAN_Bootloader`:

```powershell
cmake --preset Release
cmake --build --preset Release
```

The build produces `build\Release\F407_CAN_Bootloader.elf` and `F407_CAN_Bootloader.bin`.

## First Flash

1. Build this bootloader.
2. Flash `F407_CAN_Bootloader.elf` to `0x08000000` using ST-LINK.
3. Build the relocated `F407_Chassis` App after its linker script moves Flash to `0x08010000`.
4. Flash the relocated App image to `0x08010000` using ST-LINK.

After that, future App updates can be sent over CAN through the RDK `f407_can_ota.py` tool.

## Behavior

On each reset, the bootloader waits about 3 seconds for OTA commands. If no OTA starts and the App vector table at `0x08010000` is valid, it jumps to the App. If update fails, the bootloader stays available for another OTA attempt.
