//! a3i governor: an HTTP front for llama-server that switches the paced ggml-vulkan backend
//! (`../patch`) by phase. Prompt processing runs paced, so the desktop keeps its frame rate.
//! Token generation runs unpaced: with compute preemption on in the kernel it does not disturb
//! the desktop, and pacing costs it 15–35%.
//!
//! The phase comes from the server's `/slots`: a slot that is processing and has not decoded a
//! token yet is still in its prompt. The proxy adds what polling cannot give in time: pacing goes
//! on before a request is forwarded and whenever one ends, so no prompt starts unpaced.

use std::convert::Infallible;
use std::error::Error;
use std::fs::OpenOptions;
use std::io;
use std::net::SocketAddr;
use std::os::unix::fs::{FileExt, OpenOptionsExt};
use std::path::PathBuf;
use std::pin::Pin;
use std::process::ExitCode;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll};
use std::time::{Duration, Instant};

use http_body_util::combinators::BoxBody;
use http_body_util::{BodyExt, Empty, Full};
use hyper::body::{Body, Bytes, Frame, Incoming, SizeHint};
use hyper::header::{AUTHORIZATION, CONNECTION, CONTENT_TYPE, HOST, HeaderMap, UPGRADE};
use hyper::server::conn::http1;
use hyper::service::service_fn;
use hyper::{Method, Request, Response, StatusCode, Uri, Version};
use hyper_util::client::legacy::Client;
use hyper_util::client::legacy::connect::HttpConnector;
use hyper_util::rt::{TokioExecutor, TokioIo};
use tokio::net::TcpListener;
use tokio::signal::unix::{SignalKind, signal};
use tokio::sync::Notify;

