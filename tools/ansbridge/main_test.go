package main

import "testing"

func TestEndpointBinding(t *testing.T) {
	for _, raw := range []string{"http://specialist.trycarepath.us", "https://evil.example", "https://user:secret@specialist.trycarepath.us", "https://specialist.trycarepath.us:8443"} {
		if endpointOK(raw, "specialist.trycarepath.us") {
			t.Fatalf("accepted %s", raw)
		}
	}
	if !endpointOK("https://specialist.trycarepath.us", "specialist.trycarepath.us") {
		t.Fatal("valid endpoint rejected")
	}
}
func TestUnconfiguredFailsClosed(t *testing.T) {
	t.Setenv("ANS_BASE_URL", "")
	if _, err := run(Input{Operation: "discover"}); err == nil {
		t.Fatal("unconfigured ANS must fail")
	}
}
