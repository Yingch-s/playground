FROM golang:1.25-bookworm AS build
ENV CGO_ENABLED=0 GOMAXPROCS=4
ARG VERSION=v0.0.0-20251015172955-9e49d5e7a648
WORKDIR /src
RUN --mount=type=cache,target=/go/pkg/mod \
    go mod download github.com/minio/minio@$VERSION && \
    cp -R /go/pkg/mod/github.com/minio/minio@$VERSION/. .
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    go build -trimpath -ldflags="-s -w -X github.com/minio/minio/cmd.Version=2025-10-15T17:29:55Z -X github.com/minio/minio/cmd.ReleaseTag=RELEASE.2025-10-15T17-29-55Z" -o /out/minio .

FROM scratch
LABEL org.opencontainers.image.source="https://github.com/minio/minio" \
      org.opencontainers.image.revision="9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a"
COPY --from=build /out/minio /minio
COPY --from=build /src/LICENSE /LICENSE
ENTRYPOINT ["/minio"]
