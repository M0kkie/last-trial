FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

ENV SOCKETIO_ASYNC_MODE=eventlet
ENV PYTHONUNBUFFERED=1

EXPOSE 5000
CMD ["gunicorn", "--worker-class", "eventlet", "-w", "4", "--bind", "0.0.0.0:5000", "wsgi:app"]
