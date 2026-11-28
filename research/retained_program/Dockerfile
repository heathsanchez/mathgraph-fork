FROM python:3.12.14-slim
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir --no-deps -r /requirements.txt && pip check
COPY engine/trace_plugin.py /harness/trace_plugin.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
