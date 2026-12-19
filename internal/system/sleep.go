package system

import (
	"context"
	"math"
	"time"

	"github.com/godbus/dbus/v5"

	"github.com/davitizhgenti/hostd/internal/dbusx"
	"github.com/davitizhgenti/hostd/sdk"
)

const (
	// EventSleepChanged is emitted when the sleep timer is set, cancelled, or fires.
	EventSleepChanged = "sleep.changed"

	login1Bus    = "org.freedesktop.login1"
	login1Object = dbus.ObjectPath("/org/freedesktop/login1")
	login1Method = "org.freedesktop.login1.Manager.Suspend"
)

type (
	sleepSetArgs struct {
		After string `json:"after" desc:"how long until suspend, such as 30m or 1h"`
	}
	sleepStatus struct {
		Active           bool       `json:"active"`
		At               *time.Time `json:"at,omitempty"`
		RemainingSeconds int        `json:"remaining_seconds,omitempty"`
	}
)

// logindSuspend asks systemd-logind over the system D-Bus to suspend the machine.
func logindSuspend(ctx context.Context) error {
	bus := dbusx.System()
	conn, err := bus.Conn(ctx)
	if err != nil {
		return err
	}
	if err := conn.Object(login1Bus, login1Object).CallWithContext(ctx, login1Method, 0, false).Err; err != nil {
		if !conn.Connected() {
			bus.Drop(conn)
		}
		return err
	}
	return nil
}

func (m *Module) setSleep(_ context.Context, a sdk.Action, args sleepSetArgs) (sleepStatus, error) {
	d, err := time.ParseDuration(args.After)
	if err != nil || d <= 0 {
		return sleepStatus{}, sdk.Errorf(sdk.CodeInvalidArgs, "after %q: a positive duration such as 30m or 1h", args.After)
	}

	m.mu.Lock()
	if m.sleepTimer != nil {
		m.sleepTimer.Stop()
	}
	m.sleepSeq++
	seq := m.sleepSeq
	at := m.o.Clock.Now().Add(d)
	m.sleepAt = at
	m.sleepTimer = m.o.Clock.AfterFunc(d, func() { m.fireSleep(seq) })
	c := m.core
	m.mu.Unlock()

	st := sleepStatus{
		Active:           true,
		At:               &at,
		RemainingSeconds: int(math.Ceil(d.Seconds())),
	}
	if c != nil {
		c.Emit(sdk.Event{Type: EventSleepChanged, Action: a.ID, Data: sdk.MustJSON(st)})
	}
	return st, nil
}

func (m *Module) cancelSleep(_ context.Context, a sdk.Action, _ struct{}) (sleepStatus, error) {
	m.mu.Lock()
	wasActive := m.sleepTimer != nil
	if m.sleepTimer != nil {
		m.sleepTimer.Stop()
		m.sleepTimer = nil
	}
	m.sleepAt = time.Time{}
	m.sleepSeq++
	c := m.core
	m.mu.Unlock()

	st := sleepStatus{Active: false}
	if wasActive && c != nil {
		c.Emit(sdk.Event{Type: EventSleepChanged, Action: a.ID, Data: sdk.MustJSON(st)})
	}
	return st, nil
}

func (m *Module) sleep(_ context.Context, _ struct{}) (sleepStatus, error) {
	m.mu.Lock()
	active := m.sleepTimer != nil
	at := m.sleepAt
	m.mu.Unlock()

	if !active {
		return sleepStatus{Active: false}, nil
	}
	rem := int(math.Ceil(at.Sub(m.o.Clock.Now()).Seconds()))
	if rem < 0 {
		rem = 0
	}
	return sleepStatus{
		Active:           true,
		At:               &at,
		RemainingSeconds: rem,
	}, nil
}

func (m *Module) fireSleep(seq uint64) {
	m.mu.Lock()
	if m.sleepSeq != seq {
		m.mu.Unlock()
		return
	}
	m.sleepTimer = nil
	m.sleepAt = time.Time{}
	c := m.core
	suspend := m.o.Suspend
	log := m.o.Logger
	m.mu.Unlock()

	if c != nil {
		c.Emit(sdk.Event{Type: EventSleepChanged, Data: sdk.MustJSON(sleepStatus{Active: false})})
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	if err := suspend(ctx); err != nil && log != nil {
		log.Error("sleep timer suspend failed", "err", err)
	}
}

func (m *Module) stopSleep() {
	m.mu.Lock()
	if m.sleepTimer != nil {
		m.sleepTimer.Stop()
		m.sleepTimer = nil
	}
	m.sleepAt = time.Time{}
	m.sleepSeq++
	m.mu.Unlock()
}
