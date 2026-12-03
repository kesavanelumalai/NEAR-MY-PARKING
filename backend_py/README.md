# NearMyPark – Python backend (FastAPI)

Replaces the Java/IntelliJ backend. Same URLs, same port (8081), same MySQL tables,
so the `frontend` folder works with NO changes.

## One-time setup (Windows, in VS Code)
1. Install Python 3.10+ from python.org (tick "Add Python to PATH").
2. VS Code: File > Open Folder > `backend_py`. Open a terminal (Ctrl + `).
3. Run:
       python -m venv venv
       venv\Scripts\activate
       pip install -r requirements.txt
4. Copy `.env.example` to `.env` and put your MySQL password in it.
5. In MySQL Workbench make sure the schema `nearmypark` exists
   (tables are created automatically; existing ones are left alone).

## Run
    venv\Scripts\activate
    uvicorn main:app --reload --port 8081
(or double-click run.bat)

Check: open http://localhost:8081/docs in the browser – you'll see every endpoint.

## Frontend
VS Code > open `frontend` > right-click login.html > Open with Live Server.
