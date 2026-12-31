// SPDX-License-Identifier: GPL-3.0-only
package hints

import (
	"encoding/base64"
	"fmt"
	"strings"
	"testing"
	"math/rand"
)

func testRequest(ansi string)*StyledRequest{
	r:=&StyledRequest{ANSI:ansi,Cols:80,Type:"url",Foreground:0xd8dee9,Background:0x2e3440,
		Target:0x3b4252,KeyBG:0x434c5e,KeyFG:0xebcb8b,Accent:0x88c0d0,DimOpacity:.4}
	r.Colors[2]=0xa3be8c;r.Colors[3]=0xebcb8b;r.Colors[6]=0x88c0d0
	return r
}
func TestDotfilesStyledANSI(t *testing.T){
	r:=testRequest("\x1b[33mwarning\x1b[0m  \x1b[36mhttps://example.org/\x1b[32mpath\x1b[0m")
	f,e:=newStyledFrame(r);if e!=nil{t.Fatal(e)}
	if len(f.marks)!=1||f.marks[0].Text!="https://example.org/path"{t.Fatalf("wrong marks: %#v",f.marks)}
	p:=f.spans("")
	if len(p)!=3||p[0].kind!='h'||p[1].text!=" a "||p[2].start!=17{t.Fatalf("wrong scheme spans: %#v",p)}
	out:=f.render("", true)
	if strings.Contains(out,"https://")||!strings.Contains(out,"example.org/")||!strings.Contains(out,"38;2;136;192;208")||!strings.Contains(out,"38;2;163;190;140"){t.Fatalf("wrong rendered colors or scheme: %q",out)}
}
func TestDotfilesContrast(t *testing.T){
	rng:=rand.New(rand.NewSource(429));p:=make(colorPolicy)
	for range 4000{
		f,b:=uint32(rng.Intn(1<<24)),uint32(rng.Intn(1<<24))
		for _,dim:=range []bool{false,true}{if x:=p.correct(f,b,4.5,dim);ratio(x,b)<4.5{t.Fatalf("%06x/%06x -> %06x %.4f",f,b,x,ratio(x,b))}}
	}
}
func TestDotfilesNativeHyperlink(t *testing.T){
	r:=testRequest("\x1b]8;;https://example.org/exact\x1b\\\x1b[36m測 release notes\x1b[0m\x1b]8;;\x1b\\")
	r.Type="hyperlink"
	f,e:=newStyledFrame(r);if e!=nil{t.Fatal(e)}
	if len(f.marks)!=1||f.marks[0].Text!="https://example.org/exact"{t.Fatalf("wrong OSC 8 target: %#v",f.marks)}
	p:=f.spans("")
	if len(p)<1||p[0].text!="a " {t.Fatalf("wide glyph replacement did not preserve width: %#v",p)}
}


func TestDotfilesMixedAgentReply(t *testing.T) {
	github := "https://github.com/example-org/preview-app/blob/main/docs/README.md#run-locally"
	local := "http://127.0.0.1:5173"
	ansi := "• The Preview App " +
		"\x1b]8;;" + github + "\x1b\\README\x1b]8;;\x1b\\" +
		" (" + github + ") lists " + local + " after running just preview-app."
	for _, mode := range []string{"url", "hyperlink"} {
		t.Run(mode, func(t *testing.T) {
			req := testRequest(ansi)
			req.Type = mode
			req.Cols = 256
			frame, err := newStyledFrame(req)
			if err != nil {
				t.Fatal(err)
			}
			if len(frame.marks) != 3 {
				t.Fatalf("expected linked README and both printed URLs, got %d marks: %#v", len(frame.marks), frame.marks)
			}
			for i, want := range []struct {
				target string
				explicit bool
			}{
				{github, true},
				{github, false},
				{local, false},
			} {
				mark := frame.marks[i]
				if mark.Text != want.target || mark.Is_hyperlink != want.explicit {
					t.Fatalf("mark %d = %#v; want target %q explicit=%t", i, mark, want.target, want.explicit)
				}
			}
		})
	}
}

func TestDotfilesExplicitHyperlinkWinsOverVisibleURL(t *testing.T) {
	explicit := "https://example.org/actual"
	visible := "https://example.org/visible"
	plain := "https://example.org/other"
	req := testRequest("\x1b]8;;" + explicit + "\x1b\\" + visible +
		"\x1b]8;;\x1b\\ " + plain)
	req.Type = "hyperlink"
	frame, err := newStyledFrame(req)
	if err != nil {
		t.Fatal(err)
	}
	if len(frame.marks) != 2 || frame.marks[0].Text != explicit ||
		!frame.marks[0].Is_hyperlink || frame.marks[1].Text != plain ||
		frame.marks[1].Is_hyperlink {
		t.Fatalf("overlapping visible URL must not override or duplicate OSC 8 target: %#v", frame.marks)
	}
}

