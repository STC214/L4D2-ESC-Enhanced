package main

import "testing"

func TestStudioWindowTitle(t *testing.T) {
	tests := map[string]string{
		"":        "CSP Spray Studio 1.12.1 · Go + Win32",
		"v1.15.6": "CSP Spray Studio · 便携版 v1.15.6",
		"v2.10.3": "CSP Spray Studio · 便携版 v2.10.3",
	}
	for tag, want := range tests {
		if got := studioWindowTitle(tag); got != want {
			t.Errorf("title for %q = %q, want %q", tag, got, want)
		}
	}
}
