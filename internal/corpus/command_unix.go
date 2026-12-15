//go:build !windows

package corpus

import (
	"context"
	"os/exec"
)

// commandContext готовит запуск программы по имени из PATH — без оболочки,
// аргументы доходят до программы как есть.
func commandContext(ctx context.Context, name string, args ...string) (*exec.Cmd, error) {
	return exec.CommandContext(ctx, name, args...), nil
}
