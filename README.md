# KinesisFreestyle2iPadOS
Kinesis Freestyle2 PC (KB800 / RP2040) iPadOS HID Patcher

`patch_kb800.py` is a lightweight, dependency-free Python script that fixes a USB HID descriptor bug in the **Kinesis Freestyle2 PC (KB800, RP2040 / `BA` hardware revision)** firmware so that it works reliably on **iPadOS** (including external docks and KVM setups).

> **Note:** No Kinesis firmware files (original or patched) are included in this repository. Users must download the official `.uf2` firmware directly from Kinesis and apply this patch locally.

---

## The Problem

When connected to an iPad (e.g., via a USB-C dock or monitor hub), the Kinesis Freestyle2 PC (`VID:PID 29EA:800A`) enumerates cleanly over USB and binds to `AppleUserUSBHostHIDDevice`, **but `AppleUserHIDEventDriver` never attaches beneath `IOHIDInterface`**. As a result, `backboardd` never receives keystrokes and the keyboard is completely unresponsive.

### Root Cause
In the stock RP2040 firmware, a single USB HID interface bundles four Report-ID collections:
1. **Report ID `1`:** Keyboard
2. **Report ID `2`:** Mouse
3. **Report ID `3`:** Consumer Control (media/hotkeys)
4. **Report ID `4`:** **Game Pad** (6 axes, hat switch, 32 buttons)

Additionally, the device descriptor advertises `iSerialNumber = 3`, which fails to return a valid string descriptor on Windows and reads empty (`""`) on iPadOS.

Truncating the HID Report Descriptor to exclude **Report ID `4` (Game Pad)** and setting **`iSerialNumber = 0`** resolves the issue completely with **no loss of keyboard, media, or hotkey functionality**.

---

## What the Patch Changes (v1.33)

The script unpacks the `.uf2` flash blocks, applies an in-place 3-byte patch outside the RP2040 `boot2` region, and writes a new `.uf2` file:

| Field | Stock `v1.33` | Patched (`nogame`) | Effect |
| :--- | :--- | :--- | :--- |
| `iSerialNumber` (Device Desc) | `0x03` | `0x00` | Removes broken empty serial string reference |
| `wDescriptorLength` (HID Desc) | `239` (`0x00EF`) | `171` (`0x00AB`) | Drops Report ID `4` (Game Pad); keeps KB, Mouse, Consumer |

*(Confirmed working on iPad Pro `iPad13,8`, iPadOS `27.2.1` / `24B156`, KB800PBUS20 `BA` revision.)*

---

## Requirements

* **Python 3.8+** (uses standard library only; no `pip install` required)
* Official unencrypted **Kinesis Freestyle2 PC `v1.33` `.uf2` firmware** (from Kinesis support / downloads https://kinesis-ergo.com/download/freestyle2-usb-firmware-v1-33-pc)

---

## Usage

### 1. Inspect the firmware
Verify that your `.uf2` file matches the expected descriptor layout before patching:

```bash
python patch_kb800.py kb800_v133.uf2 inspect
```

You should see `1` match each for the Device, Config, and Report descriptors, and:
```text
matches exact 239 B 4-collection layout = True
```

### 2. Generate the patched firmware (`nogame` recommended)
```bash
python patch_kb800.py kb800_v133.uf2 nogame
```

This creates `kb800_v133_nogame.uf2` in the same directory.

### Optional Patch Modes
If you want to experiment or test on other OS versions:
* `serial` — Sets `iSerialNumber = 0` only (keeps all 4 collections, `239 B`).
* `nogame` — **(Recommended)** Sets `iSerialNumber = 0` and drops Game Pad (`171 B`). Keeps Keyboard, Mouse, and Consumer keys.
* `kbcons` — Sets `iSerialNumber = 0` and keeps Keyboard + Consumer only (`92 B`).
* `kbonly` — Sets `iSerialNumber = 0` and keeps Keyboard only (`67 B`).
* `--nonboot` — Optional flag to force `bInterfaceSubClass = 0` and `bInterfaceProtocol = 0` (already the default on `v1.33`; mainly useful for `v1.37`).

---

## Flashing to the Keyboard

1. Put the Kinesis Freestyle2 into **RP2040 bootloader mode** (it will mount as a USB mass-storage drive named `RPI-RP2`).
2. Copy `kb800_v133_nogame.uf2` onto the `RPI-RP2` drive.
3. The keyboard will automatically reboot and re-enumerate with the patched descriptors.

### Recovery & Safety
* **Unbrickable bootloader:** The RP2040 `RPI-RP2` bootloader resides in mask ROM. If a patched image ever fails to enumerate, simply re-enter bootloader mode and copy your original untouched `kb800_v133.uf2` back onto the drive.
* **Keep a backup:** Store your untouched `kb800_v133.uf2` alongside the patched file. Official Kinesis firmware updates will overwrite this patch until the bug is fixed upstream.

---

## Disclaimer & Legal

* This project is an independent community workaround and is **not affiliated with, endorsed by, or supported by Kinesis Corporation**.
* **No proprietary firmware binaries are distributed here.** You are solely responsible for obtaining the official firmware and modifying your own hardware at your own risk.
* Use of this script is provided "as is", without warranty of any kind.
