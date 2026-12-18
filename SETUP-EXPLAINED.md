# Setup explained: Thingy:53 + Raspberry Pi 5 + AI HAT+ 2

What was installed on 16 Nov 2026, why, and what every command did. It follows the order of your setup guide (Parts 1–5).

---

## The big picture

```
 LAPTOP (Windows 11)                  RASPBERRY PI 5 (Linux, Trixie)           THINGY:53
 ───────────────────                  ──────────────────────────────           ─────────
 Write & build Thingy firmware  ──USB──────────────────────────────────────▶  runs firmware + TinyML
 Train AI models on the RTX 4050                                              (motion, sound…)
 Control the Pi over Wi-Fi ──SSH──▶  Camera Module 3 → AI HAT+ 2 (Hailo-10H)        │
                                     runs vision models + a local LLM     ◀──Bluetooth──┘
```

- **Laptop:** where you *develop*: write code, build firmware, train models.
- **Pi:** where vision AI *runs*. The **AI HAT+ 2** is an extra board with a **Hailo-10H NPU** (a chip built only for neural networks), much faster than the Pi's processor for AI.
- **Thingy:53:** a battery sensor node with its own small chip (nRF5340). It runs **TinyML**: tiny models that fit in its memory.

---

## Part 1 — Laptop

### What was already there
| Item | Version | What it is |
|---|---|---|
| Git | 2.46 | Version control: tracks changes to code |
| Node.js | 24 | JavaScript runtime. Needed by the Edge Impulse CLI |
| Python | 3.11 / 3.12 / 3.14 | Programming language for ML scripts |
| OpenSSH | 9.5 | Built into Windows. Lets you log into the Pi remotely |
| NVIDIA App | 11 | Manages the graphics driver |
| WSL2 | — | "Windows Subsystem for Linux". Already active because Docker Desktop uses it |

### 1.2 NVIDIA driver: updated by you
- You updated it in the NVIDIA App from **546.18 → 621.24** and restarted.
- **Why:** the driver also provides **CUDA**, NVIDIA's system that lets programs like PyTorch run calculations on the GPU. Newer PyTorch needs a newer driver.
- **Check:** `nvidia-smi` shows the GPU name and driver version.

### 1.4 VS Code and extensions
```
winget install --id Microsoft.VisualStudioCode ...
```
- **winget** is Windows' built-in package installer. `--id` picks the exact app, and `--silent` installs without clicking through screens. The override options ticked *Add to PATH* and *Open with Code*.

```
code --install-extension <name>
```
installed these extensions:

| Extension | Purpose |
|---|---|
| `ms-python.python` | Python editing, running, debugging |
| `ms-toolsai.jupyter` | Notebooks (`.ipynb`): code + results + plots in one file |
| `ms-vscode-remote.remote-ssh` | Open and edit files **on the Pi** from VS Code |
| `ms-vscode-remote.remote-wsl` | Open files inside WSL Ubuntu |
| `nordic-semiconductor.nrf-connect-extension-pack` | Nordic's tools: build, flash, and debug Thingy firmware |

### 1.5 Python environment for machine learning (`C:\edge-ai\.venv`)
```
py -3.12 -m venv .venv
```
- Creates a **virtual environment**: a private folder of Python packages for this project, so different projects can't break each other.
- `py -3.12` picks Python 3.12, which ML libraries support best.

```
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
```
- **pip** installs Python packages. This installs **PyTorch**, the deep-learning library, built for **CUDA 12.8**, so it uses your RTX 4050.

```
pip install ultralytics onnx onnxruntime bleak pyserial pandas matplotlib jupyter
```

| Package | Purpose |
|---|---|
| ultralytics | YOLO object detection: train and export models |
| onnx / onnxruntime | ONNX = a standard model file format; the Hailo compiler takes ONNX as input |
| bleak | Bluetooth Low Energy from Python, to talk to the Thingy |
| pyserial | Talk to devices over a USB serial (COM) port |
| pandas / matplotlib | Tables of data / plots |
| jupyter | Notebooks |

