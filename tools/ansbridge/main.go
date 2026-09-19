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
		opts = append(opts, ans.WithAPIKey(os.Getenv("ANS_API_KEY"), os.Getenv("ANS_API_SECRET")))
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
	found := false
	for _, ep := range d.Endpoints {
		if ep.AgentURL == c.Endpoint && supports(ep) {
			found = true
		}
	}
	if !found {
		return nil, errors.New("capability missing")
	}
	client := checkedClient(ctx, c.Host)
	req, _ := http.NewRequestWithContext(ctx, "GET", "https://"+c.Host+"/.well-known/agent-card.json", nil)
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return nil, errors.New("metadata unavailable")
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
		candidates := []Candidate{}
		for offset := 0; offset < 1000; offset += 100 {
			result, err := r.SearchAgents(ctx, ans.WithSearchProtocol(models.AgentProtocolHTTPAPI), ans.WithSearchStatus(models.AgentStatusActive), ans.WithSearchLimit(100), ans.WithSearchOffset(offset))
			if err != nil {
				return nil, err
			}
			for _, a := range result.Agents {
				for _, ep := range a.Endpoints {
					if supports(ep) && endpointOK(ep.AgentURL, a.AgentHost) {
						id := ""
						for _, link := range a.Links {
							if link.Rel == "self" {
								u, e := url.Parse(link.Href)
								if e == nil {
									parts := strings.Split(strings.Trim(u.Path, "/"), "/")
									id = parts[len(parts)-1]
								}
							}
						}
						if id != "" {
							candidates = append(candidates, Candidate{a.ANSName, a.AgentHost, id, ep.AgentURL})
						}
					}
				}
			}
			if !result.HasMore {
				break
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
		return map[string]any{"identity_valid": true, "registration_active": true, "certificate_valid": true, "endpoint_bound": true, "capability_compatible": true, "identity": c.Identity, "endpoint": c.Endpoint}, nil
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
