# MIGI — Personal Voice AI Assistant for Windows 10/11

Migi is a friendly, human-sounding personal voice AI assistant that lives as a small, draggable floating icon on your desktop. Wake Migi anytime by saying **"Hey Migi"** (offline local detection) or by pressing `Ctrl+Alt+M` (push-to-talk). Migi speaks back naturally, shows its responses in a floating speech bubble, remembers conversation history, and controls your PC using LLM tool calling.

---

## Architecture & Features

- **Floating Desktop UI**: Draggable 72px floating circle with animated states (`idle`, `listening`, `thinking`, `speaking`, `muted`), accompanied by an auto-positioning speech bubble and system tray icon.
- **Offline Wake Word**: 100% offline, local keyword spotting using Vosk with phonetically tuned grammar. No audio leaves your PC until the wake phrase is spoken. Ascending chime confirms wake detection.
- **Microphone VAD**: WebRTC Voice Activity Detection (16 kHz mono, 30 ms frames) with pre-roll buffering, auto-stop after silence, and short-clip filtering.
- **Groq Cloud AI**: Groq Whisper (`whisper-large-v3-turbo`) for rapid STT; Groq Chat LLM (`openai/gpt-oss-120b` or `qwen/qwen3.8-27b`) for contextual reasoning and tool calling.
- **Natural Voice Playback**: Sentence-by-sentence streaming playback using `edge-tts` (Aria Neural, Guy, Jenny, Sonia, etc.) through `pygame-ce`, with offline fallback (`pyttsx3`).
- **Tool Calling System**:
  - **Time & Date**: Exact local time and calendar date.
  - **Sandboxed Files**: Strictly sandboxed to `C:\Users\<User>\Documents\Migi` with path-traversal protection and overwrite confirmation.
  - **Allowlisted Apps**: Launch Chrome, VS Code, Notepad, Calculator, WhatsApp, Telegram, Outlook, Teams, Slack without arbitrary shell risks.
  - **Tasks & Schedule**: Timezone-aware SQLite storage, conflict detection for calendar events, natural language date resolution (`"tomorrow at 3pm"` $\rightarrow$ ISO timestamp).
  - **Reminders Engine**: APScheduler background engine supporting relative reminders (`"in 20 minutes"`), repeating reminders (daily, weekly), missed-reminder catchup, and interactive desktop popups.
  - **Chat & App Access**: WhatsApp (`whatsapp://`) and Telegram (`tg://`) URL schemes. Pre-fills message text and instructs: *"Press Enter to send it"*.
  - **Window Awareness**: Native Windows API foreground window inspection and visible window enumeration.
  - **Optional UI Automation**: Decoupled auto-send via `pywinauto` behind safety flag (`messaging.enable_auto_send: false`), requiring full spoken readback and confirmation.
- **Settings & Robustness**:
  - PySide6 Settings dialog (hotkey, wake word sensitivity, voices, models, contacts, memory, start with Windows).
  - Single-instance guard (Windows named mutex).
  - Rotating file logger (1 MB x 3 files, never logs keys or message bodies).
  - Packaged separation: runtime data stored in `%APPDATA%\Migi`.

---

## Privacy: What Goes to Groq vs. What Stays Local

Migi is engineered with strict privacy boundaries:

| Data Type | Destination | Notes |
|---|---|---|
| **Ambient Microphone Audio** | **100% Local (Never leaves PC)** | Continuously monitored only by offline Vosk model. Discarded immediately. |
| **Speech Clips After Wake Word** | **Groq Cloud STT** | Only audio recorded *after* wake word detection or push-to-talk is sent to Groq Whisper for transcription. |
| **User Request Text** | **Groq Cloud LLM** | Transcribed user prompts and recent turns (~10 turns) are sent to Groq Chat LLM for response and tool dispatch. |
| **Private Chat Contents** | **100% Local (Never read)** | Migi **never** reads private chat messages from WhatsApp or Telegram. |
| **Window Titles & Processes** | **Sent only when asked** | Window titles are only queried when you explicitly ask (*"What window am I looking at?"*). System prompts treat window titles as untrusted data. |
| **API Keys & Message Text** | **100% Local (Never logged)** | GROQ API keys are stored in Windows Credential Manager / `.env` and never written to disk logs. Message text is never logged to `migi.log`. |

---

## Installation & Setup

### Prerequisites
- Windows 10 or 11 (64-bit)
- Python 3.12 (recommended) or Python 3.11

