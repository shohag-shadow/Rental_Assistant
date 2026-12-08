from langchain.chat_models import init_chat_model
from dotenv import load_dotenv
import os
load_dotenv()

llm=init_chat_model(
    model=os.getenv("MODEL","openai/gpt-oss-20b"),
    model_provider=os.getenv("MODEL_PROVIDER","openai"),
    base_url=os.getenv("BASE_URL"),
    api_key=os.getenv("API_KEY"),
    temperature=0.2,
    timeout=10
)