func TestDotfilesFileAndPlainURLInSamePicker(t *testing.T) {
	req := testRequest("src/main.rs:42:7 and http://127.0.0.1:5173")
	req.Type = "hyperlink"
	req.Pane = &FilePane{Width:80, Height:1, Files:true}
	frame, err := newStyledFrame(req)
	if err != nil {
		t.Fatal(err)
	}
	if len(frame.marks) != 2 || frame.marks[0].Text != "src/main.rs" ||
		frame.marks[1].Text != "http://127.0.0.1:5173" {
		t.Fatalf("file and URL should both be selectable: %#v", frame.marks)
	}
	target, ok := frame.marks[0].Groupdict["file"].(fileTarget)
	if !ok || target.Path != "src/main.rs" || target.Line != 42 || target.Column != 7 {
		t.Fatalf("file route was lost: %#v", frame.marks[0])
	}
}

func TestDotfilesInvalidFilesDoNotConsumeLabels(t *testing.T) {
	oscLink := func(destination, label string) string {
		return "\x1b]8;;" + destination + "\x1b\\" + label + "\x1b]8;;\x1b\\"
	}
	req := testRequest("missing/bad.rs " + oscLink("file:///missing.rs", "missing") +
		" 'src/source file.rs':42:7 " + oscLink("custom:app/path", "custom") +
		" https://example.org/")
	req.Type = "hyperlink"
	req.Pane = &FilePane{Width: 120, Height: 1, Files: true}
	req.Cols = 120
	req.ValidateFiles = func(targets []fileTarget) ([]bool, error) {
		want := fileTarget{Path: "src/source file.rs", Line: 42, Column: 7}
		if len(targets) != 3 || targets[0].Path != "missing/bad.rs" ||
			targets[1].Path != "/missing.rs" || targets[2] != want {
			t.Fatalf("wrong validation candidates: %#v", targets)
		}
		return []bool{false, false, true}, nil
	}
	frame, err := newStyledFrame(req)
	if err != nil {
		t.Fatal(err)
	}
	if len(frame.marks) != 3 || frame.marks[0].label != "a" ||
		frame.marks[0].Text != "src/source file.rs" || frame.marks[1].Text != "custom:app/path" ||
		frame.marks[2].Text != "https://example.org/" {
		t.Fatalf("expected the first label on the valid file, followed by both links: %#v", frame.marks)
	}
}

func TestDotfilesFilePolicy(t *testing.T) {
	for _, tc := range []struct {
		text, path string
		line, column int
	}{
		{"src/main.rs:42:7:", "src/main.rs",42,7},
		{"file:///tmp/source%20file.lua#L8C3","/tmp/source file.lua",8,3},
		{"file://localhost/tmp/a.py#L9-L12","/tmp/a.py",9,0},
		{"README","README",0,0},
		{".zshrc",".zshrc",0,0},
		{"https://example.org/code.rs:42","",0,0},
		{"file:///tmp/a%0Ab.rs","",0,0},
	} {
		target,ok:=parseFileTarget(tc.text)
		if ok!=(tc.path!="") || target.Path!=tc.path || target.Line!=tc.line || target.Column!=tc.column {t.Fatalf("%q: %#v, %t",tc.text,target,ok)}
	}
}
func TestDotfilesFilePane(t *testing.T) {
	r:=testRequest(strings.Repeat(" ",15)+"(docs/screenshots/fixture-   │ other/worktree.png\n"+
		"  running-overview.png).\n"+
		"\x1b]8;;https://example.org/exact?q=yes\x1b\\release notes\x1b]8;;\x1b\\\n"+
		"\x1b]8;;file:///tmp/space%20here.png\x1b\\thumbnail\x1b]8;;\x1b\\\n"+
		"測 \"screenshots/a b.png\"\n"+
		"src/main.rs:42:7")
	r.Cols=80
	r.Type="hyperlink"
	// End the first fragment close to the pane's right edge.
	r.Pane=&FilePane{Width:43,Height:6,Files:true}
	f,err:=newStyledFrame(r)
	if err!=nil {t.Fatal(err)}
	got:=map[string]bool{}
	for _,m:=range f.marks{
		if target,ok:=m.Groupdict["file"].(fileTarget);ok{got[target.Path]=true}
	}
	for _,path:=range []string{"docs/screenshots/fixture-running-overview.png","/tmp/space here.png","screenshots/a b.png","src/main.rs"} {
		if !got[path]{t.Fatalf("missing %q from %#v",path,got)}
	}
	if got["other/worktree.png"] {t.Fatal("routed a file outside the originating pane")}
	r.Pane.Files=false
	f,err=newStyledFrame(r)
	if err!=nil {t.Fatal(err)}
	for _,m:=range f.marks{if target,ok:=m.Groupdict["file"].(fileTarget);ok&&target.Path=="src/main.rs"{t.Fatal("offered a source file to an image-only receiver")}}
}

