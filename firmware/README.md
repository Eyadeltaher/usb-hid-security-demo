# USB HID Keystroke Injector Firmware

> **⚠️ EDUCATIONAL & RESEARCH DISCLAIMER**  
> This firmware is developed strictly for **academic and educational purposes** as part of a Computer Organization & Security coursework project. It is designed to demonstrate the mechanics of USB Human Interface Device (HID) protocols, hardware-level trust assumptions, and keystroke dynamics within an **isolated virtual lab environment**.  
> **Unauthorized deployment against systems without explicit permission is strictly prohibited and illegal.** The authors assume no responsibility for any misuse of this code.

---

## 1. Hardware Architecture & Selection

This module runs on the **Arduino Pro Micro (ATmega32U4, 5V / 16MHz)**.

### Why ATmega32U4 (Arduino Pro Micro)?
* **Native USB Controller:** Unlike standard boards (such as the Arduino Uno or Nano) that rely on a secondary USB-to-Serial bridge chip (e.g., CH340 or ATmega16U2) and can only communicate over UART/Serial, the **ATmega32U4** features an integrated full-speed USB transceiver directly on the main microcontroller.
* **True HID Emulation:** Because of its native USB architecture, the microcontroller enumerates directly with the host operating system as a standard **USB HID Keyboard**, requiring zero custom drivers on the target machine.
* **Compact Form Factor:** Its small footprint makes it ideal for hardware security demonstrations and portable prototyping.

---

## 2. Key Features & Evasion Mechanics

* **Human-Like Keystroke Dynamics:** Instead of injecting payloads at machine speed (which triggers heuristic behavioral detection based on unnatural typing rates), the `typeSlowly()` function introduces a randomized inter-keystroke delay between **30 ms and 90 ms** (`random(30, 90)`).
* **Hardware Entropy Seeding:** Uses floating analog pin noise (`randomSeed(analogRead(A0))`) during initialization so that keystroke timing intervals vary across every execution cycle.
* **Chunked Command Delivery:** Separates the command into logical segments (`curl` flags, URL, and execution arguments) with `400 ms` pauses to prevent terminal input buffer overflows and mimic natural typing pauses.
* **Non-Intrusive Visual Telemetry:** Uses the onboard `TX_LED` (Pin 17) and `RX_LED` (Pin 30) with active-low logic to signal each execution stage without relying on serial monitors.

---

## 3. Firmware Execution Workflow

1. **Initialization (`setup()`):**
   * Configures `TX_LED` and `RX_LED` as outputs (active-low; `HIGH` turns them off).
   * Blinks both LEDs 3 times to confirm power-on and board readiness.
   * Seeds the pseudo-random number generator using floating analog noise from `A0`.
2. **USB Enumeration Window (`loop()`):**
   * Waits `2000 ms`, initializes the USB HID stack via `Keyboard.begin()`, and waits an additional `1500 ms` to ensure the host OS completes device enumeration.
3. **Terminal Invocation (Linux Target):**
   * Blinks `RX_LED` twice, then sends the `Ctrl + Alt + T` key combination to launch the system terminal, followed by a `1500 ms` delay for window focus.
4. **Staged Payload Delivery:**
   * Blinks `TX_LED` twice, then types the payload command using `typeSlowly()` to fetch the binary from the configured endpoint into `/tmp/keylogger`, assign executable permissions (`chmod +x`), and run it in the background (`&`).
   * Dispatches `KEY_RETURN` and releases all modifier/key states (`Keyboard.releaseAll()`).
5. **Completion & Execution Halt:**
   * Flashes both `TX_LED` and `RX_LED` simultaneously 5 times to indicate payload dispatch completion.
   * Enters an infinite idle loop (`while (true)`) to prevent repeated injection while the device remains plugged in.

---

## 4. LED Status Reference

| LED Signal | Stage | Meaning |
| :--- | :--- | :--- |
| `TX_LED` (3x) → `RX_LED` (3x) | Boot (`setup`) | Firmware initialized and entropy seeded. |
| `TX_LED` Solid ON | Enumeration | USB HID keyboard stack active; waiting for host OS. |
| `RX_LED` (2x fast) | Shortcut | Dispatching `Ctrl + Alt + T` to open terminal. |
| `TX_LED` (2x fast) | Injection | Typing payload command into terminal. |
| `TX_LED` + `RX_LED` (5x sync) | Complete | Payload executed; device entering idle halt state. |

---

## 5. Setup & Flashing Instructions

### Prerequisites
* **Arduino IDE** (v1.8.x or v2.x)
* **SparkFun AVR Boards** package installed via Boards Manager (`https://raw.githubusercontent.com/sparkfun/Arduino_Boards/main/IDE_Board_Manager/package_sparkfun_index.json`)
* Built-in `Keyboard.h` library

### Configuration & Upload
1. Open `firmware/hid_injector.ino` in the Arduino IDE.
2. Update `payloadURL` with your active lab server endpoint before compiling.
3. Navigate to **Tools → Board → SparkFun AVR Boards** and select **SparkFun Pro Micro**.
4. Navigate to **Tools → Processor** and select **ATmega32U4 (5V, 16 MHz)**. *(Warning: Selecting the 3.3V/8MHz variant on a 5V board will lock the USB bootloader).*
5. Select the assigned **Port** and click **Upload**.

---

## 6. Recovery & Reprogramming (Bootloader Mode)

Because this firmware actively emulates a keyboard and halts in a `while(true)` loop after execution, reprogramming the board requires manual bootloader entry:

1. Connect a jumper wire between the **`RST`** and **`GND`** pins.
2. **Double-tap** `RST` to `GND` (connect and disconnect twice within 750 ms).
3. The Pro Micro will enter **Bootloader Mode** for **8 seconds**, exposing a temporary COM port.
4. Click **Upload** in the Arduino IDE immediately after the double-tap (or click Upload first and double-tap `RST` right as the IDE status switches from *Compiling* to *Uploading*).
