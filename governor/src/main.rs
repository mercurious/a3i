//! a3i governor: an HTTP front for llama-server that sets the paced ggml-vulkan backend
//! (`../patch`) for a desktop in use. Prompt processing runs paced, so the desktop keeps its
//! frame rate. Token generation runs unpaced: with compute preemption on in the kernel it does
//! not disturb the desktop, and pacing costs it 15–35%.
//!
//! The backend tells the two apart itself. The governor writes a budget with
//! `VK_PACE_HEAVY_GRAPHS` into the control block, and the backend then paces the graphs that
//! have a heavy node, which are the prompt batches, and leaves the others alone.

use std::convert::Infallible;
use std::error::Error;
use std::fs::OpenOptions;
use std::io;
use std::net::SocketAddr;
use std::os::unix::fs::{FileExt, OpenOptionsExt};
use std::path::PathBuf;
use std::process::ExitCode;
use std::sync::Arc;
use std::time::{Duration, Instant};

use http_body_util::combinators::BoxBody;
use http_body_util::{BodyExt, Full};
use hyper::body::{Bytes, Incoming};
use hyper::header::{CONNECTION, CONTENT_TYPE, HOST, HeaderMap, UPGRADE};
use hyper::server::conn::http1;
use hyper::service::service_fn;
use hyper::{Request, Response, StatusCode, Uri, Version};
use hyper_util::client::legacy::Client;
use hyper_util::client::legacy::connect::HttpConnector;
use hyper_util::rt::{TokioExecutor, TokioIo};
use tokio::net::TcpListener;
use tokio::signal::unix::{SignalKind, signal};

const USAGE: &str = "\
a3i-governor --ctl FILE [options]

  --ctl FILE        control block shared with llama-server (its GGML_VK_PACE_CTL)
  --listen ADDR     address clients connect to            [127.0.0.1:8088]
  --upstream URL    llama-server                          [http://127.0.0.1:8080]
  --budget-us N     budget of a paced submission          [3000]
  --gap-us N        idle time after each paced submission [0]
";

/// `sizeof(vk_pace_control)` in ggml-vulkan-types.h. The governor writes the first three fields:
/// budget_us, gap_us and flags, each a native-endian u32.
const CTL_SIZE: u64 = 176;
const PATTERN_LEN: usize = 12;
type Pattern = [u8; PATTERN_LEN];

/// `VK_PACE_HEAVY_GRAPHS` in ggml-vulkan-types.h: a graph without a heavy node is not paced.
const HEAVY_GRAPHS: u32 = 2;

type BoxedBody = BoxBody<Bytes, hyper::Error>;
type BoxError = Box<dyn Error + Send + Sync>;

struct Config {
    ctl: PathBuf,
    listen: SocketAddr,
    upstream: String,
    pattern: Pattern,
}

impl Config {
    fn from_args() -> Result<Self, String> {
        let mut ctl = None;
        let mut listen = "127.0.0.1:8088".to_string();
        let mut upstream = "http://127.0.0.1:8080".to_string();
        let (mut budget_us, mut gap_us) = (3000u32, 0u32);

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
                _ => return Err(format!("unknown argument {arg}")),
            }
        }
        if budget_us == 0 {
            return Err("--budget-us must be above 0".into());
        }
        let upstream = upstream.trim_end_matches('/').to_string();
        if !upstream.starts_with("http://") || upstream.parse::<Uri>().is_err() {
            return Err(format!("--upstream must be an http:// URL, got {upstream}"));
        }
        let mut pattern = [0; PATTERN_LEN];
        pattern[..4].copy_from_slice(&budget_us.to_ne_bytes());
        pattern[4..8].copy_from_slice(&gap_us.to_ne_bytes());
        pattern[8..].copy_from_slice(&HEAVY_GRAPHS.to_ne_bytes());
        Ok(Self {
            ctl: ctl.ok_or("--ctl is required")?,
            listen: listen.parse().map_err(|_| format!("--listen: not an address: {listen}"))?,
            upstream,
            pattern,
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
}

impl Governor {
    fn log(&self, message: impl std::fmt::Display) {
        eprintln!("[{:9.3}] {message}", self.started.elapsed().as_secs_f64());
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

    // Written again for every request: a llama-server started since the last one has a new
    // block, or has put its environment's values into this one.
    if let Err(e) = ctl_write(&gov.cfg.ctl, &gov.cfg.pattern) {
        gov.log(format_args!("cannot write {}: {e}", gov.cfg.ctl.display()));
    }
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
        cfg,
    });
    ctl_write(&gov.cfg.ctl, &gov.cfg.pattern).map_err(|e| format!("{}: {e}", gov.cfg.ctl.display()))?;
    gov.log(format_args!("listening on {}, upstream {}, control {}", gov.cfg.listen, gov.cfg.upstream, gov.cfg.ctl.display()));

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
