FROM node:22-alpine AS build
WORKDIR /app

RUN corepack enable

ARG VITE_API_BASE_URL=""
ARG VITE_GOOGLE_CLIENT_ID=""
ARG VITE_SCHOOL_NAME="SIGEE"
ARG VITE_SCHOOL_LOGO_URL=""

ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_GOOGLE_CLIENT_ID=$VITE_GOOGLE_CLIENT_ID \
    VITE_SCHOOL_NAME=$VITE_SCHOOL_NAME \
    VITE_SCHOOL_LOGO_URL=$VITE_SCHOOL_LOGO_URL

COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend ./
RUN pnpm run build

FROM nginx:1.27-alpine

COPY --from=build /app/dist /usr/share/nginx/html
