// orders-api: the stand-in service used in the demo. It does nothing useful
// except report which cluster served a request and shut down cleanly.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"sync/atomic"
	"syscall"
	"time"
)

func getenv(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

func getenvInt(k string, d int) int {
	v, err := strconv.Atoi(os.Getenv(k))
	if err != nil {
		return d
	}
	return v
}

var (
	version = getenv("APP_VERSION", "v1")
	cluster = getenv("CLUSTER_NAME", "unknown")
	warmup  = time.Duration(getenvInt("WARMUP_MS", 0)) * time.Millisecond
	grace   = time.Duration(getenvInt("GRACE_SECONDS", 30)) * time.Second
	ready   atomic.Bool
	served  atomic.Int64
)

func main() {
	// Distroless has no shell, so the preStop hook reuses this binary to wait.
	if len(os.Args) == 3 && os.Args[1] == "sleep" {
		secs, _ := strconv.Atoi(os.Args[2])
		time.Sleep(time.Duration(secs) * time.Second)
		return
	}

	host, _ := os.Hostname()

	mux := http.NewServeMux()

	// Liveness only. A pod that is alive but cold reports 200 here.
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintln(w, "ok")
	})

	// Readiness. Stays 503 until the warmup finishes.
	mux.HandleFunc("/readyz", func(w http.ResponseWriter, r *http.Request) {
		if !ready.Load() {
			http.Error(w, "warming up", http.StatusServiceUnavailable)
			return
		}
		fmt.Fprintln(w, "ready")
	})

	mux.HandleFunc("/version", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]string{
			"service": "orders-api",
			"version": version,
			"cluster": cluster,
			"pod":     host,
		})
	})

	mux.HandleFunc("/slow", func(w http.ResponseWriter, r *http.Request) {
		ms, _ := strconv.Atoi(r.URL.Query().Get("ms"))
		if ms <= 0 {
			ms = 1000
		}
		time.Sleep(time.Duration(ms) * time.Millisecond)
		fmt.Fprintf(w, "%s served in %dms\n", cluster, ms)
	})

	mux.HandleFunc("/stats", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]any{
			"service": "orders-api",
			"version": version,
			"cluster": cluster,
			"served":  served.Load(),
		})
	})

	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprintf(w, "orders-api version=%s cluster=%s pod=%s\n", version, cluster, host)
	})

	counted := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		served.Add(1)
		mux.ServeHTTP(w, r)
	})

	srv := &http.Server{Addr: ":8080", Handler: counted}

	go func() {
		time.Sleep(warmup)
		ready.Store(true)
		log.Printf("warm after %s", warmup)
	}()

	go func() {
		log.Printf("listening on :8080 version=%s cluster=%s warmup=%s grace=%s",
			version, cluster, warmup, grace)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatal(err)
		}
	}()

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGTERM, syscall.SIGINT)
	<-sig
	log.Printf("signal received, draining for up to %s", grace)

	ctx, cancel := context.WithTimeout(context.Background(), grace)
	defer cancel()
	if err := srv.Shutdown(ctx); err != nil {
		log.Printf("shutdown did not finish cleanly: %v", err)
	}
	log.Print("drained")
}
