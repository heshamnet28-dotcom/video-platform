FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg fonts-noto-core fonts-noto-ui-core ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV OUT_DIR=/data PORT=7860
RUN mkdir -p /data && chmod -R 777 /data /app
EXPOSE 7860
CMD ["gunicorn","-w","1","--threads","8","-b","0.0.0.0:7860","--timeout","1800","app:app"]
