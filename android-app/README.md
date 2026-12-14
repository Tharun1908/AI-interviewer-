# AI Interviewer — Android App (`android-app/`)

Native Kotlin Android shell wrapping the **AI Interviewer** FastAPI web application with full PDF resume file-picker (`onShowFileChooser`), camera/microphone permission handling for Beyond Presence Video Mode, cookie persistence, and Blue & White status bar theming.

## Prerequisites & Setup via `android-cli`

The `android` CLI was not installed in this environment yet. To install and run on Windows / Mac / Linux:

1. **Install `android` CLI**
   - **Windows:**
     ```cmd
     curl -fsSL https://dl.google.com/android/cli/latest/windows_x86_64/install.cmd -o "%TEMP%\i.cmd" && "%TEMP%\i.cmd"
     ```
   - **macOS (Apple Silicon):**
     ```bash
     curl -fsSL https://dl.google.com/android/cli/latest/darwin_arm64/install.sh | bash
     ```

2. **Initialize SDK & Emulator**
   ```powershell
   android init
   android sdk install "platforms/android-35" "build-tools/35.0.0" "platform-tools"
   android emulator list
   ```

3. **Start the AI Interviewer FastAPI Backend**
   ```powershell
   cd "C:\Users\THARUN K\.gemini\antigravity\scratch\ai-interviewer"
   .\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
   ```
   *(The Android Emulator connects to host port 8000 via `http://10.0.2.2:8000` configured in `app/build.gradle.kts`.)*

4. **Build & Run on Android Emulator or Device**
   Open `android-app/` in Android Studio or run from inside `android-app/`:
   ```powershell
   android run
   ```
   For a physical Android device on the same Wi-Fi, update `SERVER_URL` in `app/build.gradle.kts` to your computer's LAN IP (e.g. `http://192.168.1.10:8000`) or deployed HTTPS URL.
