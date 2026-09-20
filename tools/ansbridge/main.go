package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"github.com/agentnameservice/ans-sdk-go/ans"
	"github.com/agentnameservice/ans-sdk-go/models"
	"github.com/agentnameservice/ans-sdk-go/verify"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"
)

type Candidate struct {
	Identity string `json:"identity"`
	Host     string `json:"host"`
	AgentID  string `json:"agent_id"`
	Endpoint string `json:"endpoint"`
}
type Input struct {
	Operation string          `json:"operation"`
	Payload   json.RawMessage `json:"payload"`
}

func endpointOK(raw, host string) bool {
	u, e := url.Parse(raw)
	return e == nil && u.Scheme == "https" && u.Hostname() == host && u.User == nil && u.RawQuery == "" && u.Fragment == "" && (u.Port() == "" || u.Port() == "443")
}
func supports(e models.AgentEndpoint) bool {
	if e.Protocol != "HTTP-API" {
		return false
	}
	for _, f := range e.Functions {
		if f.ID == "specialist_consultation" {
			return true
		}
	}
	return false
}
func registry() (*ans.Client, error) {
	base := os.Getenv("ANS_BASE_URL")
	if !strings.HasPrefix(base, "https://") {
		return nil, errors.New("HTTPS registry required")
	}
	opts := []ans.Option{ans.WithBaseURL(base), ans.WithTimeout(15 * time.Second)}
	if token := os.Getenv("ANS_OAUTH_TOKEN"); token != "" {
		opts = append(opts, ans.WithBearerToken(token))
	} else {
		key, secret := os.Getenv("ANS_API_KEY"), os.Getenv("ANS_API_SECRET")
		if secret == "" {
			if parts := strings.SplitN(key, ":", 2); len(parts) == 2 {
				key, secret = parts[0], parts[1]
			}
		}
		opts = append(opts, ans.WithAPIKey(key, secret))
	}
	return ans.NewClient(opts...)
}