**Check (passed):** `torch.cuda.is_available()` printed **True** with **RTX 4050 Laptop GPU**, and a test calculation ran on the GPU.

**How you use it:** run Python as `C:\edge-ai\.venv\Scripts\python.exe`. In VS Code, choose this interpreter with Ctrl+Shift+P → *Python: Select Interpreter*. The guide's `Activate.ps1` command needs a PowerShell security change (`Set-ExecutionPolicy`); I left that for you to decide.

### 1.6 Edge Impulse CLI
```
npm install -g edge-impulse-cli --allow-scripts=serialport,sharp,@serialport/bindings
```
- **npm** is Node's package installer, and `-g` installs it globally as a command.
- **Edge Impulse** is a website for building TinyML models. The CLI connects the Thingy (via USB) to your Edge Impulse project so you can collect sensor data.
- `--allow-scripts=…`: the first install skipped building the USB-serial and image modules (npm blocks install scripts by default). This option let those two trusted modules finish building.
- **Check:** `edge-impulse-daemon --version` → 1.40.2.

### 1.7 nRF Connect for Desktop 5.4.1
- Downloaded from Nordic's official GitHub releases. I verified the file's digital signature was **valid, signed by Nordic Semiconductor ASA**, then installed it silently with `/S`.
- Its **Programmer** app flashes firmware to the Thingy over USB, and **Serial Terminal** shows text the Thingy prints. **You still need to click Install next to both inside the app.**

### 1.8 nRF Connect SDK v3.4.2 (Thingy firmware toolchain)
```
winget install NordicSemiconductor.nrfutil
nrfutil install sdk-manager device
nrfutil sdk-manager install v3.4.2
```
- **nrfutil:** Nordic's command-line tool. `sdk-manager` installs SDKs, and `device` flashes and resets boards.
- **The SDK** (in `C:\ncs\v3.4.2`) is Zephyr (a small operating system for microcontrollers) plus Nordic's libraries. **The toolchain** (in `C:\ncs\toolchains`) is the compiler (`arm-zephyr-eabi-gcc`), CMake, Ninja, `west`, and its own Python.
- v3.4.2 was the newest non-preview version. The VS Code extension finds it automatically.

**Test build:**
```
nrfutil sdk-manager toolchain launch --ncs-version v3.4.2 -- west build -p always -b thingy53/nrf5340/cpuapp -d C:\edge-ai\blinky\build C:\edge-ai\blinky -- -DSB_CONFIG_PARTITION_MANAGER=y
```

| Part | Meaning |
|---|---|
| `toolchain launch … --` | Run the next command with the SDK's tools on the PATH |
| `west build` | Zephyr's build command |
| `-p always` | Pristine: delete old build files first |
| `-b thingy53/nrf5340/cpuapp` | Board target: Thingy:53, nRF5340 chip, **application core** (the chip has two cores; the other runs Bluetooth) |
| `-d …\build` | Where build output goes |
| `-- -DSB_CONFIG_PARTITION_MANAGER=y` | **Needed with v3.4.** It turns on the older flash-layout tool, because the Thingy:53's Bluetooth core isn't converted to the new one yet. Without it the build fails with `undefined node label 's0_partition'`. **In VS Code, add it under "Extra CMake arguments".** |

**Result:** success. The output is `build\dfu_application.zip`, the file type you flash over USB.

### 1.9 Raspberry Pi Imager
- `winget install RaspberryPiFoundation.RaspberryPiImager`. It writes an operating system onto a microSD card.

### 1.10 WSL2 + Ubuntu 22.04 (installed, unused for now)
```
wsl --install -d Ubuntu-22.04 --no-launch
```
- Installs real Ubuntu Linux inside Windows. `--no-launch` means you create the Linux username yourself the first time (`wsl -d Ubuntu-22.04`).
- **Only needed for the Hailo Dataflow Compiler** (step 1.11, not done yet). That tool converts *your own* trained models to Hailo's `.hef` format and only exists for Linux.

