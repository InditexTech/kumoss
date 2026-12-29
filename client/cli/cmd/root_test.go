// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

package cmd

import (
	"fmt"
	"testing"

	"charm.land/huh/v2"
)

// A cancelled form says what it left behind, not "user aborted".
func TestCancelledWhy(t *testing.T) {
	for _, tc := range []struct {
		err  error
		want string
	}{
		{huh.ErrUserAborted, "stopped at your request"},
		{fmt.Errorf("%w: nothing was written; run kumoss init again to finish the install", huh.ErrUserAborted),
			"nothing was written; run kumoss init again to finish the install"},
	} {
		if got := cancelledWhy(tc.err); got != tc.want {
			t.Errorf("cancelledWhy(%v) = %q, want %q", tc.err, got, tc.want)
		}
	}
}
