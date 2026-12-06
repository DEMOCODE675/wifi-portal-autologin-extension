# Contributing

Thank you for helping improve `wifi-portal-autologin-extension`!

## Development Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

## Checks Before Opening a Pull Request

1. Run Python tests and linter:
   ```powershell
   .\.venv\Scripts\python -m pytest -v
   .\.venv\Scripts\python -m ruff check agent tests scripts
   ```
2. Check extension JavaScript syntax:
   ```powershell
   node --check extension/background/service-worker.js
   node --check extension/content/portal-autofill.js
   node --check extension/popup/popup.js
   ```
3. Keep all secrets out of commits — credentials must only live in Windows Credential Manager or `chrome.storage.local` at runtime.
