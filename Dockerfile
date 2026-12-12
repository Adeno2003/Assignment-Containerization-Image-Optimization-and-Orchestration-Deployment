FROM golang:1.26-alpine AS build
WORKDIR /src
COPY go.mod ./
COPY main.go index.html ./
ARG VERSION=v1
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w -X main.version=${VERSION}" -o /out/parcel .

FROM scratch
COPY --from=build /out/parcel /parcel
USER 65532:65532
EXPOSE 8080
HEALTHCHECK --interval=5s --timeout=3s --start-period=3s --retries=3 CMD ["/parcel","healthcheck"]
ENTRYPOINT ["/parcel"]