// Exercise marker identity and translated remote pane coordinates against the
// screen cursor, not merely the presence of a marker somewhere in the text.
func TestDotfilesReceiverCursor(t *testing.T) {
	marker:="dotfiles-hints-v3://"+strings.Repeat("a",32)+"/2/3/50/10/4/5/1/101"
	snapshot:="ordinary\n  \x1b]8;;"+marker+"\x1b\\Choose a link\x1b]8;;\x1b\\\x1b[?25h\x1b[2;3H"
	state,err:=markerAtCursor(snapshot,80)
	if err!=nil||state.marker!=marker||state.ticket!=strings.Repeat("a",32)||!state.pane.Files||state.pane.Width!=50||state.sequence!="1"||state.validation!="101"{
		t.Fatalf("wrong receiver: %#v, %v",state,err)
	}
	state,err=markerAtCursor(strings.ReplaceAll(snapshot,"[2;3H","[1;1H"),80)
	if err!=nil||state.ticket!=""{t.Fatalf("stale marker accepted: %#v, %v",state,err)}
}
func TestDotfilesLaunchSnapshot(t *testing.T) {
	var b strings.Builder
	for i:=range 256{fmt.Fprintf(&b,"color%d #a3be8c\n",i)}
	b.WriteString("foreground #d8dee9\nbackground #2e3440\nselection_background #434c5e\nurl_color #88c0d0\n")
	req,err:=paletteRequest("https://example.org/path","url","0:1,1:27,82",b.String())
	if err!=nil||req.Rows!=27||req.Cols!=82||req.Background!=0x2e3440||req.Colors[255]!=0xa3be8c{
		t.Fatalf("wrong launch data: %#v, %v",req,err)
	}
}

func TestDotfilesRecoveryCandidates(t *testing.T) {
	req := testRequest("é Open \x1b[4mgift comparison\x1b[24m now.\nother \x1b[4mforeign label\x1b[24m")
	req.Type = "hyperlink"
	req.Pane = &FilePane{Width: 40, Height: 1, Files: true}
	calls := 0
	req.RecoverFiles = func(candidates []recoveryCandidate) []Mark {
		calls++
		if len(candidates) != 1 || candidates[0].Label != "gift comparison" || candidates[0].Context != "é Open gift comparison now." {
			t.Fatalf("candidates: %#v", candidates)
		}
		c := candidates[0]
		return []Mark{{Start: c.start, End: c.end, Text: "/tmp/gift.png", Groupdict: map[string]any{"file": fileTarget{Path: "/tmp/gift.png"}}}}
	}
	f, err := newStyledFrame(req)
	if err != nil || len(f.marks) != 1 || calls != 1 {
		t.Fatalf("frame=%#v calls=%d err=%v", f, calls, err)
	}
	mark := f.marks[0]
	if f.text.plain[mark.Start:mark.End] != "gift comparison" || mark.Start != len("é Open ") {
		t.Fatalf("Unicode offsets: %#v", mark)
	}
}

func TestDotfilesWrappedRecoveryAndNativePrecedence(t *testing.T) {
	req := testRequest("\x1b[4mgift comparison for\x1b[24m\n\x1b[4mfriends\x1b[24m")
	text, err := parseStyledText(req.ANSI, req)
	if err != nil {
		t.Fatal(err)
	}
	candidates := recoveryCandidates(text, nil, FilePane{Width: 20, Height: 2})
	// Wrapped labels keep a single hint on their first fragment.
	if len(candidates) != 1 || candidates[0].Label != "gift comparison for friends" {
		t.Fatalf("wrapped candidates: %#v", candidates)
	}
	req = testRequest("\x1b]8;;https://example.org\x1b\\\x1b[4mgift comparison\x1b[24m\x1b]8;;\x1b\\")
	req.Type = "hyperlink"
	req.Pane = &FilePane{Width: 80, Height: 1, Files: true}
	req.RecoverFiles = func(candidates []recoveryCandidate) []Mark {
		if len(candidates) != 0 {
			t.Fatalf("native link became candidate: %#v", candidates)
		}
		return nil
	}
	f, err := newStyledFrame(req)
	if err != nil || len(f.marks) != 1 || f.marks[0].Text != "https://example.org" {
		t.Fatalf("native precedence: %#v %v", f, err)
	}
}

