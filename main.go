package main

import (
	"context"
	_ "embed"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"
)

//go:embed index.html
var page []byte

var version = "dev"

type rate struct {
	base     int
	perBlock int
}

var rates = map[string]rate{
	"local":    {300, 75},
	"regional": {500, 100},
}

type estimate struct {
	Zone     string `json:"zone"`
	Grams    int    `json:"grams"`
	Blocks   int    `json:"blocks"`
	Base     int    `json:"base_cents"`
	PerBlock int    `json:"per_block_cents"`
	Total    int    `json:"total_cents"`
}

func quote(zone string, grams int) (estimate, bool) {
	cost, ok := rates[zone]
	if !ok || grams < 1 || grams > 20000 {
		return estimate{}, false
	}
	blocks := (grams + 499) / 500
	return estimate{zone, grams, blocks, cost.base, cost.perBlock, cost.base + blocks*cost.perBlock}, true
}

func jsonReply(w http.ResponseWriter, status int, data any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(data)
}

func routes(instance string) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		_, _ = w.Write(page)
	})
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		jsonReply(w, http.StatusOK, map[string]string{"status": "ok"})
	})
	mux.HandleFunc("GET /readyz", func(w http.ResponseWriter, r *http.Request) {
		jsonReply(w, http.StatusOK, map[string]string{"status": "ready"})
	})
	mux.HandleFunc("GET /api/info", func(w http.ResponseWriter, r *http.Request) {
		jsonReply(w, http.StatusOK, map[string]string{"version": version, "instance": instance})
	})
	mux.HandleFunc("GET /api/estimate", func(w http.ResponseWriter, r *http.Request) {
		query := r.URL.Query()
		grams, err := strconv.Atoi(query.Get("grams"))
		result, ok := quote(query.Get("zone"), grams)
		if err != nil || !ok {
			jsonReply(w, http.StatusBadRequest, map[string]string{"error": "Choose local or regional and enter a whole weight from 1 to 20000 grams."})
			return
		}
		jsonReply(w, http.StatusOK, result)
	})
	return mux
}

func main() {
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}
	if len(os.Args) == 2 && os.Args[1] == "healthcheck" {
		client := http.Client{Timeout: 2 * time.Second}
		resp, err := client.Get("http://127.0.0.1:" + port + "/healthz")
		if err != nil {
			os.Exit(1)
		}
		_ = resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			os.Exit(1)
		}
		return
	}
	host, err := os.Hostname()
	if err != nil {
		log.Fatal(err)
	}
	server := &http.Server{
		Addr: ":" + port, Handler: routes(host), ReadHeaderTimeout: 3 * time.Second,
		ReadTimeout: 5 * time.Second, WriteTimeout: 10 * time.Second, IdleTimeout: 30 * time.Second,
	}
	stopping, release := signal.NotifyContext(context.Background(), syscall.SIGTERM, os.Interrupt)
	defer release()
	done := make(chan struct{})
	go func() {
		<-stopping.Done()
		timeout, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := server.Shutdown(timeout); err != nil {
			log.Printf("shutdown: %v", err)
		}
		close(done)
	}()
	log.Printf("Parcel Desk %s listening on %s", version, server.Addr)
	if err := server.ListenAndServe(); !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
	<-done
}
