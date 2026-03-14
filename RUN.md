# How to run AI Marketing Campaign Recommendation

## 1. Open terminal in project folder

```powershell
cd "c:\Users\priya\OneDrive\Desktop\ip\AI-Marketing-Campaign-Recommendation"
```

## 2. Activate virtual environment

```powershell
.\venv\Scripts\Activate.ps1
```

If you get "running scripts is disabled", run once (as admin or CurrentUser):

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

## 3. Install dependencies (if needed)

Close any other app that might be using Python (IDE, other terminals). Then:

```powershell
python -m pip install -r backend\requirements.txt
```

## 4. Start backend (Terminal 1)

**Use `python -m uvicorn`** so the worker process uses the same venv and finds `fastapi`:

```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

Leave this running. Backend will be at http://127.0.0.1:8000

## 5. Start frontend (Terminal 2)

New terminal, same folder, activate venv, then:

```powershell
cd "c:\Users\priya\OneDrive\Desktop\ip\AI-Marketing-Campaign-Recommendation"
.\venv\Scripts\Activate.ps1
python -m streamlit run frontend\app.py
```

Open the URL shown (e.g. http://localhost:8501).

---

## If pip install fails with "file is being used"

- Close VS Code/Cursor, other terminals, and any Python processes.
- Or create a fresh venv:

```powershell
Remove-Item -Recurse -Force venv
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

Then run backend and frontend with the commands above.
