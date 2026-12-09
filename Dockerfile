# XNova Revive — bot de Delta Chat / ArcaneChat con mini-app XDC
# Imagen autocontenida: sirve para Deplexo (si detecta Dockerfile),
# Wispbyte (imagen Docker personalizada) o cualquier VPS.
FROM python:3.12-slim

# deltachat-rpc-server es un binario manylinux; no necesita libs extra
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Volumen persistente: cuenta, base de datos y XDC compilado
ENV XNOVA_HOME=/data
RUN mkdir -p /data

EXPOSE 8080
CMD ["python", "bot.py", "serve"]
