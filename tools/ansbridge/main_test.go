package main

import (
	"strings"
	"testing"
)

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

func TestVerifiedMetadataCapability(t *testing.T) {
	c := Candidate{Endpoint: "https://specialist.trycarepath.us"}
	for _, tc := range []struct {
		body string
		ok   bool
	}{
		{`{"url":"https://specialist.trycarepath.us","protocol":"HTTP-API","functions":[{"id":"specialist_consultation"}]}`, true},
		{`{"url":"https://specialist.trycarepath.us","protocol":"HTTP-API","functions":[]}`, false},
		{`{"url":"https://other.example","protocol":"HTTP-API","functions":[{"id":"specialist_consultation"}]}`, false},
		{`{"url":"https://specialist.trycarepath.us","protocol":"A2A","functions":[{"id":"specialist_consultation"}]}`, false},
	} {
		err := validateCard(strings.NewReader(tc.body), c)
		if (err == nil) != tc.ok {
			t.Fatalf("unexpected metadata validation: %v", err)
		}
	}
}
