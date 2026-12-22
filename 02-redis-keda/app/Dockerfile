FROM python:3.13-slim
RUN pip install --no-cache-dir redis==8.2.1
WORKDIR /app
COPY worker.py enqueue.py ./
USER 65534
# 用数组写法，python 就是 1 号进程，才收得到 SIGTERM。
CMD ["python", "worker.py"]
