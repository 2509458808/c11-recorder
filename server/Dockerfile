FROM python:3.11-slim
WORKDIR /opt/recorder
COPY server /opt/recorder/server
USER 65534:65534
EXPOSE 8080
CMD ["python", "-m", "server.main", "--host", "0.0.0.0", "--port", "8080"]
