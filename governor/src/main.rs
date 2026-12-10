//! a3i governor: an HTTP front for llama-server that sets the paced ggml-vulkan backend
//! (`../patch`) for a desktop in use. Prompt processing runs paced, so the desktop keeps its
//! frame rate. Token generation runs unpaced: with compute preemption on in the kernel it does
//! not disturb the desktop, and pacing costs it 15–35%.
//!
//! The backend tells the two apart itself. The governor writes a budget with
//! `VK_PACE_HEAVY_GRAPHS` into the control block, and the backend then paces the graphs that
//! have a heavy node, which are the prompt batches, and leaves the others alone.
//!
//! While nobody is at the desktop the prompt runs with the longer budget of `--idle-budget-us`,
//! 16 ms unless told otherwise; 0 takes pacing off. The compositor says when
//! (`ext-idle-notify-v1`): after `--idle-s` without input the governor writes that setting, and
//! with the first input it writes the budget back. A paced prompt takes the new budget up with
//! its next dispatch. An unpaced one has its batch queued on the GPU already and takes it up
//! with the next batch, seconds later; the idle budget is for that.
//!
//! `GET /a3i/status` reports the desktop state, the budgets, and the head of the control block,
//! for the panel widget (`../plasmoid`). `GET /a3i/chat` is a one-page chat client for the
//! models behind it (`chat.html`, built into the binary).

use std::convert::Infallible;
use std::error::Error;
use std::fs::OpenOptions;
use std::io;
use std::net::SocketAddr;
use std::os::fd::AsFd;
use std::os::unix::fs::{FileExt, OpenOptionsExt};
use std::path::PathBuf;
use std::process::ExitCode;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use http_body_util::combinators::BoxBody;
use http_body_util::{BodyExt, Full};
use hyper::body::{Bytes, Incoming};
use hyper::header::{CONNECTION, CONTENT_TYPE, HOST, HeaderMap, HeaderValue, UPGRADE};
use hyper::server::conn::http1;
use hyper::service::service_fn;
use hyper::{Method, Request, Response, StatusCode, Uri, Version};
use hyper_util::client::legacy::Client;
use hyper_util::client::legacy::connect::HttpConnector;
use hyper_util::rt::{TokioExecutor, TokioIo};
use tokio::io::Interest;
use tokio::io::unix::AsyncFd;
use tokio::net::TcpListener;
use tokio::signal::unix::{SignalKind, signal};
use wayland_client::backend::WaylandError;
use wayland_client::globals::{GlobalListContents, registry_queue_init};
use wayland_client::protocol::wl_registry::{self, WlRegistry};
use wayland_client::protocol::wl_seat::WlSeat;
use wayland_client::{Connection, Dispatch, EventQueue, QueueHandle, delegate_noop};
use wayland_protocols::ext::idle_notify::v1::client::ext_idle_notification_v1::{self, ExtIdleNotificationV1};
use wayland_protocols::ext::idle_notify::v1::client::ext_idle_notifier_v1::ExtIdleNotifierV1;