func TestDotfilesLateRecoveryAndReceiverCompatibility(t *testing.T) {
	for _, version := range []string{"", "-v2", "-v3", "-v4"} {
		marker := "dotfiles-hints" + version + "://" + strings.Repeat("a", 32) + "/0/0/80/24/0/0"
		state, err := markerAtCursor("\x1b]8;;"+marker+"\x1b\\receiver\x1b]8;;\x1b\\\x1b[1;1H", 80)
		if err != nil || state.ticket == "" || state.version != version {
			t.Fatalf("version %q: %#v %v", version, state, err)
		}
		if version != "-v4" && len((kittyClient{}).recoverFiles(nil, windowState{}, &state, []recoveryCandidate{{Label: "gift comparison"}})) != 0 {
			t.Fatalf("old receiver unexpectedly recovered")
		}
	}
	state := receiverState{ticket: "original", version: "-v4", marker: "original", sequence: "2", pendingRecovery: "3", pane: FilePane{Width: 80, Height: 24}}
	late := state
	late.marker = "late"
	late.sequence = "3"
	late.validation = "rW251bGxd"
	late.pendingRecovery = ""
	wrong := late
	wrong.ticket = "other"
	if state.acceptRecovery(wrong) {
		t.Fatal("accepted a different ticket")
	}
	if !state.acceptRecovery(late) || state.marker != "late" || state.pendingRecovery != "" || state.sequence != "3" {
		t.Fatalf("did not consume late recovery: %#v", state)
	}
	if state.acceptRecovery(late) {
		t.Fatal("accepted recovery twice")
	}
}

func TestDotfilesRecoveryDoesNotClipNeighboringPane(t *testing.T) {
	req := testRequest("\x1b[4mneighbor gift\x1b[24m")
	text, err := parseStyledText(req.ANSI, req)
	if err != nil {
		t.Fatal(err)
	}
	candidates := recoveryCandidates(text, nil, FilePane{Left: 9, Width: 10, Height: 1})
	if len(candidates) != 0 {
		t.Fatalf("clipped neighbor label accepted: %#v", candidates)
	}
}

func TestDotfilesCopyHint(t *testing.T) {
	remote := "remote.example"
	for _, tt := range []struct {
		name string
		mark Mark
		want string
	}{
		{"URL destination", Mark{Text: "https://example.org/a?q=%20&x=1", Is_hyperlink: true}, "https://example.org/a?q=%20&x=1"},
		{"printed URL", Mark{Text: "https://example.org/printed"}, "https://example.org/printed"},
		{"plain file reference", Mark{Text: "src/source file.rs", Groupdict: map[string]any{"file": fileTarget{Path: "src/source file.rs", Line: 42, Column: 7}}}, "src/source file.rs:42:7"},
		{"wrapped image", Mark{Text: "docs/preview.png", Groupdict: map[string]any{"file": fileTarget{Path: "docs/preview.png"}}}, "docs/preview.png"},
		{"file URI", Mark{Text: "file://remote.example/tmp/a%20b.html#L2C3", Groupdict: map[string]any{"file": fileTarget{Path: "/tmp/a b.html", Host: &remote, Line: 2, Column: 3}}}, "file://remote.example/tmp/a%20b.html#L2C3"},
		{"recovered remote file", Mark{Text: "/tmp/a b.html", Groupdict: map[string]any{"file": fileTarget{Path: "/tmp/a b.html", Host: &remote, Line: 2, Column: 3}}}, "file://remote.example/tmp/a%20b.html#L2C3"},
	} {
		t.Run(tt.name, func(t *testing.T) {
			var out strings.Builder
			if err := copyHint(&out, &tt.mark); err != nil {
				t.Fatal(err)
			}
			want := "\x1b]52;c;" + base64.StdEncoding.EncodeToString([]byte(tt.want)) + "\x1b\\"
			if out.String() != want {
				t.Fatalf("clipboard frame = %q, want %q", out.String(), want)
			}
		})
	}
	var out strings.Builder
	if err := copyHint(&out, &Mark{Text: "bad\x1b]52"}); err == nil || out.Len() != 0 {
		t.Fatal("control characters must not reach clipboard")
	}
}
