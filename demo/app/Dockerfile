FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shop.py run.py ./
RUN useradd --uid 10001 shop && mkdir /logs && chown shop /logs
USER shop
EXPOSE 8080
CMD ["python", "run.py"]
