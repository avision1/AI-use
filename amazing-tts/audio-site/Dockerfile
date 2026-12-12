FROM python:3.12-slim
WORKDIR /app
COPY server.py .
COPY public public
USER 65534
CMD ["python", "server.py"]
