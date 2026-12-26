FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8765 DEMO_MODE=false DATA_DIR=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home house && mkdir /data && chown house:house /data
COPY --chown=house:house app.py babybuddy.py cf_access.py devices.py guest_invites.py hortusfox.py inventory.py monitoring.py reminders.py shortcuts.py systems.py todos.py vantage.py weather.py ./
COPY --chown=house:house config/house.example.json config/devices.example.json ./config/
COPY --chown=house:house static ./static
COPY --chown=house:house templates ./templates
USER house
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\") or 8765}/healthz', timeout=2)"
CMD ["python", "app.py"]
