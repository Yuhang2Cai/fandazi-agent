# 独立新Agent镜像，不拷贝旧图入口、运行数据库或任何私有环境文件。
FROM python:3.12-slim
WORKDIR /app/-Demo-master
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY config ./config
COPY intent ./intent
COPY dag ./dag
COPY memory ./memory
COPY service ./service
COPY persistence ./persistence
COPY utils ./utils
COPY states ./states
COPY node/base_node/intentRouterNode.py ./node/base_node/intentRouterNode.py
COPY evaluation ./evaluation
# 非root进程只能写持久运行目录，密钥通过环境提供。
RUN useradd --create-home agent && mkdir .runtime logs && chown -R agent:agent .runtime logs
USER agent
EXPOSE 8091
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8091/internal/v2/health', timeout=4)"
CMD ["python", "-m", "uvicorn", "service.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8091"]
