FROM python:3.12-slim
WORKDIR /app
COPY . .
ENV HOST=0.0.0.0 PORT=8790
EXPOSE 8790
CMD ["python3", "server.py"]
