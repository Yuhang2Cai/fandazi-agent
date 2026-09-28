import os
from pathlib import Path
from dotenv import load_dotenv

from utils.path_tool import get_abs_path

load_dotenv(get_abs_path(".env"))

QWEN_KEY = os.getenv("QWEN_KEY")
QWEN_NAME = os.getenv("QWEN_NAME")
QWEN_URL = os.getenv("QWEN_URL")

BIGMODEL_KEY = os.getenv("BIGMODEL_KEY")

EMBEDDING_MODEL=os.getenv("EMBEDDING_MODEL")
EMBEDDING_KEY=os.getenv("EMBEDDING_KEY")

# 意图审计库沿用手机 Agent 的变量名，但默认数据库独立为 dianping_intent。
DB_URL = os.getenv("DB_URL", "jdbc:mysql://localhost:3306/dianping_intent")
DB_USERNAME = os.getenv("DB_USERNAME", "fandazi")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")


if __name__ == "__main__":
    print("QWEN_API_KEY:", QWEN_KEY)
