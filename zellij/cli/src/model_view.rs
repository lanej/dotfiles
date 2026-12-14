//! Keep Rasterminal's output on the real pane for graphics and resize queries.
//! Only input needs a second TTY so we can translate normal-mode keys.
use crate::image_hints::Preview;
use anyhow::{Context, Result};
use nix::{
    fcntl::{fcntl, FcntlArg, FdFlag, OFlag},
    pty::openpty,
    sys::{
        signal::{kill, Signal},
        termios::tcgetattr,
    },
    unistd::Pid,
};
use std::fs::File;
use std::io::{self, Write};
use std::process::{Child, Command, ExitStatus};
use std::time::Duration;

pub struct Model {
    child: Child,
    input: File,
    keys: Keys,
}

impl Model {
    pub fn start(preview: &Preview) -> Result<Self> {
        let raw = tcgetattr(io::stdin())?;
        let pty = openpty(None, Some(&raw))?;
        fcntl(&pty.master, FcntlArg::F_SETFD(FdFlag::FD_CLOEXEC))?;
        fcntl(&pty.master, FcntlArg::F_SETFL(OFlag::O_NONBLOCK))?;
        let child = Command::new(&preview.viewer)
            .arg(&preview.path)
            .stdin(pty.slave)
            .spawn()
            .context("Cannot start rasterminal")?;
        Ok(Self {
            child,
            input: pty.master.into(),
            keys: Keys::Plain,
        })
    }

    pub fn status(&mut self) -> io::Result<Option<ExitStatus>> {
        self.child.try_wait()
    }

    pub fn send(&mut self, bytes: &mut [u8]) -> io::Result<()> {
        self.keys.translate(bytes);
        self.input.write_all(bytes)
    }
}

impl Drop for Model {
    fn drop(&mut self) {
        if let Ok(None) = self.child.try_wait() {
            // Give the viewer time to restore mouse mode and the alternate screen.
            let _ = kill(Pid::from_raw(self.child.id() as i32), Signal::SIGTERM);
            for _ in 0..30 {
                if let Ok(Some(_)) = self.child.try_wait() {
                    return;
                }
                std::thread::sleep(Duration::from_millis(10));
            }
            let _ = self.child.kill();
            let _ = self.child.wait();
            print!("\x1b[?1002l\x1b[?1006l\x1b[?25h\x1b[?1049l");
            let _ = io::stdout().flush();
        }
    }
}

// Mouse, arrow and capability replies can span multiple reads. In particular,
// a Kitty graphics reply is an APC string, not a series of key presses.
enum Keys {
    Plain,
    Escape,
    Csi,
    String,
    StringEscape,
}

impl Keys {
    fn translate(&mut self, bytes: &mut [u8]) {
        use Keys::*;
        for byte in bytes {
            *self = match (&*self, *byte) {
                (Plain, 27) => Escape,
                (Escape, b'[' | b'O') => Csi,
                (Escape, b'_' | b']' | b'P') => String,
                (String, 27) => StringEscape,
                (StringEscape, b'\\') | (String, 7) => Plain,
                (String | StringEscape, _) => String,
                (Csi, 0x20..=0x3f) => Csi,
                (Csi | Escape, _) => Plain,
                (Plain, key) => {
                    *byte = match key {
                        b'h' => b'a',
                        b'j' => b's',
                        b'k' => b'w',
                        b'l' => b'd',
                        b'=' => b'+',
                        _ => key,
                    };
                    Plain
                }
            };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn movement_preserves_uppercase_shortcuts_and_split_terminal_replies() {
        let mut keys = Keys::Plain;
        let mut input = *b"hjklKL=+-r123q\x1b[A\x1b[<0;1;2M\x1b_Gi=31;hello kitty\x1b\\h";
        for part in input.chunks_mut(3) {
            keys.translate(part);
        }
        assert_eq!(
            &input,
            b"aswdKL++-r123q\x1b[A\x1b[<0;1;2M\x1b_Gi=31;hello kitty\x1b\\a"
        );
    }
}