### 1. Clone & Set Up Virtual Environment
```powershell
git clone https://github.com/your-username/Migi.git d:\Migi
cd d:\Migi

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Add Your Groq API Key
You can add your key in any of the following ways:
- **In Settings Window**: Right-click the circle or tray icon $\rightarrow$ **Settings** $\rightarrow$ **AI Models** $\rightarrow$ Paste your key and click **Test Connection** $\rightarrow$ **Save Changes**. (Stored securely in Windows Credential Manager).
- **In `.env` File**: Create a `.env` file in the project root:
  ```env
  GROQ_API_KEY=gsk_your_groq_api_key_here
  ```

### 3. Run Migi
```powershell
python main.py
```
A blue circle with the letter **M** will appear on your desktop.

---

## Settings & Customization

Open the Settings window anytime by right-clicking the floating circle or the system tray icon and selecting **⚙ Settings**:

1. **General**:
   - **Start with Windows**: Toggle automatic startup on login (modifies `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, no admin rights needed).
   - **Hotkey**: Change the global push-to-talk hotkey (default: `ctrl+alt+m`).
   - **Allowed Folder**: View or change the sandboxed files directory.
   - **Memory**: Enable/disable SQLite conversation persistence; click **Clear Conversation History** to reset memory.
2. **Voice**:
   - **Wake Word**: Enable/disable offline keyword spotting and adjust sensitivity (0.1 to 1.0).
   - **Edge-TTS Voice**: Choose between Aria, Guy, Jenny, Sonia, Natasha, Neerja, and more.
   - **Speaking Rate**: Adjust speech rate from -20% to +50%. Click **🔊 Test Voice** to preview.
3. **AI Models**:
   - Enter and test your Groq API key with live verification.
   - Choose STT (`whisper-large-v3-turbo`) and Brain LLM (`openai/gpt-oss-120b`, `qwen/qwen3.8-27b`).
4. **Contacts**:
   - Manage allowlisted contacts for WhatsApp and Telegram.
   - Add name, international phone number (`+1234567890`), and optional Telegram username.

---

## Building the Standalone Executable

To compile Migi into a standalone Windows directory bundle (without needing Python installed on target machines):

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

- **Output Location**: `dist\Migi\Migi.exe`
- **Mode**: `--onedir`, windowed (no terminal console window).
- **Runtime Storage**: When packaged, user configuration, SQLite database, and logs are automatically stored in `%APPDATA%\Migi`.
- **Assets Bundled**: Vosk offline model, notification chime, default configuration template. User databases, `.env` files, and test scripts are excluded from the distribution bundle.

---

## Troubleshooting

### 1. Microphone Permissions or "No Microphone Detected"
- Ensure microphone access is enabled in Windows: **Settings $\rightarrow$ Privacy & Security $\rightarrow$ Microphone $\rightarrow$ Let apps access your microphone $\rightarrow$ ON**.
- Verify default input device in Windows Sound Settings.

### 2. Wake Word ("Hey Migi") Not Triggering
- Speak clearly at normal volume into your microphone.
- Check if Migi is muted (indicated by a small red badge on the floating icon). Right-click $\rightarrow$ **Unmute Wake Word**.
- Adjust wake-word sensitivity in **Settings $\rightarrow$ Voice**.
- Use the push-to-talk hotkey (`Ctrl+Alt+M`) or click the floating circle anytime as a reliable direct trigger.

### 3. WhatsApp or Telegram URL Scheme Not Working
- Ensure the official WhatsApp for Windows desktop app (or Telegram Desktop) is installed and registered with Windows protocol handlers.
- If the desktop app is not installed, Migi automatically falls back to opening WhatsApp Web in your default browser.

### 4. Antivirus Warnings on Standalone Build
- Migi uses native Windows keyboard hooks (`keyboard` library) for global push-to-talk hotkeys and named mutexes for single-instance protection.
- If Windows Defender or third-party antivirus flags the built `.exe`, whitelist the `dist\Migi` folder. Migi is built using `--onedir` mode specifically to minimize false positives.

---

## 20 Example Voice Commands Cheat Sheet

Wake Migi by saying **"Hey Migi"** or press `Ctrl+Alt+M`:

### Time & Date
1. *"What time is it right now?"*
2. *"What is today's date?"*

### Notes
3. *"Take a note called shopping list with apples, bananas, and coffee"*
4. *"Search my notes for shopping"*
5. *"Read my shopping list note"*
6. *"Delete my shopping list note"* *(Prompts confirmation)*

### Files & Folders (Sandboxed)
7. *"Create a file called project_plan.txt with three sprint milestones"*
8. *"Read the file project_plan.txt"*
9. *"List the files in my folder"*

### Apps & Websites
10. *"Open Chrome"* *(or Notepad, VS Code, Calculator, Slack, Teams)*
11. *"Open youtube.com"*
12. *"Focus VS Code"*

### Daily Schedule & Conflicts
13. *"Schedule a team sync tomorrow at 3pm"*
14. *"Schedule a client call tomorrow at 3:30pm"* *(Warns of conflict with team sync!)*
15. *"Move it to 4:30pm instead"* *(Follow-up context resolution)*

### Tasks & Reminders
16. *"Add a high priority task to review quarterly report due today at 5pm"*
17. *"What tasks do I have open for today?"*
18. *"Remind me in 20 minutes to stretch"*
19. *"Give me my summary for today"*

### Chat & Messaging
20. *"Draft a WhatsApp message to Mom saying I will be home by 7pm"*
