FROM python:3.13-slim
WORKDIR /app
RUN useradd --create-home app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/ services/
COPY contracts/ contracts/
RUN mkdir -p data logs && chown -R app /app
USER app
WORKDIR /app/services
ENV PYTHONUNBUFFERED=1 DATA_DIR=/app/data
# команда задаётся для каждого сервиса в docker-compose.yml
