package system

import (
	"context"
	"encoding/json"
	"sync/atomic"
	"testing"
	"time"

	"github.com/davitizhgenti/hostd/internal/clock"
	"github.com/davitizhgenti/hostd/sdk"
)

func TestSleepTimer(t *testing.T) {
	ctx := context.Background()
	clk := clock.NewFake(time.Date(2026, 12, 5, 2, 0, 0, 0, time.UTC))
	var suspended atomic.Int32
	m, _ := newModule(t, Options{
		Clock: clk,
		Suspend: func(context.Context) error {
			suspended.Add(1)
			return nil
		},
	})

	// Initially inactive.
	got, err := m.Read(ctx, "sleep", nil)
	if err != nil {
		t.Fatalf("read sleep: %v", err)
	}
	if st := got.(sleepStatus); st.Active {
		t.Fatalf("expected inactive, got %+v", st)
	}

	// Invalid durations are rejected.
	for _, bad := range []string{"", "0s", "-5m", "soon"} {
		args, _ := json.Marshal(sleepSetArgs{After: bad})
		_, err := m.Handle(ctx, sdk.Action{Type: "sleep.set", Args: args})
		if sdk.CodeOf(err) != sdk.CodeInvalidArgs {
			t.Fatalf("after=%q: want invalid_args, got %v", bad, err)
		}
	}

	// Set a 30m timer.
	res, err := m.Handle(ctx, sdk.Action{Type: "sleep.set", Args: json.RawMessage(`{"after":"30m"}`)})
	if err != nil {
		t.Fatalf("sleep.set: %v", err)
	}
	var setRes sleepStatus
	if err := json.Unmarshal(res.Data, &setRes); err != nil || !setRes.Active || setRes.RemainingSeconds != 1800 {
		t.Fatalf("sleep.set result: %s (%v)", res.Data, err)
	}

	// Advance 10m: still active, 20m remaining, not suspended yet.
	clk.Advance(10 * time.Minute)
	got, err = m.Read(ctx, "sleep", nil)
	if err != nil {
		t.Fatalf("read sleep: %v", err)
	}
	if st := got.(sleepStatus); !st.Active || st.RemainingSeconds != 1200 {
		t.Fatalf("after 10m: got %+v", st)
	}
	if suspended.Load() != 0 {
		t.Fatalf("suspended early: %d", suspended.Load())
	}

	// Advance remaining 20m: suspends once and clears timer.
	clk.Advance(20 * time.Minute)
	if suspended.Load() != 1 {
		t.Fatalf("expected 1 suspend, got %d", suspended.Load())
	}
	got, err = m.Read(ctx, "sleep", nil)
	if err != nil {
		t.Fatalf("read sleep after fire: %v", err)
	}
	if st := got.(sleepStatus); st.Active {
		t.Fatalf("expected inactive after fire, got %+v", st)
	}
}

func TestSleepCancelAndReplace(t *testing.T) {
	ctx := context.Background()
	clk := clock.NewFake(time.Date(2026, 12, 5, 2, 0, 0, 0, time.UTC))
	var suspended atomic.Int32
	m, _ := newModule(t, Options{
		Clock: clk,
		Suspend: func(context.Context) error {
			suspended.Add(1)
			return nil
		},
	})

	// Set then cancel: should never fire.
	if _, err := m.Handle(ctx, sdk.Action{Type: "sleep.set", Args: json.RawMessage(`{"after":"15m"}`)}); err != nil {
		t.Fatalf("sleep.set: %v", err)
	}
	if _, err := m.Handle(ctx, sdk.Action{Type: "sleep.cancel", Args: json.RawMessage(`{}`)}); err != nil {
		t.Fatalf("sleep.cancel: %v", err)
	}
	clk.Advance(20 * time.Minute)
	if suspended.Load() != 0 {
		t.Fatalf("cancelled timer fired: %d", suspended.Load())
	}

	// Set 10m then replace with 30m: should not fire at 10m, should fire at 30m.
	if _, err := m.Handle(ctx, sdk.Action{Type: "sleep.set", Args: json.RawMessage(`{"after":"10m"}`)}); err != nil {
		t.Fatalf("sleep.set 10m: %v", err)
	}
	if _, err := m.Handle(ctx, sdk.Action{Type: "sleep.set", Args: json.RawMessage(`{"after":"30m"}`)}); err != nil {
		t.Fatalf("sleep.set 30m: %v", err)
	}
	clk.Advance(15 * time.Minute)
	if suspended.Load() != 0 {
		t.Fatalf("replaced timer fired early: %d", suspended.Load())
	}
	clk.Advance(15 * time.Minute)
	if suspended.Load() != 1 {
		t.Fatalf("expected replacement timer to fire once, got %d", suspended.Load())
	}

	// Stop cancels active timer.
	if _, err := m.Handle(ctx, sdk.Action{Type: "sleep.set", Args: json.RawMessage(`{"after":"5m"}`)}); err != nil {
		t.Fatalf("sleep.set 5m: %v", err)
	}
	if err := m.Stop(ctx); err != nil {
		t.Fatalf("Stop: %v", err)
	}
	clk.Advance(10 * time.Minute)
	if suspended.Load() != 1 {
		t.Fatalf("stopped timer fired: %d", suspended.Load())
	}
}