const USAGE: &str = "\
a3i-governor --ctl FILE [options]

  --ctl FILE            control block shared with llama-server (its GGML_VK_PACE_CTL)
  --listen ADDR         address clients connect to                  [127.0.0.1:8088]
  --upstream URL        llama-server                                [http://127.0.0.1:8080]
  --budget-us N         budget of a paced submission                [3000]
  --gap-us N            idle time after each paced submission       [0]
  --idle-s N            seconds without input until the desktop counts as idle; 0: never [10]
  --idle-budget-us N    budget while it is idle; 0: pacing off      [16000]
";

/// `sizeof(vk_pace_control)` in ggml-vulkan-types.h. The governor writes the first three fields:
/// budget_us, gap_us and flags, each a native-endian u32.
const CTL_SIZE: u64 = 176;
const PATTERN_LEN: usize = 12;
type Pattern = [u8; PATTERN_LEN];

/// The fields ahead of `hist`: the pattern, `light_graphs`, and the backend's four counters
/// (submits, busy_us, idle_us, max_us).
const CTL_HEAD: usize = 48;

/// Answered by the governor itself; every other path goes upstream.
const STATUS_PATH: &str = "/a3i/status";
const CHAT_PATH: &str = "/a3i/chat";

/// The chat page. It talks to the API on its own origin, so it needs no CORS and no address.
const CHAT_PAGE: &str = include_str!("chat.html");

/// `VK_PACE_HEAVY_GRAPHS` in ggml-vulkan-types.h: a graph without a heavy node is not paced.
const HEAVY_GRAPHS: u32 = 2;

/// What the control block holds for a budget: no gap and no flag with 0, which is pacing off.
fn pattern(budget_us: u32, gap_us: u32) -> Pattern {
    let mut pattern = [0; PATTERN_LEN];
    if budget_us > 0 {
        pattern[..4].copy_from_slice(&budget_us.to_ne_bytes());
        pattern[4..8].copy_from_slice(&gap_us.to_ne_bytes());
        pattern[8..].copy_from_slice(&HEAVY_GRAPHS.to_ne_bytes());
    }
    pattern
}

type BoxedBody = BoxBody<Bytes, hyper::Error>;
type BoxError = Box<dyn Error + Send + Sync>;

struct Config {
    ctl: PathBuf,
    listen: SocketAddr,
    upstream: String,
    budget_us: u32,
    gap_us: u32,
    idle_ms: u32,
    idle_budget_us: u32,
}

impl Config {
    fn from_args() -> Result<Self, String> {
        let mut ctl = None;
        let mut listen = "127.0.0.1:8088".to_string();
        let mut upstream = "http://127.0.0.1:8080".to_string();
        let (mut budget_us, mut gap_us, mut idle_s, mut idle_budget_us) = (3000u32, 0u32, 10u32, 16000u32);

        let mut args = std::env::args().skip(1);
        while let Some(arg) = args.next() {
            let mut value = || args.next().ok_or(format!("{arg} needs a value"));
            let number = |v: String| v.parse::<u32>().map_err(|_| format!("{arg}: not a number: {v}"));
            match arg.as_str() {
                "--ctl" => ctl = Some(PathBuf::from(value()?)),
                "--listen" => listen = value()?,
                "--upstream" => upstream = value()?,
                "--budget-us" => budget_us = number(value()?)?,
                "--gap-us" => gap_us = number(value()?)?,
                "--idle-s" => idle_s = number(value()?)?,
                "--idle-budget-us" => idle_budget_us = number(value()?)?,
                _ => return Err(format!("unknown argument {arg}")),
            }
        }
        if budget_us == 0 {
            return Err("--budget-us must be above 0".into());
        }
        if idle_budget_us != 0 && idle_budget_us < budget_us {
            return Err(format!(
                "--idle-budget-us ({idle_budget_us}) must be 0 or at least --budget-us ({budget_us})"
            ));
        }
        let upstream = upstream.trim_end_matches('/').to_string();
        if !upstream.starts_with("http://") || upstream.parse::<Uri>().is_err() {
            return Err(format!("--upstream must be an http:// URL, got {upstream}"));
        }
        Ok(Self {
            ctl: ctl.ok_or("--ctl is required")?,
            listen: listen.parse().map_err(|_| format!("--listen: not an address: {listen}"))?,
            upstream,
            budget_us,
            gap_us,
            idle_ms: idle_s.checked_mul(1000).ok_or("--idle-s is too long")?,
            idle_budget_us,
        })
    }
}

/// The control file is opened for every access. llama-server maps whatever file the path names
/// when it starts, so a file held open here could be a stale one after the path was replaced.
fn ctl_file(path: &PathBuf) -> io::Result<std::fs::File> {
    let file = OpenOptions::new().read(true).write(true).create(true).mode(0o600).open(path)?;
    if file.metadata()?.len() < CTL_SIZE {
        file.set_len(CTL_SIZE)?;
    }
    Ok(file)
}

fn ctl_read(path: &PathBuf) -> io::Result<Pattern> {
    let mut pattern = [0; PATTERN_LEN];
    ctl_file(path)?.read_exact_at(&mut pattern, 0)?;
    Ok(pattern)
}

fn ctl_write(path: &PathBuf, pattern: &Pattern) -> io::Result<()> {
    ctl_file(path)?.write_all_at(pattern, 0)
}

struct Governor {
    cfg: Config,
    client: Client<HttpConnector, BoxedBody>,
    started: Instant,
    /// The compositor has reported no input for `--idle-s`, and none since.
    user_idle: AtomicBool,
    /// The compositor connection for idle notifications is up.
    idle_watching: AtomicBool,
}

impl Governor {
    fn log(&self, message: impl std::fmt::Display) {
        eprintln!("[{:9.3}] {message}", self.started.elapsed().as_secs_f64());
    }

    /// Writes the setting for the desktop as it is now: the budget, or while nobody is at it the
    /// idle budget, which is pacing off unless one was given.
    fn ctl_set(&self) {
        let cfg = &self.cfg;
        let idle = self.user_idle.load(Ordering::Relaxed);
        let pattern = if idle { pattern(cfg.idle_budget_us, 0) } else { pattern(cfg.budget_us, cfg.gap_us) };
        if let Err(e) = ctl_write(&cfg.ctl, &pattern) {
            self.log(format_args!("cannot write {}: {e}", cfg.ctl.display()));
        }
    }

    /// The idle setting, for the log.
    fn idle_setting(&self) -> String {
        match self.cfg.idle_budget_us {
            0 => "pacing off".into(),
            budget_us => format!("budget {budget_us} us"),
        }
    }
}

/// What the compositor's events are dispatched to.
struct IdleWatch(Arc<Governor>);

impl Dispatch<ExtIdleNotificationV1, ()> for IdleWatch {
    fn event(
        watch: &mut Self,
        _: &ExtIdleNotificationV1,
        event: ext_idle_notification_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        let idle = match event {
            ext_idle_notification_v1::Event::Idled => true,
            ext_idle_notification_v1::Event::Resumed => false,
            _ => return,
        };
        let gov = &watch.0;
        gov.user_idle.store(idle, Ordering::Relaxed);
        gov.ctl_set();
        if idle {
            gov.log(format_args!("no input: {}", gov.idle_setting()));
        } else {
            gov.log(format_args!("input: budget {} us", gov.cfg.budget_us));
        }
    }
}

impl Dispatch<WlRegistry, GlobalListContents> for IdleWatch {
    fn event(_: &mut Self, _: &WlRegistry, _: wl_registry::Event, _: &GlobalListContents, _: &Connection, _: &QueueHandle<Self>) {}
}

delegate_noop!(IdleWatch: ignore WlSeat);
delegate_noop!(IdleWatch: ExtIdleNotifierV1);

/// Asks the compositor to say when the first seat has had no input for `--idle-s`. This is the
/// notification that idle inhibitors hold back, so a desktop playing a video counts as in use.
fn idle_connect(idle_ms: u32) -> Result<(Connection, EventQueue<IdleWatch>), BoxError> {
    let conn = Connection::connect_to_env()?;
    let (globals, queue) = registry_queue_init::<IdleWatch>(&conn)?;
    let handle = queue.handle();
    let notifier: ExtIdleNotifierV1 = globals.bind(&handle, 1..=1, ())?;
    let seat: WlSeat = globals.bind(&handle, 1..=1, ())?;
    notifier.get_idle_notification(idle_ms, &seat, &handle, ());
    Ok((conn, queue))
}

/// Dispatches the compositor's events for as long as the connection lasts.
async fn idle_watch(gov: Arc<Governor>, conn: Connection, mut queue: EventQueue<IdleWatch>) -> Result<Infallible, BoxError> {
    let socket = conn.as_fd().try_clone_to_owned()?;
    // SAFETY: the AsyncFd owns the descriptor, which so stays open and the same until it is dropped.
    let socket = unsafe { AsyncFd::register_with_interest(socket, Interest::READABLE) }?;
    let mut watch = IdleWatch(gov);
    loop {
        queue.dispatch_pending(&mut watch)?;
        queue.flush()?;
        let Some(read) = queue.prepare_read() else { continue };
        let mut ready = socket.readable().await?;
        match read.read() {
            Err(WaylandError::Io(e)) if e.kind() == io::ErrorKind::WouldBlock => ready.clear_ready(),
            result => drop(result?),
        }
    }
}

fn strip_hop_headers(headers: &mut HeaderMap) {
    for name in [CONNECTION.as_str(), UPGRADE.as_str(), "keep-alive", "proxy-connection"] {
        headers.remove(name);
    }
}

fn plain(status: StatusCode, message: String) -> Response<BoxedBody> {
    let body = Full::new(Bytes::from(message)).map_err(|never| match never {}).boxed();
    let mut response = Response::new(body);
    *response.status_mut() = status;
    response.headers_mut().insert(CONTENT_TYPE, "text/plain".parse().unwrap());
    response
}

/// The desktop state, the budgets the governor was given, and what the control block holds now.
/// Reads the block only: a status poll does not write the pattern.
fn status(gov: &Governor) -> Response<BoxedBody> {
    let cfg = &gov.cfg;
    let mut head = [0u8; CTL_HEAD];
    if let Err(e) = ctl_file(&cfg.ctl).and_then(|file| file.read_exact_at(&mut head, 0)) {
        return plain(StatusCode::INTERNAL_SERVER_ERROR, format!("a3i-governor: {}: {e}\n", cfg.ctl.display()));
    }
    let u32_at = |o: usize| u32::from_ne_bytes(<[u8; 4]>::try_from(&head[o..o + 4]).unwrap());
    let u64_at = |o: usize| u64::from_ne_bytes(<[u8; 8]>::try_from(&head[o..o + 8]).unwrap());
    let desktop = if !gov.idle_watching.load(Ordering::Relaxed) {
        "unknown"
    } else if gov.user_idle.load(Ordering::Relaxed) {
        "idle"
    } else {
        "in use"
    };
    let body = format!(
        "{{\"desktop\":\"{desktop}\",\"budget_us\":{},\"gap_us\":{},\"idle_s\":{},\"idle_budget_us\":{},\
         \"pace\":{{\"budget_us\":{},\"gap_us\":{},\"flags\":{},\"submits\":{},\"busy_us\":{},\"idle_us\":{},\"max_us\":{}}}}}\n",
        cfg.budget_us,
        cfg.gap_us,
        cfg.idle_ms / 1000,
        cfg.idle_budget_us,
        u32_at(0),
        u32_at(4),
        u32_at(8),
        u64_at(16),
        u64_at(24),
        u64_at(32),
        u64_at(40),
    );
    let mut response = plain(StatusCode::OK, body);
    response.headers_mut().insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
    response
}

fn chat() -> Response<BoxedBody> {
    let body = Full::new(Bytes::from_static(CHAT_PAGE.as_bytes())).map_err(|never| match never {}).boxed();
    let mut response = Response::new(body);
    response.headers_mut().insert(CONTENT_TYPE, HeaderValue::from_static("text/html; charset=utf-8"));
    response
}

async fn forward(gov: Arc<Governor>, mut request: Request<Incoming>) -> Result<Response<BoxedBody>, Infallible> {
    if request.method() == Method::GET {
        match request.uri().path() {
            STATUS_PATH => return Ok(status(&gov)),
            CHAT_PATH => return Ok(chat()),
            _ => {}
        }
    }
    let target = request.uri().path_and_query().map_or("/", |t| t.as_str());
    let Ok(uri) = format!("{}{target}", gov.cfg.upstream).parse::<Uri>() else {
        return Ok(plain(StatusCode::BAD_REQUEST, "a3i-governor: bad request target\n".into()));
    };
    *request.uri_mut() = uri;
    *request.version_mut() = Version::HTTP_11;
    strip_hop_headers(request.headers_mut());
    request.headers_mut().remove(HOST);

    // Written again for every request: a llama-server started since the last one has a new
    // block, or has put its environment's values into this one.
    gov.ctl_set();
    match gov.client.request(request.map(BodyExt::boxed)).await {
        Ok(mut response) => {
            strip_hop_headers(response.headers_mut());
            Ok(response.map(BodyExt::boxed))
        }
        Err(e) => Ok(plain(StatusCode::BAD_GATEWAY, format!("a3i-governor: {}: {e}\n", gov.cfg.upstream))),
    }
}

async fn run(cfg: Config) -> Result<(), BoxError> {
    // What was in the block before; put back on the way out.
    let found = ctl_read(&cfg.ctl).map_err(|e| format!("{}: {e}", cfg.ctl.display()))?;
    let listener = TcpListener::bind(cfg.listen).await.map_err(|e| format!("{}: {e}", cfg.listen))?;
    let mut connector = HttpConnector::new();
    connector.set_nodelay(true);
    let gov = Arc::new(Governor {
        client: Client::builder(TokioExecutor::new()).build(connector),
        started: Instant::now(),
        user_idle: AtomicBool::new(false),
        idle_watching: AtomicBool::new(false),
        cfg,
    });
    let paced = pattern(gov.cfg.budget_us, gov.cfg.gap_us);
    ctl_write(&gov.cfg.ctl, &paced).map_err(|e| format!("{}: {e}", gov.cfg.ctl.display()))?;
    gov.log(format_args!("listening on {}, upstream {}, control {}", gov.cfg.listen, gov.cfg.upstream, gov.cfg.ctl.display()));
    if gov.cfg.idle_ms > 0 {
        match idle_connect(gov.cfg.idle_ms) {
            Ok((conn, queue)) => {
                gov.log(format_args!("after {} s without input: {}", gov.cfg.idle_ms / 1000, gov.idle_setting()));
                gov.idle_watching.store(true, Ordering::Relaxed);
                let gov = gov.clone();
                tokio::spawn(async move {
                    let Err(e) = idle_watch(gov.clone(), conn, queue).await;
                    gov.idle_watching.store(false, Ordering::Relaxed);
                    gov.user_idle.store(false, Ordering::Relaxed);
                    gov.ctl_set();
                    gov.log(format_args!("compositor lost, the budget stays {} us: {e}", gov.cfg.budget_us));
                });
            }
            Err(e) => gov.log(format_args!("no idle detection, the budget stays {} us: {e}", gov.cfg.budget_us)),
        }
    }

    let mut terminate = signal(SignalKind::terminate())?;
    loop {
        tokio::select! {
            accepted = listener.accept() => match accepted {
                Ok((stream, _)) => {
                    let _ = stream.set_nodelay(true);
                    let gov = gov.clone();
                    tokio::spawn(async move {
                        let service = service_fn(|request| forward(gov.clone(), request));
                        // A client that goes away in the middle of a response ends up here; that is its right.
                        let _ = http1::Builder::new().serve_connection(TokioIo::new(stream), service).await;
                    });
                }
                Err(e) => {
                    gov.log(format_args!("accept: {e}"));
                    tokio::time::sleep(Duration::from_millis(100)).await;
                }
            },
            _ = tokio::signal::ctrl_c() => break,
            _ = terminate.recv() => break,
        }
    }
    ctl_write(&gov.cfg.ctl, &found)?;
    Ok(())
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> ExitCode {
    let cfg = match Config::from_args() {
        Ok(cfg) => cfg,
        Err(e) => {
            eprint!("a3i-governor: {e}\n\n{USAGE}");
            return ExitCode::from(2);
        }
    };
    match run(cfg).await {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("a3i-governor: {e}");
            ExitCode::FAILURE
        }
    }
}
