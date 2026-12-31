//! Pane-aware image preview. Kitty handles normal previews and all transfers.
//! Decode locally only for explicit zoom, which can show part of the image.
pub(crate) mod settings;

use self::settings::{Action, Settings};
use crate::{
    image_hints::{Preview, Renderer},
    model_view::Model,
};
use anyhow::{bail, Context, Result};
use image::{
    codecs::png::{CompressionType, FilterType as PngFilter, PngEncoder},
    imageops::FilterType,
    DynamicImage,
};
use std::fs;
use std::io::{self, Read, Write};
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};
use unicode_width::UnicodeWidthChar;

pub const HELP: &str = "\
Usage: zellij-helper preview FILE
       zellij-pane preview [--session NAME] [--tab ID] [--name TITLE] [--cwd DIR] FILE

Use zellij-helper in the current Kitty terminal, or zellij-pane to update
one preview per tab without moving focus. Outside a verified calling pane,
specify the session and tab. The pane command prints its pane ID.
Rerun to reload a changed file. Reopening a model resets the camera.

Image controls: ~/.config/dotfiles/keybindings.toml [image_view]
Image programs: ~/.config/zellij/file-routes.toml [image_view.*]
Images start centered and shrink to fit. By default, press +/= or - to zoom, hjkl to pan,
f to fit the pane, 1 for actual pixels, and 0 or r to reset.
Press c to copy the path, o to open the folder, or O to open the image
in the default application.
Models (Rasterminal) support GLB, glTF, STL, OBJ and PLY by default.
Focus the viewer to use hjkl to orbit, +/- to zoom, r to reset the camera,
and 1/2/3 for wireframe, flat or Phong shading. Press q to close the model.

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

type Size = (u32, u32);

impl Screen {
    fn body_rows(self) -> u16 {
        if self.rows >= 3 {
            self.rows - 2
        } else {
            self.rows
        }
    }

    fn pixels(self) -> Size {
        self.pixels
            .unwrap_or((u32::from(self.cols) * 8, u32::from(self.rows) * 16))
    }

    fn body(self) -> Size {
        let (w, h) = self.pixels();
        (
            w,
            ((u64::from(h) * u64::from(self.body_rows()) / u64::from(self.rows)) as u32).max(1),
        )
    }