`C:\Users\hirun\.wslconfig`:
```
[wsl2]
memory=10GB
swap=8GB
```
- Caps WSL (and Docker) at 10 GB of your 16 GB RAM, with 8 GB of disk-backed overflow.
- **Check:** `nvidia-smi` works inside Ubuntu, so the GPU is visible there too.

### Failed / skipped
- **J-Link driver:** the install failed (exit code 2). It's only needed with a hardware debug probe; you flash over USB instead.
- **`Set-ExecutionPolicy`:** not changed (a security setting).
- **Hailo Dataflow Compiler (1.11):** needs your hailo.ai account. Do it later, only when you train your own Hailo models.

---

## Part 4 — Raspberry Pi 5

### 4.2 Flashing the card (you did this)
In Raspberry Pi Imager: **Raspberry Pi 5 → Raspberry Pi OS (64-bit, Trixie) → microSD card**, with these settings:

| Setting | Value | Why |
|---|---|---|
| Hostname | `ecophykai-PS-Pi-NovDec2026` | The Pi's network name. The laptop finds it as `ecophykai-ps-pi-novdec2026.local` |
| Username | `ecophykai-ps` | Your Pi login |
| Wi-Fi | Plaza 7-9 | Same network as the laptop, so they can talk |
| Keyboard | `us` | Matches your laptop keyboard |
| SSH | Enabled | Allows remote login |
| Raspberry Pi Connect | Off | Browser remote access; not needed on the same network |

### 4.4 Connecting
```
ping ecophykai-ps-pi-novdec2026.local
```
- Sends small test packets. Replies (about 8 ms) mean the Pi is on the network. The Pi's address is 192.168.62.86.
- `.local` names work through **mDNS**, where devices announce their own names on the local network.

**SSH key (so no password is needed for logins):**
```
ssh-keygen -t ed25519 -f C:\Users\hirun\.ssh\id_ed25519 -N ""
```
- Creates a **key pair**: a *private key* (`id_ed25519`, stays on the laptop, never share it) and a *public key* (`id_ed25519.pub`, safe to give out). `ed25519` is a modern, secure key type.

```
scp C:\Users\hirun\.ssh\id_ed25519.pub ecophykai-ps@…local:/tmp/laptop.pub
ssh ecophykai-ps@…local "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat /tmp/laptop.pub >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && rm /tmp/laptop.pub && echo KEY-INSTALLED"
```
- **scp** copies a file over SSH, so this sent the public key to the Pi.
- The second command, run on the Pi:
  - creates the `.ssh` folder,
  - adds the key to `authorized_keys` (the list of keys allowed to log in),
  - sets strict permissions (`700` = only you can open the folder, `600` = only you can read the file; SSH refuses keys with looser permissions),
  - deletes the temporary copy.
- **First connection:** "Are you sure you want to continue connecting?" → `yes` saves the Pi's fingerprint, so you'd be warned if a different machine ever pretended to be your Pi.
- The first script attempt failed because Windows blocks `.ps1` script files by default. I used plain commands instead rather than change that security setting.

**Connect yourself any time:**
```
ssh ecophykai-ps@ecophykai-ps-pi-novdec2026.local
```
Or in VS Code: F1 → *Remote-SSH: Connect to Host* → the same address.

### 4.5 Confirming the OS
```
cat /etc/os-release      # → Debian GNU/Linux 13 (trixie)
uname -m                 # → aarch64  (= 64-bit ARM)
lspci                    # → "Hailo-10H AI Processor" on PCIe
```
- `cat` prints a file, and `/etc/os-release` describes the OS. `uname -m` shows the processor type. `lspci` lists devices on the PCIe bus, which is where the AI HAT+ 2 connects through the flat ribbon. Seeing it there proved the hardware is connected.
- Also seen: 16 GB RAM, 58 GB card (50 GB free), language English (`en_GB.UTF-8`).

