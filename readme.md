# Tangential Knife Control for Inkscape

A clean and simple Inkscape extension for controlling a tangential knife (steered A-axis cutter) with pneumatic lift/drop. This tool is a modern, lightweight alternative to complex Gcodetools, optimized for Inkscape 1.4+.

## Goal

To provide a robust and easy-to-use G-code generator for tangential cutting heads, supporting:
- **Accurate Tangent Steering:** Calculates the exact angle for the knife (A/C axis).
- **Pneumatic Control:** Uses M-codes (e.g., M54/M55) for knife Up/Down instead of Z-axis moves.
- **Smart Cornering:** Automatically lifts and rotates the blade at sharp corners to prevent material tearing.
- **Optimized Sorting:** Automatically cuts small holes first, then large parts, and finally open cuts.

## Installation

### 1. Install Plugin Files
Copy the `tangential_knife.inx` and `tangential_knife.py` files to your Inkscape extensions directory:
- **Windows:** `%APPDATA%\inkscape\extensions\`
- **Linux:** `~/.config/inkscape/extensions/`

### 2. Install Dependencies
This plugin requires **Numpy**.
- **Windows:** Open Command Prompt as Administrator, navigate to Inkscape's bin folder (e.g., `cd "C:\Program Files\Inkscape\bin"`), and run:
  ```cmd
  python.exe -m pip install numpy
  ```
- **Linux:**
  ```bash
  sudo apt install python3-numpy
  ```

## Usage

1. **Prepare your design:**
   - Create your cutting paths in Inkscape.
   - Convert objects to paths (`Path > Object to Path` or `Ctrl+Shift+C`).

2. **Select paths:** Select all the objects you want to cut.

3. **Run the Extension:**
   - Go to `Extensions > Manufacturing > Tangential Knife Control`.

4. **Configure Parameters:**
   - **Feed Rate:** Cutting speed.
   - **Corner Lift Angle:** Threshold angle to lift the knife (e.g., 30°).
   - **Commands:** Set your specific M-codes for Knife Down/Up (e.g., M54/M55).
   - **Axis Settings:** Set the axis letter (A or C) and offset.

5. **Generate:** Click **Apply**. The G-code will be saved to the specified file (default `output.ngc`).

## Output

The plugin generates standard G-code:
- `G1`: Cutting moves.
- `M54/M55`: Knife Down/Up control.
- `A/C`: Axis rotation commands.
