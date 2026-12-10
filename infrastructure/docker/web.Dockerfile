# Builds one of the Next.js apps. Usage: --build-arg APP=web|agency-dashboard|admin-dashboard
FROM node:22-alpine AS base
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; \
    corepack enable && corepack prepare pnpm@10.28.0 --activate
WORKDIR /repo

FROM base AS build
ARG APP
COPY pnpm-lock.yaml pnpm-workspace.yaml package.json tsconfig.base.json ./
COPY packages ./packages
COPY apps/web/package.json apps/web/package.json
COPY apps/agency-dashboard/package.json apps/agency-dashboard/package.json
COPY apps/admin-dashboard/package.json apps/admin-dashboard/package.json
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; \
    pnpm install --frozen-lockfile --filter "@travelnet/${APP}..."
COPY apps/${APP} ./apps/${APP}
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm --filter "@travelnet/${APP}" build

FROM node:22-alpine AS runtime
ARG APP
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /srv
RUN addgroup -S app && adduser -S -G app -u 10001 app
COPY --from=build --chown=app:app /repo/apps/${APP}/.next/standalone ./
COPY --from=build --chown=app:app /repo/apps/${APP}/.next/static ./apps/${APP}/.next/static
ENV APP_DIR=apps/${APP}
USER app
EXPOSE 3000
CMD ["sh", "-c", "node ${APP_DIR}/server.js"]
