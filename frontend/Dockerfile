# frontend/Dockerfile — serveur de développement Vite. Contexte de build : racine du dépôt.
FROM node:22-slim
WORKDIR /app
COPY package.json package-lock.json ./
COPY frontend/package.json frontend/package.json
RUN npm ci -w frontend
COPY frontend/ frontend/
COPY .env.example .env.development ./
EXPOSE 5173
CMD ["npm", "run", "dev", "-w", "frontend"]
