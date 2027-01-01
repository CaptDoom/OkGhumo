FROM node:20-slim AS fe
WORKDIR /fe
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/
COPY static/ ./static/
COPY --from=fe /fe/.next ./frontend/.next
COPY --from=fe /fe/public ./frontend/public
COPY --from=fe /fe/package*.json ./frontend/
EXPOSE 8000 3000
CMD ["sh","-c","python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 & cd frontend && npm start"]