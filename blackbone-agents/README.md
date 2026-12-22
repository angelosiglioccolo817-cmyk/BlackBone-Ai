# BlackBone Agents
Desktop manager for Agency Agents. Double-click `start.bat` (needs Python 3.10+).
1. Settings → pick provider, paste API key, Test connection.
2. Library → "Update library" downloads Agency Agents.
3. Projects → add your VS Code project folders.
4. Library → select agents, choose target (Kilo Code, Cline, Roo Code…) + project → Sync.
`build-exe.bat` creates a standalone .exe.
5. Chat -> pick an agent and talk; replies are read aloud (Kokoro voice, downloaded once from the Chat tab).
6. Chat -> Folders: attach a project folder so agents can read it. Set it to "Can edit files" to let them create and change files (every overwritten file is first copied to `.blackbone-backup/` inside that folder).
7. API Keys tab: links and step-by-step instructions for each provider, with a box to paste and save the key.
8. Several API keys per provider: add backup keys in the API Keys tab. When a key hits its rate limit or quota (or is rejected) the next one is used automatically; if all are limited the app waits for the provider's Retry-After and retries.
9. Settings -> "Agents at once": how many team agents run in parallel (default 2); the others show "In queue...".

## Installer (Windows)

Run **build-installer.bat**: it opens the builder window (`build_installer.py`). Choose the project folder, set the version and the
release notes, press **Controlla** (checks: syntax, required files, API keys left in files) and then **Crea installer**.
The builder makes a clean copy, builds the program with PyInstaller (icon in `assets/`), packs it with a SHA-256 manifest and
creates `installer\BlackBoneAgents-Setup-<version>.exe` (`installer/installer.py` is its window).
The installer works without admin rights, lets you pick the folder, creates the Start-menu entry and the **Desktop shortcut**
(optional checkbox), registers the uninstaller, and verifies every copied file. Silent mode: `Setup.exe --silent [--dir path] [--no-desktop]`.
Settings, API keys, chats and projects live in your user folder `.blackbone-agents` and stay when you update or uninstall.
The natural Kokoro voice is not part of the installer: without it the system voice is used.
`installer.iss` (Inno Setup) is still there as an alternative.
