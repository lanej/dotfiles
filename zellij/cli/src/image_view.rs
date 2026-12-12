//! Pane-aware image preview for Kitty hints. Kitty decodes and transfers the image;
//! this module owns only terminal layout, input, and resize handling.
use crate::{
    image_hints::{Preview, Renderer},
    model_view::Model,
};
use anyhow::{bail, Context, Result};
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::Duration;
use unicode_width::UnicodeWidthChar;

pub const HELP: &str = "\
Usage: zellij-helper preview FILE
       zellij-pane preview [--session NAME] [--tab ID] [--name TITLE] [--cwd DIR] FILE

Use zellij-helper in the current Kitty terminal, or zellij-pane to update
one preview per tab without moving focus. Outside a verified calling pane,
specify the session and tab. The pane command prints its pane ID.
Rerun to reload a changed file. Reopening a model resets the camera.

Images (Kitty icat) fit the window without upscaling. Resize to refit.
Models (Rasterminal) support GLB, glTF, STL, OBJ and PLY by default.
Focus the viewer to use hjkl to orbit, +/- to zoom, r to reset the camera,
and 1/2/3 for wireframe, flat or Phong shading. Press q to close either view.

Examples:
  zellij-helper preview layout.stl
  zellij-pane preview layout.png";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Screen {
    cols: u16,
    rows: u16,
    pixels: Option<(u32, u32)>,
}

#[derive(Debug, Eq, PartialEq)]
struct Placement {
    cols: u16,
    rows: u16,
    left: u16,
    top: u16,
}

impl std::fmt::Display for Placement {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}x{}@{}x{}", self.cols, self.rows, self.left, self.top)
    }
}

fn terminal_size() -> Result<Screen> {
    let mut size: libc::winsize = unsafe { std::mem::zeroed() };
    if unsafe { libc::ioctl(libc::STDIN_FILENO, libc::TIOCGWINSZ, &mut size) } != 0 {
        return Err(io::Error::last_os_error()).context("Cannot read image pane size");
    }
    let pixels = (size.ws_xpixel > 0 && size.ws_ypixel > 0)
        .then_some((u32::from(size.ws_xpixel), u32::from(size.ws_ypixel)));
    Ok(Screen {
        cols: size.ws_col.max(1),
        rows: size.ws_row.max(1),
        pixels,
    })
}

/// Fit within the image body, not beyond source pixels; center in cell-sized
/// bounds. Kitty's --scale-up=no retains sub-cell image pixel sizes.
fn placement(screen: Screen, dimensions: Option<(u32, u32)>) -> Placement {
    let chrome = screen.rows >= 3;
    let body_top = if chrome { 1 } else { 0 };
    let body_rows = if chrome { screen.rows - 2 } else { screen.rows };
    let (pixel_width, pixel_height) = screen
        .pixels
        .unwrap_or((u32::from(screen.cols) * 8, u32::from(screen.rows) * 16));
    let cell_width = f64::from(pixel_width) / f64::from(screen.cols);
    let cell_height = f64::from(pixel_height) / f64::from(screen.rows);

    let (cols, rows) = match dimensions.filter(|&(w, h)| w > 0 && h > 0) {
        Some((width, height)) => {
            let scale = (f64::from(screen.cols) * cell_width / f64::from(width))
                .min(f64::from(body_rows) * cell_height / f64::from(height))
                .min(1.0);
            let width = (f64::from(width) * scale / cell_width).ceil();
            let height = (f64::from(height) * scale / cell_height).ceil();
            (
                (width as u16).clamp(1, screen.cols),
                (height as u16).clamp(1, body_rows),
            )
        }
        None => (screen.cols, body_rows),
    };
    Placement {
        cols,
        rows,
        left: (screen.cols - cols) / 2,
        top: body_top + (body_rows - rows) / 2,
    }
}

