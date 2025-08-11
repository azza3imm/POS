SOFYA POS - Full Build (Windows single-folder EXE via GitHub Actions)

This repository contains the SOFYA POS application (Python/Tkinter) and a GitHub Actions workflow that builds a Windows single-folder EXE using PyInstaller.

**Defaults chosen by user (applied)**:
- Single-folder EXE
- Bixolon SRP-330II supported (ESC/POS noted; default is PDF invoice)
- Google Drive integration: code stub included; user must provide credentials.json to enable
- Logo: "SOFYA" rendered with a similar free serif font (user can replace with licensed font)
- DB encryption: ON by default (file stored as encrypted .enc; key generated and stored in config/key.key)
- EXE will be unsigned (ok_unsigned)

How to use:
1. Upload repository to your GitHub account (create new repo, push files).
2. Go to Actions -> run the "Build Windows EXE" workflow (or push to main).
3. After the workflow completes, download the artifact `sofya-pos-windows` which contains `dist\\main\\` folder with the single-folder EXE.
4. Extract and run `main.exe` on Windows (make sure to install VC redistributables if required).

Enabling Google Drive:
- Create OAuth credentials in Google Cloud (Desktop app) and download `credentials.json` to `config/credentials.json`.
- On first run the app will request permission via browser; follow README steps (detailed instructions will be provided).

Security notes:
- A symmetric key is auto-generated at first run and saved to `config/key.key`. Keep that file safe — if lost, you will not be able to decrypt your database backups.
- EXE is unsigned; Windows SmartScreen may warn about unknown app. For production consider purchasing a code signing certificate.

If you want, I can:
- Help you push the repo to GitHub.
- Run the Action once with guidance so you get the built EXE.