const USAGE: &str = "\
a3i-governor --ctl FILE [options]

  --ctl FILE        control block shared with llama-server (its GGML_VK_PACE_CTL)
  --listen ADDR     address clients connect to            [127.0.0.1:8088]
  --upstream URL    llama-server                          [http://127.0.0.1:8080]
  --budget-us N     paced submission budget while a prompt is processed  [3000]
  --gap-us N        idle time after each paced submission                [0]
  --poll-ms N       /slots poll interval while a prompt is processed     [25]
  --api-key KEY     llama-server API key, for /slots
  -v                log every pacing switch
";

/// `sizeof(vk_pace_control)` in ggml-vulkan-types.h. The governor writes the first three fields:
/// budget_us, gap_us and flags, each a native-endian u32.
const CTL_SIZE: u64 = 176;
const PATTERN_LEN: usize = 12;
type Pattern = [u8; PATTERN_LEN];
const UNPACED: Pattern = [0; PATTERN_LEN];

/// A poll that has not answered by then counts as failed. Polls were seen to take 2.3 s.
const POLL_TIMEOUT: Duration = Duration::from_secs(30);

type BoxedBody = BoxBody<Bytes, hyper::Error>;
type BoxError = Box<dyn Error + Send + Sync>;

struct Config {
    ctl: PathBuf,
    listen: SocketAddr,
    upstream: String,
    paced: Pattern,
    poll: Duration,
    api_key: Option<String>,
    verbose: bool,
}

impl Config {
    fn from_args() -> Result<Self, String> {
        let mut ctl = None;
        let mut listen = "127.0.0.1:8088".to_string();
        let mut upstream = "http://127.0.0.1:8080".to_string();
        let (mut budget_us, mut gap_us, mut poll_ms) = (3000u32, 0u32, 25u64);
        let mut api_key = None;
        let mut verbose = false;

        let mut args = std::env::args().skip(1);
        while let Some(arg) = args.next() {
            let mut value = || args.next().ok_or(format!("{arg} needs a value"));
            let number = |v: String| v.parse::<u64>().map_err(|_| format!("{arg}: not a number: {v}"));
            match arg.as_str() {
                "--ctl" => ctl = Some(PathBuf::from(value()?)),
                "--listen" => listen = value()?,
                "--upstream" => upstream = value()?,
                "--budget-us" => budget_us = number(value()?)?.try_into().map_err(|_| "--budget-us: too large")?,
                "--gap-us" => gap_us = number(value()?)?.try_into().map_err(|_| "--gap-us: too large")?,
                "--poll-ms" => poll_ms = number(value()?)?,
                "--api-key" => api_key = Some(value()?),
                "-v" => verbose = true,
                _ => return Err(format!("unknown argument {arg}")),
            }
        }
        if budget_us == 0 || poll_ms == 0 {
            return Err("--budget-us and --poll-ms must be above 0".into());
        }
        let upstream = upstream.trim_end_matches('/').to_string();
        if !upstream.starts_with("http://") || upstream.parse::<Uri>().is_err() {
            return Err(format!("--upstream must be an http:// URL, got {upstream}"));
        }
        let mut paced = UNPACED;
        paced[..4].copy_from_slice(&budget_us.to_ne_bytes());
        paced[4..8].copy_from_slice(&gap_us.to_ne_bytes());
        Ok(Self {
            ctl: ctl.ok_or("--ctl is required")?,
            listen: listen.parse().map_err(|_| format!("--listen: not an address: {listen}"))?,
            upstream,
            paced,
            poll: Duration::from_millis(poll_ms),
            api_key,
            verbose,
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
    let mut pattern = UNPACED;
    ctl_file(path)?.read_exact_at(&mut pattern, 0)?;
    Ok(pattern)
}

fn ctl_write(path: &PathBuf, pattern: &Pattern) -> io::Result<()> {
    ctl_file(path)?.write_all_at(pattern, 0)
}

struct State {
    /// POST requests forwarded and not answered to the end yet.
    in_flight: usize,
    /// Bumped whenever `in_flight` changes; a `/slots` answer from before the change is dropped.
    epoch: u64,
    paced: bool,
    /// Why the last `/slots` poll failed, so that a failure is logged once and not per poll.
    poll_error: Option<String>,
}

struct Slots {
    total: usize,
    processing: usize,
    in_prompt: usize,
}

struct Governor {
    cfg: Config,
    client: Client<HttpConnector, BoxedBody>,
    state: Mutex<State>,
    wake: Notify,
    started: Instant,
}

impl Governor {
    fn log(&self, message: impl std::fmt::Display) {
        eprintln!("[{:9.3}] {message}", self.started.elapsed().as_secs_f64());
    }

    /// `force` rewrites the block even when the governor's own state says nothing changed: a
    /// llama-server started in between has written its environment's values into it.
    fn set_paced(&self, state: &mut State, paced: bool, force: bool) {
        if state.paced == paced && !force {
            return;
        }
        let pattern = if paced { &self.cfg.paced } else { &UNPACED };
        if let Err(e) = ctl_write(&self.cfg.ctl, pattern) {
            self.log(format_args!("cannot write {}: {e}", self.cfg.ctl.display()));
        }
        if state.paced != paced && self.cfg.verbose {
            self.log(format_args!("pacing {} ({} in flight)", if paced { "on" } else { "off" }, state.in_flight));
        }
        state.paced = paced;
    }

    /// A request begins or ends. Either way a prompt may be about to start, so pacing goes on now
    /// and the poller decides when it can come off.
    fn request_edge(&self, begins: bool) {
        let mut state = self.state.lock().unwrap();
        if begins {
            state.in_flight += 1;
        } else {
            state.in_flight -= 1;
        }
        state.epoch += 1;
        self.set_paced(&mut state, true, true);
        drop(state);
        self.wake.notify_one();
    }

    async fn slots(&self) -> Result<Slots, BoxError> {
        let mut request = Request::get(format!("{}/slots", self.cfg.upstream));
        if let Some(key) = &self.cfg.api_key {
            request = request.header(AUTHORIZATION, format!("Bearer {key}"));
        }
        let empty = Empty::<Bytes>::new().map_err(|never| match never {}).boxed();
        let response = self.client.request(request.body(empty)?).await?;
        let status = response.status();
        let body = response.into_body().collect().await?.to_bytes();
        if !status.is_success() {
            return Err(format!("GET /slots answered {status}").into());
        }
        let json: serde_json::Value = serde_json::from_slice(&body)?;
        let list = json.as_array().ok_or("GET /slots did not answer with a list")?;
        let mut slots = Slots { total: list.len(), processing: 0, in_prompt: 0 };
        for slot in list {
            if slot["is_processing"].as_bool() == Some(true) {
                slots.processing += 1;
                if slot["next_token"][0]["n_decoded"].as_u64().unwrap_or(0) == 0 {
                    slots.in_prompt += 1;
                }
            }
        }
        Ok(slots)
    }

    /// Runs while requests are in flight. Pacing stays on while a slot is in its prompt, or while
    /// a forwarded request has not reached a slot it could have. If `/slots` cannot be read,
    /// pacing stays on: generation is slower, the desktop is safe.
    async fn poll_slots(&self) {
        loop {
            let (epoch, in_flight) = {
                let state = self.state.lock().unwrap();
                (state.epoch, state.in_flight)
            };
            if in_flight == 0 {
                self.wake.notified().await;
                continue;
            }
            let answer = match tokio::time::timeout(POLL_TIMEOUT, self.slots()).await {
                Ok(answer) => answer,
                Err(_) => Err("GET /slots timed out".into()),
            };
            let delay = match answer {
                Ok(slots) => {
                    let mut state = self.state.lock().unwrap();
                    if state.poll_error.take().is_some() {
                        self.log("/slots answers again");
                    }
                    if state.epoch != epoch {
                        continue;
                    }
                    let paced = slots.in_prompt > 0 || slots.processing < state.in_flight.min(slots.total);
                    self.set_paced(&mut state, paced, false);
                    if paced { self.cfg.poll } else { self.cfg.poll * 10 }
                }
                Err(e) => {
                    let error = e.to_string();
                    let mut state = self.state.lock().unwrap();
                    if state.poll_error.as_deref() != Some(error.as_str()) {
                        self.log(format_args!("{error}; pacing stays on while requests run"));
                        state.poll_error = Some(error);
                    }
                    self.set_paced(&mut state, true, false);
                    self.cfg.poll * 10
                }
            };
            tokio::select! {
                _ = tokio::time::sleep(delay) => {}
                _ = self.wake.notified() => {}
            }
        }
    }
}

/// Held by a forwarded request until its response body has been read to the end or dropped.
struct InFlight(Arc<Governor>);

impl Drop for InFlight {
    fn drop(&mut self) {
        self.0.request_edge(false);
    }
}

struct Tracked {
    body: Incoming,
    in_flight: Option<InFlight>,
}

impl Body for Tracked {
    type Data = Bytes;
    type Error = hyper::Error;

    fn poll_frame(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Option<Result<Frame<Bytes>, hyper::Error>>> {
        let frame = Pin::new(&mut self.body).poll_frame(cx);
        if matches!(frame, Poll::Ready(None | Some(Err(_)))) {
            self.in_flight = None;
        }
        frame
    }

    fn is_end_stream(&self) -> bool {
        self.body.is_end_stream()
    }

    fn size_hint(&self) -> SizeHint {
        self.body.size_hint()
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

async fn forward(gov: Arc<Governor>, mut request: Request<Incoming>) -> Result<Response<BoxedBody>, Infallible> {
    let target = request.uri().path_and_query().map_or("/", |t| t.as_str());
    let Ok(uri) = format!("{}{target}", gov.cfg.upstream).parse::<Uri>() else {
        return Ok(plain(StatusCode::BAD_REQUEST, "a3i-governor: bad request target\n".into()));
    };
    *request.uri_mut() = uri;
    *request.version_mut() = Version::HTTP_11;
    strip_hop_headers(request.headers_mut());
    request.headers_mut().remove(HOST);

    // Every POST counts: completions, chat, embeddings and the rest all take a slot. One that does
    // not (tokenize) only keeps pacing on for the few milliseconds it lasts.
    let in_flight = (request.method() == Method::POST).then(|| {
        gov.request_edge(true);
        InFlight(gov.clone())
    });
    match gov.client.request(request.map(BodyExt::boxed)).await {
        Ok(mut response) => {
            strip_hop_headers(response.headers_mut());
            Ok(response.map(|body| Tracked { body, in_flight }.boxed()))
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
        state: Mutex::new(State { in_flight: 0, epoch: 0, paced: true, poll_error: None }),
        wake: Notify::new(),
        started: Instant::now(),
        cfg,
    });
    ctl_write(&gov.cfg.ctl, &gov.cfg.paced).map_err(|e| format!("{}: {e}", gov.cfg.ctl.display()))?;
    gov.log(format_args!("listening on {}, upstream {}, control {}", gov.cfg.listen, gov.cfg.upstream, gov.cfg.ctl.display()));

    tokio::spawn({
        let gov = gov.clone();
        async move { gov.poll_slots().await }
    });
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
