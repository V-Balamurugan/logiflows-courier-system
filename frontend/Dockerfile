# Build stage
FROM node:22-alpine AS build

WORKDIR /app

ARG VITE_API_BASE_URL=
ARG VITE_AUTH_PROVIDER=hybrid
ARG VITE_ENABLE_DEMO_CREDENTIALS=false
ARG VITE_ENABLE_DEMO_FEATURES=false
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
ENV VITE_AUTH_PROVIDER=${VITE_AUTH_PROVIDER}
ENV VITE_ENABLE_DEMO_CREDENTIALS=${VITE_ENABLE_DEMO_CREDENTIALS}
ENV VITE_ENABLE_DEMO_FEATURES=${VITE_ENABLE_DEMO_FEATURES}

COPY package*.json ./
RUN npm ci

COPY . .
RUN npm run build

# Production Nginx stage
FROM nginx:1.27-alpine

RUN apk upgrade --no-cache && rm -rf /usr/share/nginx/html/*
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD wget --quiet --tries=1 --spider http://localhost:80/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
