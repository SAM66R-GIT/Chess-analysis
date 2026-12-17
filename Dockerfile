FROM python:3.10-slim

# Install system dependencies (Stockfish)
RUN apt-get update && apt-get install -y \
    stockfish \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY . .

ENV PORT=5000
EXPOSE 5000

CMD gunicorn -w 1 --threads 8 -b 0.0.0.0:$PORT app:app
