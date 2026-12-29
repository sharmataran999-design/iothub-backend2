# 1. Use Python 3.13 to match Django 6.0.2
FROM python:3.13-slim

# 2. Prevent Python from writing .pyc files and keep stdout unbuffered for logs
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# 3. Set the working directory inside the container
WORKDIR /app

# 4. Install system dependencies (required for Postgres and WebSockets)
RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# 5. Copy the requirements and install them
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# 6. Copy the rest of your Django project
COPY . /app/

# 7. Collect static files for the Admin panel
RUN python manage.py collectstatic --noinput

# 8. Expose the port
EXPOSE 8000

# 9. Start Daphne using Render's dynamic $PORT (falls back to 8000 locally)
CMD sh -c "daphne -b 0.0.0.0 -p ${PORT:-8000} nexus_project.asgi:application"
