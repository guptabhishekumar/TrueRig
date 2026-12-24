FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY truerig truerig
COPY web web
RUN useradd -m app && mkdir /data && chown app /data
USER app
ENV TRUERIG_HOME=/data OPENBLAS_NUM_THREADS=1
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "truerig.server:app", "--host", "0.0.0.0", "--port", "8000"]