    fn placement(self, (width, height): Size) -> Placement {
        let (w, h) = self.pixels();
        let cells = |px, total: u32, count: u16| {
            (u64::from(px) * u64::from(count))
                .div_ceil(u64::from(total))
                .clamp(1, u64::from(count)) as u16
        };
        let cols = cells(width, w, self.cols);
        let rows = cells(height, h, self.rows).min(self.body_rows());
        Placement {
            cols,
            rows,
            left: (self.cols - cols) / 2,
            top: (self.rows - rows) / 2,
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
enum Zoom {
    #[default]
    Auto,
    Fit,
    Manual(f64),
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
struct View {
    zoom: Zoom,
    // Displacement from the image center, measured in source pixels.
    offset: (f64, f64),
}

impl View {
    fn scale(self, (w, h): Size, (width, height): Size) -> f64 {
        let fit = (f64::from(w) / f64::from(width)).min(f64::from(h) / f64::from(height));
        match self.zoom {
            Zoom::Auto => fit.min(1.0),
            Zoom::Fit => fit,
            Zoom::Manual(scale) => scale,
        }
    }

    fn constrain(&mut self, body: Size, size: Size) {
        let scale = self.scale(body, size);
        let clamp = |offset: f64, pixels, source| {
            let limit = ((f64::from(source) - f64::from(pixels) / scale) / 2.0).max(0.0);
            offset.clamp(-limit, limit)
        };
        self.offset.0 = clamp(self.offset.0, body.0, size.0);
        self.offset.1 = clamp(self.offset.1, body.1, size.1);
    }

    fn key(&mut self, key: Action, body: Size, size: Size) {
        let scale = self.scale(body, size);
        match key {
            Action::Reset => *self = Self::default(),
            Action::Fit => {
                *self = Self {
                    zoom: Zoom::Fit,
                    ..Self::default()
                }
            }
            Action::Actual => self.zoom = Zoom::Manual(1.0),
            Action::ZoomIn => {
                // Stop when one source pixel spans the shorter pane dimension.
                let limit = f64::from(body.0.min(body.1));
                self.zoom = Zoom::Manual((scale * 1.25).min(limit.max(scale)));
            }
            Action::ZoomOut => {
                self.zoom = Zoom::Manual((scale / 1.25).max(1.0 / f64::from(size.0.max(size.1))))
            }
            Action::Left => self.offset.0 -= f64::from(body.0) / (4.0 * scale),
            Action::Right => self.offset.0 += f64::from(body.0) / (4.0 * scale),
            Action::Up => self.offset.1 -= f64::from(body.1) / (4.0 * scale),
            Action::Down => self.offset.1 += f64::from(body.1) / (4.0 * scale),
            _ => return,
        }
        self.constrain(body, size);
    }

    fn visible(self, body: Size, size: Size) -> Region {
        let scale = self.scale(body, size);
        let axis = |pixels: u32, source: u32, offset: f64| {
            let length = ((f64::from(pixels) / scale).round() as u32).clamp(1, source);
            let start =
                ((f64::from(source - length) / 2.0 + offset).round() as u32).min(source - length);
            let shown = ((f64::from(source) * scale).round() as u32).clamp(1, pixels);
            (start, length, shown)
        };
        let (x, width, w) = axis(body.0, size.0, self.offset.0);
        let (y, height, h) = axis(body.1, size.1, self.offset.1);
        Region {
            x,
            y,
            width,
            height,
            output: (w, h),
        }
    }
}

#[derive(Debug, PartialEq)]
struct Region {
    x: u32,
    y: u32,
    width: u32,
    height: u32,
    output: Size,
}

impl Region {
    // Crop first so even a very deep zoom only allocates a pane-sized output.
    fn render(&self, source: &DynamicImage) -> DynamicImage {
        let resize = |image: &DynamicImage| {
            image.resize_exact(self.output.0, self.output.1, FilterType::Triangle)
        };
        if (self.width, self.height) == (source.width(), source.height()) {
            return resize(source);
        }
        let region = source.crop_imm(self.x, self.y, self.width, self.height);
        if (self.width, self.height) == self.output {
            region
        } else {
            resize(&region)
        }
    }
}

fn reader(path: &Path) -> Option<image::ImageReader<io::BufReader<fs::File>>> {
    image::ImageReader::open(path)
        .ok()?
        .with_guessed_format()
        .ok()
}

fn identify(path: &Path, args: &[String]) -> Option<Size> {
    // ImageMagick is already optional for Kitty's less common image formats.
    let output = Command::new(&args[0])
        .args(&args[1..])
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

#[cfg_attr(test, derive(Default))]
struct Image {
    settings: Settings,
    size: Option<Size>,
    body: Size,
    view: View,
    source: Option<DynamicImage>,
    fit_only: bool,
}

impl Image {
    fn open(path: &Path, settings: Settings) -> Self {
        let size = reader(path)
            .and_then(|r| r.into_dimensions().ok())
            .filter(|&(w, h)| w > 0 && h > 0);
        Self {
            size: size.or_else(|| identify(path, &settings.programs.identify)),
            settings,
            fit_only: size.is_none(),
            view: View::default(),
            body: (0, 0),
            source: None,
        }
    }

    fn keys(&mut self, keys: &[u8]) -> bool {
        let previous = self.view;
        for key in keys.iter().filter_map(|&byte| self.settings.action(byte)) {
            if !self.fit_only || matches!(key, Action::Fit | Action::Reset) {
                self.view
                    .key(key, self.body, self.size.unwrap_or(self.body));
            }
        }
        if !matches!(self.view.zoom, Zoom::Manual(_)) {
            self.source = None;
        }
        self.view != previous
    }

    fn prepare(&mut self, path: &Path, body: Size) -> (Size, Option<DynamicImage>) {
        self.body = body;
        let Some(size) = self.size else {
            return (body, None);
        };
        if matches!(self.view.zoom, Zoom::Manual(_)) && self.source.is_none() {
            self.source = reader(path).and_then(|r| r.decode().ok());
            if self.source.is_none() {
                // Keep Kitty's normal preview available if our decoder rejects the file.
                self.view = View::default();
                self.fit_only = true;
            }
        }
        self.view.constrain(body, size);
        let region = self.view.visible(body, size);
        let frame = self.source.as_ref().map(|source| region.render(source));
        (region.output, frame)
    }

    fn label(&self) -> String {
        let mode = if self.view.zoom == Zoom::Fit {
            "fit "
        } else {
            ""
        };
        let Some(size) = self.size else {
            return mode.to_owned();
        };
        let percent = self.view.scale(self.body, size) * 100.0;
        format!("{mode}{percent:.0}%  {}×{} px  ", size.0, size.1)
    }

    fn controls(&self, cols: u16) -> String {
        self.settings.controls(cols, self.fit_only)
    }

    fn close_key(&self, bytes: &[u8]) -> bool {
        bytes
            .iter()
            .any(|&byte| self.settings.action(byte) == Some(Action::Close))
    }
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

    fn render(&self, path: &Path, screen: Screen, image: &mut Image) -> Result<()> {
        let screen = Screen {
            pixels: self.pixels(screen),
            ..screen
        };
        let (output, frame) = image.prepare(path, screen.body());
        // Clear text from the home position. A full erase (ED 2) also
        // deletes graphics. Let icat replace our image by ID in one update.
        print!("\x1b[?2026h\x1b[H\x1b[0J");
        io::stdout().flush()?;
        let result = self.draw(path, screen, image, screen.placement(output), frame);
        print!("\x1b[?2026l");
        io::stdout().flush()?;
        result
    }

    fn draw(
        &self,
        path: &Path,
        screen: Screen,
        image: &Image,
        place: Placement,
        frame: Option<DynamicImage>,
    ) -> Result<()> {
        let mut command = self.command();
        command
            .args([
                "--transfer-mode=stream",
                "--detection-timeout=2",
                "--align=center",
                "--place",
            ])
            .arg(place.to_string())
            .arg(format!("--image-id={}", std::process::id()))
            .arg(if image.view.zoom == Zoom::Fit {
                "--scale-up=yes"
            } else {
                "--scale-up=no"
            });
        if let Some((width, height)) = screen.pixels {
            command.arg(format!(
                "--use-window-size={},{},{},{}",
                screen.cols, screen.rows, width, height
            ));
        }
        let status = if let Some(frame) = frame {
            let mut child = command
                .arg("--stdin=yes")
                .stdin(Stdio::piped())
                .spawn()
                .context("Cannot launch icat")?;
            let pipe = child.stdin.take().context("Missing icat input")?;
            let encoded = frame.write_with_encoder(PngEncoder::new_with_quality(
                pipe,
                CompressionType::Fast,
                PngFilter::NoFilter,
            ));
            let status = child.wait()?;
            encoded.context("Cannot stream the zoomed image")?;
            status
        } else {
            command
                .args(["--stdin=no", "--"])
                .arg(path)
                .status()
                .context("Cannot launch icat")?
        };
        if !status.success() {
            bail!("icat failed with {status}");
        }
        if screen.rows >= 3 {
            let name = path
                .file_name()
                .map(|file| file.to_string_lossy().into_owned())
                .unwrap_or_else(|| path.display().to_string());
            let header = clip(
                &format!(" {}{name}", image.label()),
                usize::from(screen.cols),
            );
            let footer = image.controls(screen.cols);
            print!(
                "\x1b[1;1H\x1b[2m{header}\x1b[0m\x1b[{};1H\x1b[2m{footer}\x1b[0m",
                screen.rows
            );
        }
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

fn copy_path(path: &str, args: &[String]) -> Result<()> {
    let mut child = Command::new(&args[0])
        .args(&args[1..])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .context("Cannot start clipboard tool")?;
    let written = child
        .stdin
        .take()
        .context("Missing stdin")?
        .write_all(path.as_bytes());
    let status = child.wait()?;
    written?;
    if !status.success() {
        bail!("Clipboard tool failed with {status}");
    }
    Ok(())
}

fn open_target(path: &Path, args: &[String]) -> Result<()> {
    let mut command = args.to_vec();
    command.push(path.to_str().context("Invalid path")?.into());
    crate::file_routes::background(&command, path.parent().unwrap_or(path))
}

fn footer(screen: Screen, message: &str) -> Result<()> {
    let label = clip(message, usize::from(screen.cols));
    print!("\x1b[{};1H\x1b[2K\x1b[2m{label}\x1b[0m", screen.rows);
    io::stdout().flush()?;
    Ok(())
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
    let mut image = None;
    let mut redraw = false;
    let mut restore_controls: Option<Instant> = None;
    loop {
        if let Some(slot) = slot {
            let next: Preview = serde_json::from_slice(&fs::read(slot)?)?;
            if preview != next {
                model = None;
                image = None;
                preview = next;
                last_screen = None;
            }
        }
        let screen = terminal_size()?;
        if last_screen.is_none()
            || (preview.renderer != Renderer::Rasterminal
                && (redraw || last_screen != Some(screen)))
        {
            restore_controls = None;
            let result = if preview.renderer == Renderer::Rasterminal {
                image_screen = None;
                Model::start(&preview).map(|viewer| model = Some(viewer))
            } else {
                if image_screen.is_none() {
                    image_screen = Some(ImageScreen::enter()?);
                }
                let path = Path::new(&preview.path);
                let active = match image {
                    Some(ref mut active) => active,
                    None => image.insert(Image::open(path, Settings::load()?)),
                };
                redraw = false;
                preview.render(path, screen, active)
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
        if restore_controls.is_some_and(|deadline| Instant::now() >= deadline) {
            if let Some(active) = &image {
                footer(screen, &active.controls(screen.cols))?;
            }
            restore_controls = None;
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
            } else if let Some(image) = &mut image {
                if image.close_key(&bytes[..count]) {
                    break;
                }
                redraw = image.keys(&bytes[..count]);
                let desktop = image.settings.desktop();
                let path = Path::new(&preview.path);
                for &key in &bytes[..count] {
                    let action = match image.settings.action(key) {
                        Some(Action::CopyPath) => {
                            copy_path(&preview.path, desktop.clipboard()).map(|_| "Path copied")
                        }
                        Some(Action::OpenFolder) => path
                            .parent()
                            .context("Missing parent folder")
                            .and_then(|dir| open_target(dir, &desktop.open_folder))
                            .map(|_| "Folder opened"),
                        Some(Action::OpenFile) => {
                            open_target(path, &desktop.open_file).map(|_| "Image opened")
                        }
                        _ => continue,
                    };
                    match action {
                        Ok(message) => footer(screen, message)?,
                        Err(error) => footer(screen, &format!("{error:#}"))?,
                    }
                    restore_controls = Some(Instant::now() + Duration::from_secs(2));
                }
            } else if bytes[..count]
                .iter()
                .any(|b| matches!(b, b'q' | b'Q' | 13 | 10 | 27 | 3))
            {
                // A failed model has no active image bindings.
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

    fn placement(screen: Screen, size: Option<Size>) -> Placement {
        let body = screen.body();
        screen.placement(
            size.map(|size| View::default().visible(body, size).output)
                .unwrap_or(body),
        )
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
    fn zoom_and_fit_start_from_the_displayed_size_and_reset_to_native() {
        let mut image = Image {
            size: Some((720, 405)),
            body: (1545, 1500),
            ..Image::default()
        };
        let shown = |image: &Image| image.view.visible(image.body, image.size.unwrap()).output;
        assert_eq!(shown(&image), (720, 405));
        assert!(image.keys(b"+"));
        assert_eq!(shown(&image), (900, 506));
        assert!(image.keys(b"-"));
        assert_eq!(shown(&image), (720, 405));
        assert!(image.keys(b"f"));
        assert_eq!(shown(&image), (1545, 869));
        image.body = (640, 450);
        assert_eq!(shown(&image), (640, 360));
        assert!(image.keys(b"="));
        assert_eq!(shown(&image), (640, 450));
        assert!(image.keys(b"0"));
        image.body = (1545, 1500);
        assert_eq!(shown(&image), (720, 405));
    }

    #[test]
    fn pan_at_native_resolution_stops_at_edges_and_resets() {
        let mut image = Image {
            size: Some((800, 600)),
            body: (400, 300),
            ..Image::default()
        };
        let visible = |image: &Image| image.view.visible(image.body, image.size.unwrap());
        assert!(!image.keys(b"hjkl"));
        assert!(image.keys(b"1"));
        assert_eq!(
            visible(&image),
            Region {
                x: 200,
                y: 150,
                width: 400,
                height: 300,
                output: (400, 300)
            }
        );
        assert!(image.keys(b"hhhkkk"));
        assert_eq!((visible(&image).x, visible(&image).y), (0, 0));
        assert!(!image.keys(b"h"));
        assert!(image.keys(b"llllljjjjj"));
        assert_eq!((visible(&image).x, visible(&image).y), (400, 300));
        assert!(image.keys(b"r"));
        assert_eq!(image.view, View::default());
    }

    #[test]
    fn panning_changes_visible_pixels_and_reopening_drops_the_old_view() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("preview.png");
        let pixels = image::RgbImage::from_fn(8, 4, |x, y| image::Rgb([x as u8, y as u8, 10]));
        pixels.save(&path).unwrap();
        let mut image = Image::open(&path, Settings::default());
        assert_eq!(image.prepare(&path, (4, 4)).0, (4, 2));
        assert!(image.keys(b"1ll"));
        let (_, frame) = image.prepare(&path, (4, 4));
        assert_eq!(frame.unwrap().to_rgb8().get_pixel(0, 0).0, [4, 0, 10]);
        image::RgbImage::new(2, 3).save(&path).unwrap();
        image = Image::open(&path, Settings::default());
        let (size, frame) = image.prepare(&path, (4, 4));
        assert_eq!(size, (2, 3));
        assert!(frame.is_none());
    }

    #[test]
    fn sanitize_and_fit_terminal_text() {
        assert_eq!(clip(" hi\x1b[31m", 3), " hi");
        assert_eq!(clip("盤面", 2), "盤");
        let image = Image::default();
        assert!(image.close_key(b"q"));
        assert!(image.close_key(b"\x1b[27u"));
        assert!(!image.close_key(b"x"));
    }
}