fn dimensions_from_bytes(bytes: &[u8]) -> Option<(u32, u32)> {
    let be32 = |i: usize| Some(u32::from_be_bytes(bytes.get(i..i + 4)?.try_into().ok()?));
    let le32 = |i: usize| Some(u32::from_le_bytes(bytes.get(i..i + 4)?.try_into().ok()?));
    let le16 = |i: usize| Some(u16::from_le_bytes(bytes.get(i..i + 2)?.try_into().ok()?));
    let be16 = |i: usize| Some(u16::from_be_bytes(bytes.get(i..i + 2)?.try_into().ok()?));

    let dimensions =
        if bytes.starts_with(b"\x89PNG\r\n\x1a\n") && bytes.get(12..16) == Some(b"IHDR") {
            (be32(16)?, be32(20)?)
        } else if bytes.starts_with(b"GIF87a") || bytes.starts_with(b"GIF89a") {
            (u32::from(le16(6)?), u32::from(le16(8)?))
        } else if bytes.starts_with(b"BM") {
            (le32(18)?, (le32(22)? as i32).unsigned_abs())
        } else if bytes.starts_with(b"\xff\xd8") {
            // Walk JPEG segments to a frame header, not a thumbnail or EXIF width.
            let mut offset = 2;
            loop {
                if *bytes.get(offset)? != 0xff {
                    return None;
                }
                while bytes.get(offset) == Some(&0xff) {
                    offset += 1;
                }
                let marker = *bytes.get(offset)?;
                offset += 1;
                if marker == 0xda || marker == 0xd9 {
                    return None;
                }
                if matches!(marker, 0x01 | 0xd0..=0xd8) {
                    continue;
                }
                let length = usize::from(be16(offset)?);
                if length < 2 || offset.checked_add(length)? > bytes.len() {
                    return None;
                }
                if matches!(marker, 0xc0..=0xc3 | 0xc5..=0xc7 | 0xc9..=0xcb | 0xcd..=0xcf) {
                    if length < 7 {
                        return None;
                    }
                    return Some((u32::from(be16(offset + 5)?), u32::from(be16(offset + 3)?)));
                }
                offset += length;
            }
        } else if bytes.starts_with(b"RIFF") && bytes.get(8..12) == Some(b"WEBP") {
            match bytes.get(12..16)? {
                b"VP8X" if bytes.len() >= 30 => {
                    let read24 = |i: usize| {
                        u32::from(bytes[i])
                            | (u32::from(bytes[i + 1]) << 8)
                            | (u32::from(bytes[i + 2]) << 16)
                    };
                    (read24(24) + 1, read24(27) + 1)
                }
                b"VP8L" if bytes.len() >= 25 && bytes[20] == 0x2f => (
                    1 + u32::from(bytes[21]) + (u32::from(bytes[22] & 0x3f) << 8),
                    1 + u32::from(bytes[22] >> 6)
                        + (u32::from(bytes[23]) << 2)
                        + (u32::from(bytes[24] & 0x0f) << 10),
                ),
                b"VP8 " if bytes.len() >= 30 && bytes.get(23..26) == Some(b"\x9d\x01\x2a") => {
                    (u32::from(le16(26)? & 0x3fff), u32::from(le16(28)? & 0x3fff))
                }
                _ => return None,
            }
        } else {
            return None;
        };
    (dimensions.0 > 0 && dimensions.1 > 0).then_some(dimensions)
}

fn dimensions(path: &Path) -> Option<(u32, u32)> {
    // Headers are small; avoid reading a multi-megabyte image into memory.
    let mut bytes = Vec::new();
    File::open(path)
        .ok()?
        .take(1024 * 1024)
        .read_to_end(&mut bytes)
        .ok()?;
    if let Some(size) = dimensions_from_bytes(&bytes) {
        return Some(size);
    }
    // ImageMagick is already optional for Kitty's less common image formats.
    let output = Command::new("identify")
        .args(["-ping", "-format", "%w %h", "--"])
        .arg(path)
        .output()
        .ok()?;
    if !output.status.success() {
        return None;
    }
    let size = String::from_utf8(output.stdout).ok()?;
    let mut fields = size.split_whitespace();
    let width: u32 = fields.next()?.parse().ok()?;
    let height: u32 = fields.next()?.parse().ok()?;
    (width > 0 && height > 0).then_some((width, height))
}

impl Preview {
    fn command(&self) -> Command {
        let mut command = Command::new(&self.viewer);
        if self.renderer == Renderer::Kitty {
            command.arg("+kitten");
        }
        command.arg("icat");
        command
    }

    fn pixels(&self, size: Screen) -> Option<(u32, u32)> {
        if let Some(pixels) = size.pixels {
            return Some(pixels);
        }
        let output = self
            .command()
            .args(["--print-window-size", "--detection-timeout=1", "--stdin=no"])
            .stdin(Stdio::null())
            .output()
            .ok()?;
        if !output.status.success() {
            return None;
        }
        let stdout = String::from_utf8(output.stdout).ok()?;
        let (width, height) = stdout.trim().split_once('x')?;
        let width: u32 = width.parse().ok()?;
        let height: u32 = height.parse().ok()?;
        // Ignore a whole-window response if it clearly cannot belong to this pane.
        (width > 0
            && height > 0
            && width / u32::from(size.cols) >= 3
            && height / u32::from(size.rows) >= 6
            && width / u32::from(size.cols) <= 40
            && height / u32::from(size.rows) <= 80)
            .then_some((width, height))
    }