### Why you typed the password three times
- Admin commands on Linux start with **`sudo`** ("superuser do"), and your Pi asks for your password for these. That's the secure default.
- My background commands can't type passwords, so each admin step ran as a script in a terminal tab, where you typed it once.
- The scripts start with `sudo -v` (ask for the password now), then a small loop re-confirms every 50 seconds so long installs don't time out halfway.
- The scripts are saved in [`pi-setup/`](pi-setup/) on the laptop and in `~/pi-setup/` on the Pi.

### 4.6 Update everything — [`step46-update.sh`](pi-setup/step46-update.sh)
```
sudo apt-get update
sudo apt-get full-upgrade -y
sudo rpi-eeprom-update -a
```
- **apt** is Debian's package manager. `update` downloads the latest list of available versions. `full-upgrade` installs all newer versions, and `-y` answers "yes" automatically.
- `DEBIAN_FRONTEND=noninteractive` plus the `--force-confdef/confold` options mean: don't stop to ask questions, and keep existing config files.
- **rpi-eeprom-update -a** updates the Pi 5's **bootloader**: the small program on a chip on the board that starts everything. `-a` applies the newest one at the next reboot.
- The `SPI device not found` warning is normal on the Pi 5.

```
sudo reboot
```
- Restarts the Pi. Afterwards the bootloader showed `CURRENT = LATEST = 30 Oct 2026`, so the update was applied.

### 4.7 Faster PCIe (skipped)
`dtparam=pciex1_gen=3` would double the link speed to the AI HAT. It's optional and outside Raspberry Pi's official certification. Add it later only if you need more throughput.

### 4.8 AI HAT+ 2 software — [`step48-hailo.sh`](pi-setup/step48-hailo.sh)
```
sudo apt-get install dkms
sudo apt-get install hailo-h10-all
sudo apt-get install rpicam-apps
sudo reboot
```
- **dkms:** rebuilds kernel drivers automatically whenever Linux updates, so the Hailo driver keeps working after future updates.
- **hailo-h10-all** (5.1.1) is a "metapackage", one name that installs:
  - the **PCIe driver** (`hailo1x_pci`, which lets Linux talk to the chip),
  - the **firmware** (the program running *on* the Hailo chip),
  - **HailoRT** (the runtime library that loads and runs `.hef` models),
  - its **Python bindings**,
  - **TAPPAS** (ready-made video pipelines built on GStreamer, a video-processing framework),
  - and the **Hailo post-processing plugin** for the camera tools.
- **Not `hailo-all`:** that's for the older Hailo-8 boards and conflicts. The script stops if it's present.
- **rpicam-apps:** the camera command-line tools. They were already the newest version.

**Checks (after the reboot):**
```
hailortcli fw-control identify   # → Device Architecture: HAILO10H, firmware 5.1.1
lsmod | grep hailo               # → hailo1x_pci (driver loaded)
```
- `hailortcli` is Hailo's command-line tool, and `fw-control identify` asks the chip to describe itself. `lsmod` lists loaded kernel drivers, and `| grep hailo` keeps only the matching lines.

