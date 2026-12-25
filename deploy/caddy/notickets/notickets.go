// Package notickets is the Caddy config adapter "caddyfile-no-tickets": the standard Caddyfile adapter, then TLS
// session tickets off. ANSSI SDE-NT-35 v1.2 R20 bounds a ticket to 24 hours; Go announces 7 days, and the
// Caddyfile has no option for it, only the JSON has (apps.tls.session_tickets.disabled).
// A Caddy built without this module does not start: compose.yaml names the adapter (ADR-0046).
package notickets

import (
	"encoding/json"
	"errors"

	"github.com/caddyserver/caddy/v2/caddyconfig"
	_ "github.com/caddyserver/caddy/v2/caddyconfig/httpcaddyfile" // registers the "caddyfile" adapter
)

func init() { caddyconfig.RegisterAdapter("caddyfile-no-tickets", adapter{}) }

type adapter struct{}

// Adapt returns the JSON of the Caddyfile with session tickets disabled; a Caddyfile without TLS is refused.
func (adapter) Adapt(body []byte, options map[string]any) ([]byte, []caddyconfig.Warning, error) {
	plain, warnings, err := caddyconfig.GetAdapter("caddyfile").Adapt(body, options)
	if err != nil {
		return nil, warnings, err
	}
	var config map[string]any
	if err := json.Unmarshal(plain, &config); err != nil {
		return nil, warnings, err
	}
	apps, _ := config["apps"].(map[string]any)
	tls, found := apps["tls"].(map[string]any)
	if !found {
		return nil, warnings, errors.New("caddyfile-no-tickets: no TLS in this Caddyfile")
	}
	tls["session_tickets"] = map[string]any{"disabled": true}
	result, err := json.Marshal(config)
	return result, warnings, err
}
