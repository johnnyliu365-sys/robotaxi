FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-backend.txt ./
RUN pip install --no-cache-dir -r requirements-backend.txt

COPY Reciever.py Reciever_Read.py telegram_onboarding_bot.py watch_dog.py ./
COPY backend_order_decision.py model_first_order_decision.py order_extraction_model_v2.py ./
COPY order_extraction_rules.py report_reconstruction_model.py ./
COPY backend_runtime_context ./backend_runtime_context
COPY data/order_extraction ./data/order_extraction
COPY docs ./docs
COPY taiwan_stations.geojson taiwan_districts.geojson districts.geojson ./

EXPOSE 5000 5001

CMD ["python", "Reciever.py"]