    fn render(&self, path: &Path, screen: Screen, dims: Option<(u32, u32)>) -> Result<()> {
        let pixels = self.pixels(screen);
        let screen = Screen { pixels, ..screen };
        let place = placement(screen, dims);
        print!("\x1b[2J\x1b[H");
        io::stdout().flush()?;

        let mut command = self.command();
        command
            .args([
                "--stdin=no",
                "--transfer-mode=stream",
                "--detection-timeout=2",
            ])
            .args(["--scale-up=no", "--align=center", "--place"])
            .arg(place.to_string());
        if let Some((width, height)) = pixels {
            command.arg(format!(
                "--use-window-size={},{},{},{}",
                screen.cols, screen.rows, width, height
            ));
        }
        let status = command
            .arg("--")
            .arg(path)
            .status()
            .context("Cannot launch icat")?;
        if !status.success() {
            bail!("icat failed with {status}");
        }
        if screen.rows >= 3 {
            let name = path
                .file_name()
                .map(|file| file.to_string_lossy().into_owned())
                .unwrap_or_else(|| path.display().to_string());
            let details = dims
                .map(|(w, h)| format!("  {}×{} px", w, h))
                .unwrap_or_default();
            let header = clip(&format!(" {name}{details}"), usize::from(screen.cols));
            let footer = clip(" q / Esc / Enter  close", usize::from(screen.cols));
            print!(
                "\x1b[1;1H\x1b[2m{header}\x1b[0m\x1b[{};1H\x1b[2m{footer}\x1b[0m",
                screen.rows
            );
        }
        io::stdout().flush()?;
        Ok(())
    }
}

fn clip(value: &str, max_width: usize) -> String {
    let mut width = 0;
    let mut clipped = String::new();
    for c in value.chars().filter(|c| !c.is_control()) {
        let cells = UnicodeWidthChar::width(c).unwrap_or(0);
        if width + cells > max_width {
            break;
        }
        clipped.push(c);
        width += cells;
    }
    clipped
}

struct Terminal(libc::termios);

impl Terminal {
    fn enter() -> Result<Self> {
        let mut original = std::mem::MaybeUninit::uninit();
        if unsafe { libc::tcgetattr(0, original.as_mut_ptr()) } != 0 {
            return Err(io::Error::last_os_error()).context("Preview requires a TTY");
        }
        let original = unsafe { original.assume_init() };
        let mut raw = original;
        unsafe { libc::cfmakeraw(&mut raw) };
        raw.c_cc[libc::VMIN] = 0;
        raw.c_cc[libc::VTIME] = 0;
        if unsafe { libc::tcsetattr(0, libc::TCSANOW, &raw) } != 0 {
            return Err(io::Error::last_os_error()).context("Cannot set raw preview input");
        }
        Ok(Self(original))
    }
}

impl Drop for Terminal {
    fn drop(&mut self) {
        unsafe { libc::tcsetattr(0, libc::TCSANOW, &self.0) };
    }
}

// Rasterminal owns the alternate screen for the lifetime of each model.
struct ImageScreen;

impl ImageScreen {
    fn enter() -> Result<Self> {
        print!("\x1b[?1049h\x1b[?25l");
        io::stdout().flush()?;
        Ok(Self)
    }
}

impl Drop for ImageScreen {
    fn drop(&mut self) {
        print!("\x1b[?25h\x1b[?1049l");
        let _ = io::stdout().flush();
    }
}

fn close_key(bytes: &[u8]) -> bool {
    bytes
        .iter()
        .any(|b| matches!(b, b'q' | b'Q' | 13 | 10 | 27 | 3))
}

fn show_error(screen: Screen, message: &str) -> Result<()> {
    let label = clip(&format!("Preview: {message}"), usize::from(screen.cols));
    print!("\x1b[2J\x1b[H{label}");
    io::stdout().flush()?;
    Ok(())
}

