FROM python:3.13-slim

WORKDIR /app
COPY scout.py ./

ENV PORT=8080 PYTHONUNBUFFERED=1
EXPOSE 8080

CMD ["python3", "scout.py", "--serve"]
