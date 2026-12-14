package main

import (
	"context"
	"fmt"
	"strings"
	"testing"

	"github.com/charmbracelet/x/ansi"
)

func TestResultsStayOnePerRow(t *testing.T) {
	for _, width := range []int{19, 84, 204} {
		for _, worktrees := range []bool{false, true} {
			t.Run(fmt.Sprintf("width=%d/worktrees=%t", width, worktrees), func(t *testing.T) {
				m := newPicker(context.Background(), config{})
				m.width, m.height = width, 20
				for i := range 81 {
					e := entry{label: fmt.Sprintf("p-%02d", i)}
					if worktrees {
						e.observation = observation{Branch: "feature", Status: "dirty 3"}
					}
					e.measure()
					m.entries = append(m.entries, e)
					m.scope = append(m.scope, i)
				}
				m.filter()
				m.preview = previewResult{details: []string{"Empty directory"}, width: 16}
				for _, hidden := range []bool{false, true} {
					m.previewHidden = hidden
					for _, pos := range []int{0, 40, 80} {
						m.pos = pos
						screen := m.View()
						body := ansi.Strip(screen.Content)
						if screen.AltScreen || strings.Count(body, "\n") >= m.height {
							t.Fatalf("picker exceeded inline terminal height:\n%s", body)
						}
						for _, line := range strings.Split(body, "\n") {
							if strings.Count(line, "p-") > 1 {
								t.Fatalf("multiple results share a row: %q", line)
							}
						}
						if !strings.Contains(body, fmt.Sprintf("p-%02d", pos)) {
							t.Fatalf("selected result %d missing:\n%s", pos, body)
						}
						g := m.displayGeometry()
						if got := g.vertical(pos, -g.pageHeight); got != max(0, pos-g.pageHeight) {
							t.Fatalf("Page Up from %d selected %d", pos, got)
						}
					}
				}
			})
		}
	}
}

func TestWidePreviewScrollsLongReadmeAndKeepsGitVisible(t *testing.T) {
	m := newPicker(context.Background(), config{})
	m.preview = previewResult{context: []string{"README.md", "First", "Second", "Last"}, details: []string{"main", "Working tree clean"}, split: 45}
	m.scroll = 2
	body, height, total := m.previewWindow(geometry{previewWidth: 94, previewHeight: 2})
	lines := strings.Split(ansi.Strip(body), "\n")
	if height != 2 || total != 4 || !strings.Contains(lines[0], "Second") || !strings.Contains(lines[0], "main") ||
		!strings.Contains(lines[1], "Last") || !strings.Contains(lines[1], "Working tree clean") {
		t.Fatalf("Git moved out of view while scrolling the README:\n%s", body)
	}
}
