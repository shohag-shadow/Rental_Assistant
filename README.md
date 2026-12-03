To run this Project:  
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d
python -m database.import_data
uvicorn main:app --reload
```