### 4.9 Camera
```
rpicam-hello --list-cameras          # → imx708 = Camera Module 3 (12 MP, autofocus)
rpicam-still -n -t 1500 -o ~/test.jpg
scp …:test.jpg pi-setup/test.jpg
ls /usr/share/rpi-camera-assets/ | grep -i hailo
```
- `rpicam-still` takes a photo. `-n` means no preview window (there's no screen), `-t 1500` waits 1.5 s so exposure and focus settle, and `-o` sets the output file.
- **The photo was blurry because the camera was still in its plastic bag.** Take it out.
- The `rpi-camera-assets` folder holds **9 ready-made Hailo demo configs**: YOLOv8/v6/v5/X detection, pose, segmentation, face detection, and a classifier. To run one with live video, open VNC (below) and run in a Pi terminal:
  ```
  rpicam-hello -t 0 --post-process-file /usr/share/rpi-camera-assets/hailo_yolov8_inference.json
  ```
  `-t 0` runs forever (stop with Ctrl+C), and `--post-process-file` sends each frame through the Hailo model and draws the boxes.

### 4.9 VNC, 4.11 LLM, 4.12 Python, 4.10 hailo-apps — [`step410-apps.sh`](pi-setup/step410-apps.sh)

**VNC (remote desktop)**
```
sudo raspi-config nonint do_vnc 0
```
- `raspi-config` is the Pi's settings tool. `nonint` runs it without menus, and `do_vnc 0` means *enable* (in raspi-config, 0 = on). The check `systemctl is-enabled wayvnc` → `enabled`.
- **To use it:** install **RealVNC Viewer** on the laptop and connect to `ecophykai-ps-pi-novdec2026.local` with your Pi login.

**Python environment on the Pi (4.12)**
```
python3 -m venv ~/edge-venv --system-site-packages
~/edge-venv/bin/pip install bleak
```
- Same idea as on the laptop. Trixie refuses system-wide `pip install`, so a venv is required.
- `--system-site-packages` lets it also use packages installed by apt (camera, Hailo).
- `bleak` receives the Thingy's Bluetooth data. Check: `bleak OK`, and `bluetoothctl show` → `Powered: yes`.
- **To use it:** `source ~/edge-venv/bin/activate`

**Local LLM: hailo-ollama (4.11)**
```
wget -O /tmp/…deb https://dev-public.hailo.ai/2025_12/Hailo10/hailo_gen_ai_model_zoo_5.1.1_arm64.deb
sudo apt-get install -y /tmp/…deb
```
- **wget** downloads a file. The URL comes from Raspberry Pi's official AI documentation.
- A `.deb` is a Debian package file. Installing it with apt also pulls in anything it depends on.
- It provides **hailo-ollama**: a server that runs language models on the Hailo chip and speaks the same web API as the popular *Ollama* (port **8000**).

Test (passed):
```
hailo-ollama                                          # start the server
curl http://localhost:8000/hailo/v1/list              # → 5 models available
curl http://localhost:8000/api/pull  -d '{"model":"qwen2:1.5b"}'     # download one (done)
curl http://localhost:8000/api/chat  -d '{"model":"qwen2:1.5b","messages":[…"Translate to French: The cat is on the table."]}'
                                                      # → "Le chat est sur la table."  (~1.2 s)
```
- **curl** sends web requests from the command line, and `localhost` means "this same machine".
- Available models: `qwen2:1.5b` (downloaded), `qwen2.5-instruct:1.5b`, `qwen2.5-coder:1.5b`, `llama3.2:3b`, `deepseek_r1_distill_qwen:1.5b`.
- **I stopped the server afterwards.** The LLM and the vision demos share the Hailo chip, so run only one at a time.

**hailo-apps examples (4.10)**
```
git clone --depth 1 https://github.com/hailo-ai/hailo-apps.git ~/hailo-apps
cd ~/hailo-apps && sudo -E ./install.sh
```
- `git clone` downloads Hailo's official example repository, and `--depth 1` fetches only the latest version.
- `install.sh` installed system packages, created its own venv (`~/hailo-apps/venv_hailo_apps`), and downloaded **22 pre-compiled Hailo-10H models** to `/usr/local/hailo/resources/models/hailo10h`. These include YOLO detection, pose, segmentation, oriented boxes, face detection and recognition, depth, OCR, super-resolution, CLIP (matching images with text), and Whisper (speech to text).
- `-E` keeps your environment variables when running as admin.
- **To use it, in every new Pi terminal:**
  ```
  cd ~/hailo-apps && source setup_env.sh
  ```
  then follow the repository README to run an app.

### 4.13 Shutting down safely
```
sudo shutdown -h now
```
- `-h` means halt. Wait until the green LED stops blinking, then unplug. Pulling the power while running can corrupt the SD card.

---

## Part 5 — Verification status

| Component | Test | Result |
|---|---|---|
| Laptop GPU | `nvidia-smi` + PyTorch CUDA | ✅ RTX 4050, driver 621.24, `True` |
| Edge Impulse CLI | `edge-impulse-daemon --version` | ✅ 1.40.2 |
| Thingy toolchain | blinky build for `thingy53/nrf5340/cpuapp` | ✅ (with the Partition Manager option) |
| Pi access | `ssh ecophykai-ps@ecophykai-ps-pi-novdec2026.local` | ✅ key login |
| Pi OS | `/etc/os-release` | ✅ Trixie, aarch64 |
| AI HAT+ 2 | `hailortcli fw-control identify` | ✅ HAILO10H |
| Camera | `rpicam-hello --list-cameras` | ✅ IMX708 (Camera Module 3) |
| LLM on NPU | hailo-ollama chat | ✅ answered in ~1.2 s |
| Pi Bluetooth | `bluetoothctl show` | ✅ powered |
| Vision on NPU (live) | Hailo YOLOv8 demo over VNC (TigerVNC) | ✅ live boxes on camera objects |
| Thingy over USB | `edge-impulse-daemon` | ✅ device **thingy53-ps** in project **thingy53-sandbox**, sampling works |
| Thingy over Bluetooth | nRF Edge Impulse app | ✅ connects as **EdgeImpulse**, sampling works |
| Thingy bootloader | SW2 held at power-on | ✅ USB ID changes to `PID_5300` on COM4 (Programmer 4.8.1 still shows the name "Nordic Thingy:53") |
| Hailo compiler | `hailo --version` in WSL | ⏳ later, needs hailo.ai account |

## Part 3 — Thingy:53 (done 16 Nov 2026)
- **Firmware:** Edge Impulse firmware, AT command set 1.7.0, Bluetooth name `EdgeImpulse`, address `CB:DD:4D:7B:F1:69`.
- **USB:** normal mode = COM3 (`VID_1915&PID_530D`); bootloader mode = COM4 (`PID_5300`).
- **Edge Impulse CLI:** run it as `edge-impulse-daemon.cmd` in PowerShell. The `.ps1` version is blocked by the execution policy. `--clean` was used once to replace the previous owner's project settings stored on the Thingy.
- **Account note:** the Edge Impulse account was created with Google sign-in, so a password was set in Studio → profile → Account settings for the CLI.
- **Phone:** the Thingy shows under Devices as `thingy53-ps` (already registered), so tap that card; "Add Device" only lists *new* devices.
- **Recovery firmware:** `C:\edge-ai\thingy53-firmware\nordic-thingy53-dfu.zip` (flash with Programmer in bootloader mode).

## VNC (live Pi desktop)
- **Viewer:** TigerVNC 1.16.2 (`C:\Program Files\TigerVNC\vncviewer.exe`). RealVNC's download links were broken in winget.
- Connect to `ecophykai-ps-pi-novdec2026.local` with your Pi username and password.
- The first time, accept the Pi's **self-signed certificate** (name `ecophykai-PS-Pi-NovDec2026`, created 16 Nov 2026 17:58 UTC). Be suspicious only if it changes unexpectedly.
- **Start the detection demo** from a Pi terminal inside VNC:
  ```
  rpicam-hello -t 0 --post-process-file /usr/share/rpi-camera-assets/hailo_yolov8_inference.json
  ```

## A Windows quirk worth knowing
The Claude desktop app runs its own commands in a sandbox with a private copy of `AppData`. The first Edge Impulse CLI install went there and was invisible to your terminal, so it was reinstalled from the Terminal panel. Everything else (Program Files, VS Code, `C:\ncs`, `C:\edge-ai`, `.ssh`) was checked and is real.

## Still to do (later, optional)
1. Create the WSL Ubuntu user (`wsl -d Ubuntu-22.04`) and install the **Hailo Dataflow Compiler** — only when you train your own Hailo models.
2. Optional faster PCIe link on the Pi (`dtparam=pciex1_gen=3`).
3. Optional J-Link driver — only with a debug probe.

## Rules to remember
- Shut the Pi down before unplugging: `sudo shutdown -h now`.
- Never install `hailo-all` on this Pi.
- Run only one Hailo app at a time (LLM *or* vision).
- Thingy: flash only `.zip` packages over USB, never **Erase all**, never unplug while writing.
- Keep `C:\Users\hirun\.ssh\id_ed25519` private.