pub fn view(mut preview: Preview, slot: Option<&Path>) -> Result<()> {
    let _terminal = Terminal::enter()?;
    let mut last_screen = None;
    let mut model = None;
    let mut image_screen = None;
    let mut image_size = None;
    loop {
        if let Some(slot) = slot {
            let next: Preview = serde_json::from_slice(&fs::read(slot)?)?;
            if preview != next {
                model = None;
                preview = next;
                last_screen = None;
            }
        }
        let screen = terminal_size()?;
        if last_screen.is_none()
            || (preview.renderer != Renderer::Rasterminal && last_screen != Some(screen))
        {
            let result = if preview.renderer == Renderer::Rasterminal {
                image_screen = None;
                Model::start(&preview).map(|viewer| model = Some(viewer))
            } else {
                if image_screen.is_none() {
                    image_screen = Some(ImageScreen::enter()?);
                }
                let path = Path::new(&preview.path);
                if last_screen.is_none() {
                    image_size = dimensions(path);
                }
                preview.render(path, screen, image_size)
            };
            if let Err(error) = result {
                if slot.is_none() {
                    return Err(error);
                }
                show_error(screen, &format!("{error:#}"))?;
            }
            last_screen = Some(screen);
        }
        if let Some(viewer) = &mut model {
            if let Some(status) = viewer.status()? {
                if status.success() {
                    break;
                }
                if slot.is_none() {
                    bail!("rasterminal failed with {status}");
                }
                model = None;
                show_error(screen, &format!("rasterminal failed with {status}"))?;
            }
        }
        // Some Zellij versions do not forward SIGWINCH to every pane. Poll
        // geometry as well as input; this redraws after terminal and pane resizes.
        let mut descriptor = libc::pollfd {
            fd: libc::STDIN_FILENO,
            events: libc::POLLIN,
            revents: 0,
        };
        let ready = unsafe {
            libc::poll(
                &mut descriptor,
                1,
                Duration::from_millis(150).as_millis() as i32,
            )
        };
        if ready < 0 {
            if io::Error::last_os_error().kind() != io::ErrorKind::Interrupted {
                return Err(io::Error::last_os_error()).context("Image preview input failed");
            }
        } else if ready > 0 {
            if descriptor.revents & (libc::POLLHUP | libc::POLLERR | libc::POLLNVAL) != 0 {
                break;
            }
            let mut bytes = [0u8; 64];
            let count = io::stdin().read(&mut bytes)?;
            if count == 0 {
                break;
            }
            if let Some(viewer) = &mut model {
                viewer.send(&mut bytes[..count])?;
            } else if close_key(&bytes[..count]) {
                break;
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn screen(cols: u16, rows: u16, width: u32, height: u32) -> Screen {
        Screen {
            cols,
            rows,
            pixels: Some((width, height)),
        }
    }

    #[test]
    fn tiny_image_never_claims_more_than_one_cell() {
        let place = placement(screen(100, 40, 1000, 800), Some((4, 4)));
        assert_eq!(
            place,
            Placement {
                cols: 1,
                rows: 1,
                left: 49,
                top: 19
            }
        );
    }

    #[test]
    fn resize_down_and_restore_up_to_native_dimensions() {
        let small = placement(screen(50, 20, 500, 400), Some((1600, 900)));
        assert_eq!(
            small,
            Placement {
                cols: 50,
                rows: 15,
                left: 0,
                top: 2
            }
        );
        let large = placement(screen(200, 80, 2000, 1600), Some((1600, 900)));
        assert_eq!(
            large,
            Placement {
                cols: 160,
                rows: 45,
                left: 20,
                top: 17
            }
        );
        assert!(small.cols < large.cols);
    }

    #[test]
    fn portrait_and_unknown_dimensions_stay_inside_body() {
        let viewport = screen(100, 40, 1000, 800);
        let portrait = placement(viewport, Some((600, 1200)));
        assert_eq!(
            portrait,
            Placement {
                cols: 38,
                rows: 38,
                left: 31,
                top: 1
            }
        );
        let unknown = placement(viewport, None);
        assert_eq!(
            unknown,
            Placement {
                cols: 100,
                rows: 38,
                left: 0,
                top: 1
            }
        );
        assert_eq!(
            placement(screen(1, 1, 8, 16), Some((400, 400))).to_string(),
            "1x1@0x0"
        );
    }

    #[test]
    fn reads_native_dimensions_without_decoding_full_images() {
        let mut png = b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR".to_vec();
        png.extend_from_slice(&4u32.to_be_bytes());
        png.extend_from_slice(&10u32.to_be_bytes());
        assert_eq!(dimensions_from_bytes(&png), Some((4, 10)));
        assert_eq!(dimensions_from_bytes(b"GIF89a\x04\0\x0a\0"), Some((4, 10)));
        let mut bmp = vec![0u8; 26];
        bmp[0..2].copy_from_slice(b"BM");
        bmp[18..22].copy_from_slice(&4u32.to_le_bytes());
        bmp[22..26].copy_from_slice(&10u32.to_le_bytes());
        assert_eq!(dimensions_from_bytes(&bmp), Some((4, 10)));
        bmp[22..26].copy_from_slice(&(-10i32).to_le_bytes());
        assert_eq!(dimensions_from_bytes(&bmp), Some((4, 10)));
        let jpeg = b"\xff\xd8\xff\xe0\0\x04\0\0\xff\xc0\0\x08\x08\0\x0a\0\x04\x03";
        assert_eq!(dimensions_from_bytes(jpeg), Some((4, 10)));
        assert_eq!(dimensions_from_bytes(b"not an image"), None);
    }

    #[test]
    fn sanitize_and_fit_terminal_text() {
        assert_eq!(clip(" hi\x1b[31m", 3), " hi");
        assert_eq!(clip("盤面", 2), "盤");
        assert!(close_key(b"q"));
        assert!(close_key(b"\x1b[27u"));
        assert!(!close_key(b"x"));
    }
}
