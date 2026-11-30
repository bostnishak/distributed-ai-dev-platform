FROM golang:1.23-alpine
ENV CGO_ENABLED=0 GOMODCACHE=/deps/mod GOCACHE=/deps/build
WORKDIR /warm
RUN go mod init app && go get modernc.org/sqlite@v1.34.5 \
 && printf 'package main\nimport (\n"database/sql"\n"net/http"\n"encoding/json"\n_ "modernc.org/sqlite"\n)\nfunc main(){ _, _ = sql.Open("sqlite", ""); _ = http.Server{}; _, _ = json.Marshal(1) }\n' > main.go \
 && go build -o /dev/null . && cp go.mod go.sum /deps/ && chmod -R a+rwX /deps
ENV GOPROXY=off GOFLAGS=-mod=mod
