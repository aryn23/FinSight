"""Root entry point for FinSight.

Because both `app.py` and the `app/` package exist at the project root, Python
gives precedence to the `app/` package when importing `app`. The FastAPI
application is created in `app/__init__.py` and re-exported here so both
`uvicorn app:app --reload` and `python app.py` run the same app instance.
"""

import uvicorn

from app import app

if __name__ == "__main__":
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