// Verify ANS during TLS handshake, BEFORE transmitting credentials or request bodies.
func checkedClient(ctx context.Context, host string) *http.Client {
	v := verify.NewAnsVerifier()
	transport := &http.Transport{TLSClientConfig: &tls.Config{MinVersion: tls.VersionTLS12, ServerName: host, VerifyConnection: func(cs tls.ConnectionState) error {
		if len(cs.PeerCertificates) == 0 {
			return errors.New("missing certificate")
		}
		outcome := v.VerifyServer(ctx, host, verify.CertIdentityFromX509(cs.PeerCertificates[0]))
		if !outcome.IsSuccess() {
			return errors.New("ANS verification failed")
		}
		return nil
	}}, DialContext: func(ctx context.Context, network, address string) (net.Conn, error) {
		h, p, e := net.SplitHostPort(address)
		if e != nil || h != host {
			return nil, errors.New("unexpected endpoint")
		}
		ips, e := net.DefaultResolver.LookupIPAddr(ctx, h)
		if e != nil {
			return nil, e
		}
		for _, ip := range ips {
			if !ip.IP.IsGlobalUnicast() || ip.IP.IsPrivate() || ip.IP.IsLoopback() {
				return nil, errors.New("non-public endpoint")
			}
		}
		if len(ips) == 0 {
			return nil, errors.New("no address")
		}
		return (&net.Dialer{Timeout: 10 * time.Second}).DialContext(ctx, network, net.JoinHostPort(ips[0].IP.String(), p))
	}}
	return &http.Client{Transport: transport, Timeout: 20 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return errors.New("redirect denied") }}
}
func validate(ctx context.Context, r *ans.Client, c Candidate) (*http.Client, error) {
	if c.AgentID != os.Getenv("ANS_SPECIALIST_AGENT_ID") || c.Host != os.Getenv("SPECIALIST_HOST") {
		return nil, errors.New("unexpected specialist identity")
	}
	if !endpointOK(c.Endpoint, c.Host) {
		return nil, errors.New("invalid endpoint")
	}
	d, err := r.GetAgentDetails(ctx, c.AgentID)
	if err != nil {
		return nil, err
	}
	if d.ANSName != c.Identity || d.AgentHost != c.Host || d.AgentStatus == nil || d.AgentStatus.Status != "ACTIVE" {
		return nil, errors.New("registration mismatch")
	}
	metadata := ""
	for _, ep := range d.Endpoints {
		if ep.AgentURL == c.Endpoint && ep.Protocol == "HTTP-API" && endpointOK(ep.MetaDataURL, c.Host) {
			metadata = ep.MetaDataURL
		}
	}
	if metadata == "" {
		return nil, errors.New("capability missing")
	}
	client := checkedClient(ctx, c.Host)
	req, _ := http.NewRequestWithContext(ctx, "GET", metadata, nil)
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return nil, errors.New("metadata unavailable")
	}
	if err := validateCard(resp.Body, c); err != nil {
		return nil, err
	}
	return client, nil
}
func run(input Input) (any, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	r, err := registry()
	if err != nil {
		return nil, err
	}
	if input.Operation == "discover" {
		id, host := os.Getenv("ANS_SPECIALIST_AGENT_ID"), os.Getenv("SPECIALIST_HOST")
		if id == "" || host == "" {
			return nil, errors.New("configured specialist identity required")
		}
		d, err := r.GetAgentDetails(ctx, id)
		if err != nil {
			return nil, err
		}
		if d.AgentHost != host || d.AgentStatus == nil || d.AgentStatus.Status != "ACTIVE" {
			return nil, errors.New("registration mismatch")
		}
		candidates := []Candidate{}
		for _, ep := range d.Endpoints {
			if ep.Protocol == "HTTP-API" && endpointOK(ep.AgentURL, host) {
				candidate := Candidate{d.ANSName, host, id, ep.AgentURL}
				if _, err := validate(ctx, r, candidate); err != nil {
					return nil, err
				}
				candidates = append(candidates, candidate)
			}
		}
		return map[string]any{"candidates": candidates}, nil
	}

	var c Candidate
	var p struct {
		Candidate Candidate       `json:"candidate"`
		Request   json.RawMessage `json:"request"`
		Receipt   struct {
			ID string `json:"receipt_id"`
		} `json:"receipt"`
	}
	if input.Operation == "verify" {
		err = json.Unmarshal(input.Payload, &c)
	} else {
		err = json.Unmarshal(input.Payload, &p)
		c = p.Candidate
	}
	if err != nil {
		return nil, err
	}
	client, err := validate(ctx, r, c)
	if err != nil {
		return nil, err
	}
	if input.Operation == "verify" {
		return map[string]any{"identity_valid": true, "registration_active": true, "certificate_valid": true, "endpoint_bound": true, "capability_compatible": true, "identity": c.Identity, "endpoint": c.Endpoint, "agent_id": c.AgentID, "registry": os.Getenv("ANS_BASE_URL"), "verified_at": time.Now().UTC().Format(time.RFC3339)}, nil
	}
	method, path := http.MethodGet, strings.TrimRight(c.Endpoint, "/")+"/v1/consultations/"+url.PathEscape(p.Receipt.ID)
	var body io.Reader
	if input.Operation == "submit_consultation" {
		method = http.MethodPost
		path = strings.TrimRight(c.Endpoint, "/") + "/v1/consultations"
		body = bytes.NewReader(p.Request)
	} else if input.Operation != "get_consultation" {
		return nil, errors.New("unsupported operation")
	}
	req, err := http.NewRequestWithContext(ctx, method, path, body)
	if err != nil {
		return nil, err
	}
	// This shared credential belongs only to the configured demonstration provider.
	// Discovery still supplies its endpoint and capability metadata.
	if c.Host != os.Getenv("SPECIALIST_HOST") {
		return nil, errors.New("no credential provisioned for discovered provider")
	}
	token := os.Getenv("SPECIALIST_SERVICE_TOKEN")
	if token == "" {
		return nil, errors.New("service credential missing")
	}
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, errors.New("specialist request failed")
	}
	var result any
	err = json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&result)
	return result, err
}
func main() {
	var input Input
	if json.NewDecoder(io.LimitReader(os.Stdin, 1<<20)).Decode(&input) != nil {
		os.Exit(1)
	}
	result, err := run(input)
	if err != nil {
		json.NewEncoder(os.Stdout).Encode(map[string]string{"error": "ANS operation failed"})
		os.Exit(1)
	}
	json.NewEncoder(os.Stdout).Encode(result)
}

func validateCard(body io.Reader, c Candidate) error {
	var card struct {
		URL       string `json:"url"`
		Protocol  string `json:"protocol"`
		Functions []struct {
			ID string `json:"id"`
		} `json:"functions"`
	}
	if err := json.NewDecoder(io.LimitReader(body, 1<<20)).Decode(&card); err != nil {
		return errors.New("invalid agent card")
	}
	if card.URL != c.Endpoint || card.Protocol != "HTTP-API" {
		return errors.New("agent card binding mismatch")
	}
	capability := false
	for _, f := range card.Functions {
		if f.ID == "specialist_consultation" {
			capability = true
		}
	}
	if !capability {
		return errors.New("agent card capability missing")
	}
	return nil
}
