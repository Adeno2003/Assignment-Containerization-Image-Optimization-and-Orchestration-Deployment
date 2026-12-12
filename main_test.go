package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestQuote(t *testing.T) {
	for _, test := range []struct {
		zone  string
		grams int
		cents int
	}{
		{"local", 1, 375}, {"local", 500, 375}, {"local", 501, 450}, {"regional", 750, 700},
		{"regional", 20000, 4500}, {"local", 0, 0}, {"local", 20001, 0}, {"unknown", 500, 0},
	} {
		result, ok := quote(test.zone, test.grams)
		if ok != (test.cents != 0) || result.Total != test.cents {
			t.Errorf("quote(%q, %d) = %v, %v", test.zone, test.grams, result, ok)
		}
	}
}

func TestAPI(t *testing.T) {
	handler := routes("test-pod")
	for _, test := range []struct {
		method, path string
		status       int
	}{
		{"GET", "/api/estimate?grams=750&zone=regional", 200}, {"GET", "/api/estimate?grams=1.5&zone=local", 400},
		{"GET", "/api/estimate", 400}, {"POST", "/api/estimate", 405}, {"GET", "/missing", 404},
		{"GET", "/healthz", 200}, {"GET", "/readyz", 200}, {"GET", "/", 200},
	} {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, httptest.NewRequest(test.method, test.path, nil))
		if w.Code != test.status {
			t.Errorf("%s %s: %d, want %d", test.method, test.path, w.Code, test.status)
		}
	}
	w := httptest.NewRecorder()
	handler.ServeHTTP(w, httptest.NewRequest(http.MethodGet, "/api/info", nil))
	var info map[string]string
	if err := json.NewDecoder(w.Body).Decode(&info); err != nil || info["instance"] != "test-pod" || info["version"] != version {
		t.Fatalf("unexpected metadata %v (%v)", info, err)
	}
}
