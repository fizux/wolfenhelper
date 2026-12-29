FROM python:3-alpine
WORKDIR /app
COPY castlemap.py ./
COPY live ./live
RUN adduser -D -H wolf
USER wolf
ENV PYTHONUNBUFFERED=1
EXPOSE 8765
CMD ["python", "live/server.py"]
