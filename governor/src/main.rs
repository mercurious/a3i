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
//! `GET /a3i/status` reports the desktop state, the budgets, and the control block with the
//! backend's counters and histogram, for the panel widget (`../plasmoid`) and the dashboard.
//! `GET /a3i/chat` is a one-page chat client for the models behind it (`chat.html`, built into
//! the binary). `GET /a3i/requests` lists the completions passed back lately with the server's
//! `timings`, read from each answer on its way through (`Watched`), for the dashboard,
//! `GET /a3i/dashboard` (`dashboard.html`, built in too; `../DOSSIER.md` §12.7). `GET /a3i/live`
//! gives it the prompt and the answer of the completion in flight, held in memory only, unless
//! `--no-texts`.
//! The server can send counts and times for a tagged HTTP request to `A3I_EVENTS`, a private
//! nonblocking datagram socket. These are observations, never commands to the Vulkan pacer.
//!
//! With `--slot-cache-gb` the governor keeps what a model's slot held on disk when the model goes:
//! before a request that loads another model, before `/models/unload`, and when it stops. A
//! request for a model that comes back first restores its slot, so a conversation that returns
//! reads only what is new (`../DOSSIER.md` §4.33, §12.1). The server reuses what the restored
//! slot shares with the new prompt and nothing else, as it does for a slot that never left.

use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};
use std::collections::hash_map::RandomState;
use std::convert::Infallible;
use std::error::Error;
use std::fs::{DirBuilder, File, OpenOptions};
use std::hash::{BuildHasher, Hash, Hasher};
use std::io;
use std::net::SocketAddr;
use std::os::fd::AsFd;
use std::os::unix::fs::{DirBuilderExt, FileExt, FileTypeExt, MetadataExt, OpenOptionsExt, PermissionsExt};
use std::os::unix::net::UnixDatagram;
use std::path::{Path, PathBuf};
use std::pin::Pin;
use std::process::ExitCode;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex, PoisonError};
use std::task::{Context, Poll};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use http_body_util::combinators::BoxBody;
use http_body_util::{BodyExt, Full};
use hyper::body::{Body, Bytes, Frame, Incoming, SizeHint};
use hyper::header::{CONNECTION, CONTENT_TYPE, HOST, HeaderMap, HeaderValue, UPGRADE};
use hyper::server::conn::http1;
use hyper::service::service_fn;
use hyper::{Method, Request, Response, StatusCode, Uri, Version};
use hyper_util::client::legacy::Client;
use hyper_util::client::legacy::connect::HttpConnector;
use hyper_util::rt::{TokioExecutor, TokioIo};
use serde_json::{Value, json};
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
  --budget-us N         budget of a paced submission                [8000]
  --gap-us N            idle time after each paced submission       [0]
  --idle-s N            seconds without input until the desktop counts as idle; 0: never [10]
  --idle-budget-us N    budget while it is idle; 0: pacing off      [16000]
  --slot-dir DIR        llama-server's --slot-save-path
  --slot-cache-gb N     GiB of saved slots kept in --slot-dir; 0: none are saved [0]
                        (POST /a3i/slots/limit {\"gb\": N} changes it while running)
  --no-texts            keep no prompt or answer for the dashboard (GET /a3i/live)
  --power-supply-dir D  where background work reads mains and charge  [/sys/class/power_supply]
  --power-profile-file F  the power profile in force                  [/etc/tuned/active_profile]
";

/// `sizeof(vk_pace_control)` in ggml-vulkan-types.h. The governor writes the first three fields:
/// budget_us, gap_us and flags, each a native-endian u32.
const CTL_SIZE: u64 = 176;
const PATTERN_LEN: usize = 12;
type Pattern = [u8; PATTERN_LEN];

/// The fields ahead of `hist`: the pattern, `light_graphs`, and the backend's four counters
/// (submits, busy_us, idle_us, max_us). `hist` follows: 16 u64 to the end of the block.
const CTL_HEAD: usize = 48;
const CTL_HIST: usize = 16;

/// Answered by the governor itself; every other path goes upstream.
const STATUS_PATH: &str = "/a3i/status";
const CHAT_PATH: &str = "/a3i/chat";
const DASHBOARD_PATH: &str = "/a3i/dashboard";
/// `?since=<id>`: the completions after that one.
const REQUESTS_PATH: &str = "/a3i/requests";
/// `?id=<id>&offset=<n>`: the completion in flight, its answer from that byte on.
const LIVE_PATH: &str = "/a3i/live";
/// The GPU's clock, power and temperature over the last moments, from the asahi driver's
/// `gpu_stats`; 404 on a kernel without it.
const GPU_PATH: &str = "/a3i/gpu";
/// The least time between two readings of `gpu_stats` that `/a3i/gpu` summarises. Clients share
/// the readings: one that asks sooner gets the summary of the span before.
const GPU_WINDOW: Duration = Duration::from_millis(500);
/// While a completion is in flight `gpu_stats` is read this often, for the `gpu` of its record
/// in `/a3i/requests`: the prompt's and the answer's share of the clocks, and their power.
const GPU_SAMPLE: Duration = Duration::from_millis(250);
/// How many of those readings are kept: ten minutes.
const GPU_SAMPLES_KEPT: usize = 2400;
/// A phase whose start or end has no reading this near gets no `gpu`.
const GPU_SAMPLE_NEAR: Duration = Duration::from_secs(1);
/// The most of a prompt `/a3i/live` sends; the length is sent whole.
const LIVE_PROMPT_MAX: usize = 200_000;
/// How many completions `/a3i/requests` keeps.
const REQUESTS_KEPT: usize = 500;
const TRACE_HEADER: &str = "x-a3i-request";
const EVENTS_KEPT: usize = 64;
/// The longest line of an answer read for its `timings`: a whole answer that is not streamed is
/// one line. A longer one is passed on unread.
const WATCH_LINE_MAX: usize = 16 << 20;
/// `DELETE` empties the slot cache; `POST …/save` saves the slots of the loaded models now, which
/// a3i-llama.service asks for before it stops; `POST …/limit` sets the limit, 0 turning it off.
const SLOTS_PATH: &str = "/a3i/slots";
const SLOTS_SAVE_PATH: &str = "/a3i/slots/save";
const SLOTS_LIMIT_PATH: &str = "/a3i/slots/limit";
/// `POST` lets the memory jobs held for power run now (`Power`).
const MEMORY_RUN_PATH: &str = "/a3i/memory/run";
/// The most `--slot-cache-gb` and the limit endpoint take.
const SLOTS_MAX_GB: u64 = 9999;
const SLOT_NOTICE: &[u8] = b"Private a3i conversation state, NOT downloadable model weights.
.slot and .part files may contain recoverable conversation text. Keep them private.
Deleting saved state can force an expensive prompt rebuild. a3i can recreate this
directory, not deleted conversations. Keep the original chat history separately.
Inspect GET /a3i/status (slot_cache) and /a3i/requests on your local governor.
Use the a3i widget to limit or disable saves. DELETE /a3i/slots clears saved state.
";
/// How long a stop waits for the slots to be saved. The server saves a slot only once the task on
/// it ends, which on a cold hybrid prompt takes minutes; systemd aborts a stop after 45 s, and an
/// aborted governor neither puts the control file back nor ends cleanly.
const STOP_SAVE: Duration = Duration::from_secs(30);

/// The chat page. It talks to the API on its own origin, so it needs no CORS and no address.
const CHAT_PAGE: &str = include_str!("chat.html");
/// The dashboard, on the same origin as the chat page. `lab/console.py` serves the same file with a
/// lab run's readings.
const DASHBOARD_PAGE: &str = include_str!("dashboard.html");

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
    /// The slot cache's directory, given with `--slot-dir`, and its limit in GiB, 0 when it is off.
    slots: Option<(PathBuf, u64)>,
    /// The completion in flight is kept for `/a3i/live`; `--no-texts` turns it off.
    texts: bool,
    power_supplies: PathBuf,
    power_profile: PathBuf,
}

impl Config {
    fn from_args() -> Result<Self, String> {
        let mut ctl = None;
        let mut listen = "127.0.0.1:8088".to_string();
        let mut upstream = "http://127.0.0.1:8080".to_string();
        let (mut budget_us, mut gap_us, mut idle_s, mut idle_budget_us) = (8000u32, 0u32, 10u32, 16000u32);
        let (mut slot_dir, mut slot_cache_gb) = (None, 0u32);
        let mut texts = true;
        let mut power_supplies = PathBuf::from("/sys/class/power_supply");
        let mut power_profile = PathBuf::from("/etc/tuned/active_profile");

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
                "--slot-dir" => slot_dir = Some(PathBuf::from(value()?)),
                "--slot-cache-gb" => slot_cache_gb = number(value()?)?,
                "--no-texts" => texts = false,
                "--power-supply-dir" => power_supplies = PathBuf::from(value()?),
                "--power-profile-file" => power_profile = PathBuf::from(value()?),
                _ => return Err(format!("unknown argument {arg}")),
            }
        }
        let slots = match (slot_dir, u64::from(slot_cache_gb)) {
            (_, gb) if gb > SLOTS_MAX_GB => return Err(format!("--slot-cache-gb: at most {SLOTS_MAX_GB}")),
            (None, 0) => None,
            (None, _) => return Err("--slot-cache-gb needs --slot-dir".into()),
            (Some(dir), _) if dir.as_os_str().is_empty() => return Err("--slot-dir needs a directory".into()),
            (Some(dir), gb) => Some((dir, gb)),
        };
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
            slots,
            texts,
            power_supplies,
            power_profile,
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

const CALIBRATED_BUDGET_US: u32 = 3000;

/// The governor gets a profile digest, not authority to change the budget on its own. The
/// router's preset generator checks the evidence, machine and weights on each router start.
struct Calibration {
    preset: PathBuf,
    profile_sha256: String,
    prefix: String,
}

impl Calibration {
    fn new(ctl: &Path, profile_sha256: String) -> Option<Self> {
        if profile_sha256.len() != 64 || !profile_sha256.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
            return None;
        }
        Some(Self {
            preset: ctl.with_file_name("a3i-models.ini"),
            prefix: format!("; a3i-calibration {profile_sha256} budget_us={CALIBRATED_BUDGET_US} "),
            profile_sha256,
        })
    }

    /// Reopen even if the last check succeeded: the router can restart without the governor.
    /// Read only enough for the longest valid first line, including its required newline.
    fn model(&self) -> Option<&'static str> {
        if !self.preset.symlink_metadata().ok()?.is_file() {
            return None;
        }
        let mut head = [0; 128];
        let n = File::open(&self.preset).ok()?.read_at(&mut head, 0).ok()?;
        let end = head[..n].iter().position(|&b| b == b'\n')?;
        let model = str::from_utf8(&head[..end]).ok()?.strip_prefix(&self.prefix)?;
        // Public text router IDs from lab/lab_config.py PARITY_FILES, never aliases.
        ["gemma-4-E4B_q4_0-it", "Inkling-2-Mini-GGUF", "Qwen4-35B-A3B-GGUF"].into_iter().find(|&id| id == model)
    }

    fn matches(&self, requests: &Requests) -> bool {
        !requests.active.is_empty() && self.model().is_some_and(|model| {
            requests.active.values().all(|flight| flight.row["model"] == model)
        })
    }
}

struct Governor {
    cfg: Config,
    calibration: Option<Calibration>,
    /// Pending response bodies can be dropped by Tokio after run has restored the old block.
    stopped: AtomicBool,
    client: Client<HttpConnector, BoxedBody>,
    started: Instant,
    /// The compositor has reported no input for `--idle-s`, and none since.
    user_idle: AtomicBool,
    /// The compositor connection for idle notifications is up.
    idle_watching: AtomicBool,
    slots: Option<SlotCache>,
    admission: Mutex<Admission>,
    power: Mutex<Power>,
    /// A std mutex: held for a push or a copy, never across an await, and taken where an answer's
    /// body is dropped, which is not async.
    requests: Mutex<Requests>,
    /// A new epoch after restart, also the base for server correlation IDs.
    instance: u64,
    events: Option<AsyncFd<UnixDatagram>>,
    /// The same kind of mutex, taken for each piece of an answer while texts are kept.
    live: Mutex<Live>,
    gpu: Option<Gpu>,
}

/// The asahi driver's `gpu_stats` file (`/sys/class/drm/card*/device/gpu_stats`, in the owner's
/// kernel since 7.3.4-dpalt7; DOSSIER.md 4.121): `key value` lines of what the GPU's firmware
/// reports, with running totals of the time in each performance state. Read only when
/// `/a3i/gpu` is asked for, and while a completion is in flight.
struct Gpu {
    path: PathBuf,
    /// MHz of each performance state, by the devicetree; state 0 is powered off.
    mhz: Vec<f64>,
    /// The same kind of mutex.
    window: Mutex<GpuWindow>,
    /// The readings taken while completions were in flight, oldest first. The same kind of mutex.
    samples: Mutex<VecDeque<(Instant, GpuReading)>>,
    /// The task that takes them is running.
    sampling: AtomicBool,
}

#[derive(Default)]
struct GpuWindow {
    /// The last reading and when it was taken.
    last: Option<(Instant, GpuReading)>,
    summary: Value,
}

/// What a summary needs of one reading of `gpu_stats`.
struct GpuReading {
    /// `time_in_state_<n>_ns` by state.
    ns: Vec<u64>,
    messages: u64,
    power_mw: u64,
    temp_mc: u64,
}

impl Gpu {
    fn find() -> Option<Self> {
        let path = std::fs::read_dir("/sys/class/drm").ok()?.flatten()
            .filter(|entry| entry.file_name().to_string_lossy().starts_with("card"))
            .map(|entry| entry.path().join("device/gpu_stats"))
            .find(|path| path.exists())?;
        let mut opps: Vec<PathBuf> = std::fs::read_dir("/sys/firmware/devicetree/base/opp-table-gpu").ok()?.flatten()
            .map(|entry| entry.path().join("opp-hz"))
            .filter(|hz| hz.exists())
            .collect();
        opps.sort();
        let mhz = opps.iter().map(|hz| {
            let bytes = std::fs::read(hz).ok()?;
            Some(u64::from_be_bytes(bytes.try_into().ok()?) as f64 / 1e6)
        }).collect::<Option<Vec<f64>>>()?;
        Some(Self { path, mhz, window: Mutex::new(GpuWindow::default()), samples: Mutex::new(VecDeque::new()),
                    sampling: AtomicBool::new(false) })
    }

    fn read(&self) -> io::Result<GpuReading> {
        let values: HashMap<String, u64> = std::fs::read_to_string(&self.path)?.lines().filter_map(|line| {
            let (key, value) = line.split_once(' ')?;
            Some((key.to_owned(), value.parse().ok()?))
        }).collect();
        let value = |key: &str| values.get(key).copied().unwrap_or(0);
        Ok(GpuReading {
            ns: (0..self.mhz.len()).map(|state| value(&format!("time_in_state_{state}_ns"))).collect(),
            messages: value("messages"),
            power_mw: value("power_mw"),
            temp_mc: value("temp_mc"),
        })
    }

    /// What the GPU did over readings in order of time: the share of the time it was off, its
    /// mean clock while on and the share at each clock, from the totals of the first and the
    /// last; its power, the mean of the firmware's filtered value at each reading after the
    /// first, and its hottest die sensor at the last. The firmware says nothing while the GPU
    /// is off: a step without a message counts as 0 W, a span without one as off.
    fn between<'a>(&self, readings: impl IntoIterator<Item = &'a GpuReading>) -> Option<Value> {
        let readings: Vec<&GpuReading> = readings.into_iter().collect();
        let (first, last) = (readings.first()?, readings.last()?);
        if readings.len() < 2 {
            return None;
        }
        let round = |x: f64, unit: f64| (x * unit).round() / unit;
        let ns: Vec<f64> = last.ns.iter().zip(&first.ns).map(|(now, before)| now.saturating_sub(*before) as f64).collect();
        let total: f64 = ns.iter().sum();
        let on = total - ns[0];
        let watts: f64 = readings.windows(2)
            .map(|step| if step[1].messages != step[0].messages { step[1].power_mw as f64 / 1e3 } else { 0.0 })
            .sum::<f64>() / (readings.len() - 1) as f64;
        let mut summary = json!({"seconds": round(total / 1e9, 100.0), "die_c": round(last.temp_mc as f64 / 1e3, 10.0),
                                 "off": if total > 0.0 { round(ns[0] / total, 1e4) } else { 1.0 },
                                 "gpu_w": round(watts, 100.0), "mhz": null, "mhz_share": null});
        if on > 0.0 {
            summary["mhz"] = json!(round(self.mhz.iter().zip(&ns).map(|(mhz, ns)| mhz * ns).sum::<f64>() / on, 10.0));
            summary["mhz_share"] = self.mhz.iter().zip(&ns).skip(1)
                .map(|(mhz, ns)| (format!("{mhz}"), json!(round(ns / total, 1e4)))).collect();
        }
        Some(summary)
    }

    /// The summary of the span between the last two readings, with a new reading first if the
    /// last is `GPU_WINDOW` old.
    fn summary(&self) -> io::Result<Value> {
        let mut window = self.window.lock().unwrap_or_else(PoisonError::into_inner);
        if window.last.as_ref().is_some_and(|(at, _)| at.elapsed() < GPU_WINDOW) {
            return Ok(window.summary.clone());
        }
        let now = self.read()?;
        let mut summary = window.last.as_ref().and_then(|(_, before)| self.between([before, &now])).unwrap_or_else(|| {
            json!({"die_c": (now.temp_mc as f64 / 100.0).round() / 10.0,
                   "seconds": null, "off": null, "mhz": null, "gpu_w": null, "mhz_share": null})
        });
        summary["top_mhz"] = json!(self.mhz.last());
        window.last = Some((Instant::now(), now));
        window.summary = summary.clone();
        Ok(summary)
    }

    /// A reading for the completions in flight. One that fails is left out.
    fn sample(&self) {
        if let Ok(reading) = self.read() {
            let mut samples = self.samples.lock().unwrap_or_else(PoisonError::into_inner);
            samples.push_back((Instant::now(), reading));
            if samples.len() > GPU_SAMPLES_KEPT {
                samples.pop_front();
            }
        }
    }

    /// A completion begins: a reading now, and one every `GPU_SAMPLE` until none is in flight.
    fn watch(gov: &Arc<Governor>) {
        let Some(gpu) = &gov.gpu else { return };
        gpu.sample();
        if gpu.sampling.swap(true, Ordering::Relaxed) {
            return;
        }
        let gov = gov.clone();
        tokio::spawn(async move {
            let Some(gpu) = &gov.gpu else { return };
            loop {
                tokio::time::sleep(GPU_SAMPLE).await;
                // No await from here to the store: on this one thread no completion begins between.
                if gov.requests.lock().unwrap_or_else(PoisonError::into_inner).active.is_empty() {
                    break;
                }
                gpu.sample();
            }
            gpu.sampling.store(false, Ordering::Relaxed);
        });
    }

    /// A completion that ended now, by the server's `timings`: the GPU while its prompt was read
    /// and while its answer was written, each between the readings nearest the phase's ends.
    fn phases(&self, timings: &Value) -> Option<Value> {
        let end = Instant::now();
        let ms = |key: &str| Duration::try_from_secs_f64(timings[key].as_f64()? / 1e3).ok();
        let split = end.checked_sub(ms("predicted_ms")?)?;
        let start = split.checked_sub(ms("prompt_ms")?)?;
        let samples = self.samples.lock().unwrap_or_else(PoisonError::into_inner);
        let nearest = |at: Instant| {
            let apart = |t: Instant| if t > at { t - at } else { at - t };
            let (i, (t, _)) = samples.iter().enumerate().min_by_key(|(_, (t, _))| apart(*t))?;
            (apart(*t) <= GPU_SAMPLE_NEAR).then_some(i)
        };
        let phase = |from: Instant, to: Instant| {
            let (a, b) = (nearest(from)?, nearest(to)?);
            (a < b).then(|| self.between(samples.range(a..=b).map(|(_, reading)| reading)))?
        };
        let (prompt, answer) = (phase(start, split), phase(split, end));
        (prompt.is_some() || answer.is_some()).then(|| json!({"prompt": prompt, "answer": answer}))
    }
}

/// The completion in flight, or the last one, for `/a3i/live`. Memory only, and one at a time: a
/// request that starts takes the place of the one before.
#[derive(Default)]
struct Live {
    /// Counts from 1; 0: none yet.
    id: u64,
    path: String,
    t: f64,
    prompt: String,
    answer: String,
    /// The last piece of the answer was reasoning.
    thinking: bool,
    done: bool,
}

/// Seconds since the epoch.
fn now() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0.0, |d| d.as_secs_f64())
}

/// A request's text as a person would read it: `prompt` as it is (token ids are said to be that),
/// or each message as `[role] text`, after the system prompt that `/v1/messages` gives apart.
fn prompt_text(body: &Value) -> String {
    fn text(content: &Value) -> String {
        match content {
            Value::String(s) => s.clone(),
            Value::Array(parts) => parts
                .iter()
                .filter_map(|p| p.get("text").and_then(Value::as_str).or(p.as_str()))
                .collect::<Vec<_>>()
                .join("\n"),
            _ => String::new(),
        }
    }
    if let Some(prompt) = body.get("prompt") {
        return match prompt {
            Value::Array(ids) if ids.first().is_some_and(Value::is_number) => {
                format!("({} token ids: no text on the client's side)", ids.len())
            }
            other => text(other),
        };
    }
    let mut lines = Vec::new();
    if let Some(system) = body.get("system") {
        lines.push(format!("[system] {}", text(system)));
    }
    for message in body["messages"].as_array().into_iter().flatten() {
        lines.push(format!("[{}] {}", message["role"].as_str().unwrap_or("?"), text(&message["content"])));
    }
    lines.join("\n")
}

/// The answer's text in one event or body, as (reasoning, answer): `/completion`'s `content`; the
/// chat API's `delta` or `message`; `/v1/completions`' `text`; the Anthropic API's `delta` or
/// `content` blocks, `thinking` for its reasoning.
fn answer_text(event: &Value) -> (String, String) {
    let text = |v: &Value| v.as_str().unwrap_or("").to_string();
    if let Some(s) = event.get("content").and_then(Value::as_str) {
        return (String::new(), s.to_string());
    }
    if let Some(choice) = event["choices"].get(0) {
        let part = if choice["delta"].is_object() { &choice["delta"] } else { &choice["message"] };
        return (text(&part["reasoning_content"]), text(&part["content"]) + choice["text"].as_str().unwrap_or(""));
    }
    if event["delta"].is_object() {
        return (text(&event["delta"]["thinking"]), text(&event["delta"]["text"]));
    }
    let blocks = event["content"].as_array().into_iter().flatten();
    blocks.fold((String::new(), String::new()), |(mut r, mut a), b| {
        r.push_str(b["thinking"].as_str().unwrap_or(""));
        a.push_str(b["text"].as_str().unwrap_or(""));
        (r, a)
    })
}

/// The two sequences are deliberately separate: requests can finish out of order, and
/// `since` is a cursor over completions. A request's start serial also identifies its texts.
#[derive(Default)]
struct Requests {
    next: u64,
    last: u64,
    kept: VecDeque<Value>,
    active: BTreeMap<u64, Flight>,
    events: VecDeque<Value>,
    memory: VecDeque<Value>,
    hashes: RandomState,
    lineage: VecDeque<(u64, u64)>,
}

struct Flight {
    started: Instant,
    row: Value,
}

fn millis(started: Instant) -> f64 {
    started.elapsed().as_secs_f64() * 1000.0
}

impl Requests {
    /// Only a keyed fingerprint stays here. An explicit session survives compaction. Otherwise
    /// require an earlier prompt followed by an assistant message, not just a common system
    /// prompt, model or arrival time. This grouping never authorizes cache reuse.
    fn session(&mut self, headers: &HeaderMap, body: &Value) -> u64 {
        let explicit = ["x-a3i-session", "x-conversation-id", "x-session-id"].iter()
            .find_map(|k| headers.get(*k)?.to_str().ok())
            .or_else(|| body["conversation_id"].as_str())
            .or_else(|| body["session_id"].as_str())
            .or_else(|| body["metadata"]["session_id"].as_str())
            .filter(|s| !s.is_empty());
        let mut hash = self.hashes.build_hasher();
        body["model"].hash(&mut hash);
        let mut session = self.next;
        let lookup = |key| self.lineage.iter().rev().find(|&&(k, _)| k == key).map(|&(_, s)| s);
        if let Some(id) = explicit {
            "explicit".hash(&mut hash);
            id.hash(&mut hash);
            session = lookup(hash.finish()).unwrap_or(session);
        } else if let Some(messages) = body["messages"].as_array().filter(|m| !m.is_empty()) {
            "messages".hash(&mut hash);
            body["system"].hash(&mut hash);
            body["tools"].hash(&mut hash);
            for message in messages {
                if message["role"] == "assistant" && let Some(parent) = lookup(hash.finish()) {
                    session = parent;
                }
                message.hash(&mut hash);
            }
        } else {
            return session;
        }
        self.lineage.push_back((hash.finish(), session));
        if self.lineage.len() > REQUESTS_KEPT {
            self.lineage.pop_front();
        }
        session
    }

    fn event(&mut self, mut event: Value) {
        event["t"] = json!(now());
        self.events.push_back(event);
        if self.events.len() > EVENTS_KEPT {
            self.events.pop_front();
        }
    }

    fn observe(&mut self, id: u64, mut event: Value) {
        let Some(flight) = self.active.get_mut(&id) else { return };
        let row = &mut flight.row;
        let snapshot = event["ram_bytes"].is_number() || event["checkpoints"].is_array();
        // Do not pass through arbitrary fields from a process on the socket.
        if event["phase"] == "queued" {
            for key in ["offload_min_batch", "gpu_layers", "threads"] {
                if let Some(n) = event[key].as_u64().filter(|&n| key != "threads" || n > 0) {
                    row["runtime"][key] = json!(n);
                }
            }
            if matches!(event["speculative"].as_str(), Some(
                "none" | "draft-simple" | "draft-eagle3" | "draft-mtp" | "draft-dflash" | "draft-dspark" |
                "draft-dflash2" | "draft-lilicorr" | "ngram-simple" | "ngram-map-k" | "ngram-map-k4v" |
                "ngram-mod" | "ngram-cache"
            )) {
                row["runtime"]["speculative"] = event["speculative"].take();
            }
        }
        const MEMORY: &[&str] = &["capacity", "ram_bytes", "ram_limit", "ram_tokens", "ram_entries",
                                  "checkpoint_bytes", "checkpoints"];
        for &name in MEMORY.iter().chain(&["load_ms", "router_queue_ms", "queue_ms", "ram_restore_ms",
                                             "input", "read", "reused", "matched",
                                             "generated", "read_ms", "ram_saved", "ram_restored", "ram_evicted"]) {
            if event[name].is_number() || (name == "checkpoints" && event[name].is_array()) {
                row[name] = event[name].take();
            }
        }
        for key in ["phase", "source", "reason"] {
            if event[key].is_string() {
                row[key] = event[key].take();
            }
        }
        let model = row["model"].as_str().unwrap_or("Default model");
        if snapshot || row["phase"] == "loading" {
            self.memory.retain(|m| m["model"] != model);
        }
        if snapshot {
            let mut memory = json!({"model": model});
            for &key in MEMORY {
                if !row[key].is_null() {
                    memory[key] = row[key].clone();
                }
            }
            self.memory.push_front(memory);
            self.memory.truncate(REQUESTS_KEPT);
        }
    }
}

#[test]
fn runtime_is_request_local_and_does_not_forward_arbitrary_text() {
    let mut requests = Requests::default();
    for id in 1..=3 {
        requests.active.insert(id, Flight { started: Instant::now(), row: json!({}) });
    }
    requests.observe(1, json!({"phase":"queued", "offload_min_batch":128, "gpu_layers":0,
                               "threads":6, "speculative":"none", "prompt":"private"}));
    requests.observe(1, json!({"phase":"reading", "threads":4}));
    requests.observe(2, json!({"phase":"queued", "threads":0, "offload_min_batch":-1,
                               "gpu_layers":"private", "speculative":"private"}));
    requests.observe(3, json!({"phase":"queued", "capacity":65536}));
    assert_eq!(requests.active[&1].row, json!({"phase":"reading", "runtime":{
        "offload_min_batch":128, "gpu_layers":0, "threads":6, "speculative":"none"
    }}));
    assert!(requests.active[&2].row.get("runtime").is_none());
    assert!(requests.active[&3].row.get("runtime").is_none());
}

/// Reserve one background attempt, never the foreground. A foreground request can both
/// arrive and finish during the router lookup, leaving an apparently idle but stale snapshot.
struct Admission {
    foreground: usize,
    generation: u64,
    last_end: Instant,
    background: bool,
}

impl Admission {
    fn new() -> Self {
        // A worker may have been in use just before a governor restart.
        Self { foreground: 0, generation: 0, last_end: Instant::now(), background: false }
    }

    fn enter(&mut self, background: bool) -> Option<u64> {
        if background {
            if self.background || self.foreground != 0 {
                return None;
            }
            self.background = true;
        } else {
            self.foreground += 1;
            self.generation += 1;
        }
        Some(self.generation)
    }

    fn allows(&self, generation: u64, switching: bool, now: Instant) -> bool {
        self.foreground == 0 && self.generation == generation
            && (!switching || now.duration_since(self.last_end) >= Duration::from_secs(300))
    }
}

/// What the machine runs on, for background work: foreground requests never ask. On mains it
/// works as it likes; on battery it may use a model that is there already, for `POWER_ALLOWANCE`
/// a spell, and loads none; with little charge it waits, on mains too, since a weak charger loses
/// to a working GPU. Read from sysfs when somebody asks: no daemon, and nothing polled for it.
#[derive(Default)]
struct Power {
    unplugged: bool,
    /// Mains has been there since, not yet long enough to count.
    plugged_at: Option<Instant>,
    low: bool,
    /// Model time background work has had since the machine last stood on mains.
    spent: Duration,
    /// The user asked for the held jobs to run.
    run_now: Option<Instant>,
    mode: PowerMode,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
enum PowerMode {
    #[default]
    Mains,
    Battery,
    Low,
}

const POWER_ALLOWANCE: Duration = Duration::from_secs(120);
/// Mains counts after this long without a break, so a loose plug starts nothing.
const POWER_SETTLE: Duration = Duration::from_secs(120);
/// Percent of charge below which background work stops, and from which it goes on.
const POWER_LOW: u8 = 20;
const POWER_OK: u8 = 25;
const RUN_NOW_LASTS: Duration = Duration::from_secs(1800);

#[derive(Debug, PartialEq)]
struct Supplies {
    mains: bool,
    /// The machine has a battery of its own; its charge is `None` when it cannot be read.
    battery: bool,
    charge: Option<u8>,
    saver: bool,
}

impl Supplies {
    fn read(cfg: &Config) -> Self {
        let (mut mains, mut battery, mut discharging, mut charge) = (None, false, false, None);
        for supply in std::fs::read_dir(&cfg.power_supplies).into_iter().flatten().flatten() {
            let get = |name| std::fs::read_to_string(supply.path().join(name)).map(|s| s.trim().to_string()).unwrap_or_default();
            match get("type").as_str() {
                "Mains" => mains = Some(mains == Some(true) || get("online") == "1"),
                // A mouse has a battery too.
                "Battery" if get("scope") != "Device" => {
                    battery = true;
                    discharging = get("status") == "Discharging";
                    charge = get("capacity").parse().ok();
                }
                _ => {}
            }
        }
        let saver = std::fs::read_to_string(&cfg.power_profile).is_ok_and(|s| s.trim() == "powersave");
        Self { mains: mains.unwrap_or(!discharging), battery, charge, saver }
    }
}

impl Power {
    /// The mode for a reading, and why it isn't mains.
    fn update(&mut self, now: &Supplies, at: Instant) -> (PowerMode, Option<&'static str>) {
        let (mode, why) = if !now.battery {
            (PowerMode::Mains, None)
        } else {
            if !now.mains {
                self.unplugged = true;
                self.plugged_at = None;
            } else if self.unplugged && at.duration_since(*self.plugged_at.get_or_insert(at)) >= POWER_SETTLE {
                self.unplugged = false;
                self.plugged_at = None;
            }
            if let Some(charge) = now.charge {
                self.low = charge < POWER_LOW || (self.low && charge < POWER_OK);
            }
            if self.low {
                (PowerMode::Low, Some("charge"))
            } else if self.unplugged || now.charge.is_none() {
                (if now.saver { PowerMode::Low } else { PowerMode::Battery }, Some(if now.saver { "saver" } else { "unplugged" }))
            } else if now.saver {
                (PowerMode::Battery, Some("saver"))
            } else {
                (PowerMode::Mains, None)
            }
        };
        if mode == PowerMode::Mains {
            self.spent = Duration::ZERO;
        }
        if mode != PowerMode::Battery || self.run_now.is_some_and(|t| at.duration_since(t) >= RUN_NOW_LASTS) {
            self.run_now = None;
        }
        self.mode = mode;
        (mode, why)
    }

    fn allows(&self, target: Target) -> bool {
        match self.mode {
            PowerMode::Mains => true,
            PowerMode::Battery => self.run_now.is_some() || (target == Target::Resident && self.spent < POWER_ALLOWANCE),
            PowerMode::Low => false,
        }
    }
}

/// What a background request would do to the router's models.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Target {
    /// Its model is loaded.
    Resident,
    /// Its model has to be loaded, and nothing goes for it.
    Load,
    /// Another model goes.
    Replace,
}

struct Permit {
    gov: Arc<Governor>,
    background: bool,
    generation: u64,
    /// Since when this request draws on the battery's allowance.
    metered: Option<Instant>,
}

impl Permit {
    fn enter(gov: &Arc<Governor>, background: bool) -> Option<Self> {
        let generation = gov.admission.lock().unwrap_or_else(PoisonError::into_inner).enter(background)?;
        Some(Self { gov: gov.clone(), background, generation, metered: None })
    }

    /// Lets a background request through, or says what holds it: power, or nothing in particular.
    async fn admit(&mut self, body: &Value) -> Result<(), Option<&'static str>> {
        let Some(name) = body["model"].as_str().filter(|s| !s.is_empty()) else { return Err(None) };
        let lookup = upstream_json(&self.gov, Method::GET, "/models", None, None);
        let Ok(Ok((StatusCode::OK, models))) = tokio::time::timeout(Duration::from_secs(5), lookup).await else {
            return Err(None);
        };
        let Some(target) = model_target(&models, name) else { return Err(None) };
        let now = Instant::now();
        self.gov.power();
        let power = self.gov.power.lock().unwrap_or_else(PoisonError::into_inner);
        if !power.allows(target) {
            return Err(Some(if power.mode == PowerMode::Low { "low" } else { "battery" }));
        }
        // Asked for by hand, it need not wait for the other model to have been idle for long.
        let waits = target == Target::Replace && power.run_now.is_none();
        if !self.gov.admission.lock().unwrap_or_else(PoisonError::into_inner).allows(self.generation, waits, now) {
            return Err(None);
        }
        if power.mode == PowerMode::Battery && power.run_now.is_none() {
            self.metered = Some(now);
        }
        Ok(())
    }
}

impl Drop for Permit {
    fn drop(&mut self) {
        if let Some(since) = self.metered {
            self.gov.power.lock().unwrap_or_else(PoisonError::into_inner).spent += since.elapsed();
        }
        let mut state = self.gov.admission.lock().unwrap_or_else(PoisonError::into_inner);
        if self.background {
            state.background = false;
        } else {
            state.foreground -= 1;
            state.last_end = Instant::now();
        }
    }
}

/// Unlike best-effort slot restoration, require a complete, stable router snapshot and
/// an unambiguous target. An unknown or transitional status isn't an empty router.
fn model_target(models: &Value, name: &str) -> Option<Target> {
    let mut found = false;
    let mut resident = false;
    let mut switching = false;
    for model in models["data"].as_array()? {
        let id = model["id"].as_str().filter(|s| !s.is_empty())?;
        let mut target = id == name;
        if let Some(aliases) = model.get("aliases") {
            for alias in aliases.as_array()? {
                target |= alias.as_str()? == name;
            }
        }
        if target && found {
            return None;
        }
        found |= target;
        match model["status"]["value"].as_str()? {
            "unloaded" => {}
            // Waking a sleeping model reads its weights again.
            "sleeping" if target => {}
            "loaded" if target => resident = true,
            "loaded" | "sleeping" => switching = true,
            _ => return None,
        }
    }
    found.then_some(match (switching, resident) {
        (true, _) => Target::Replace,
        (false, true) => Target::Resident,
        (false, false) => Target::Load,
    })
}

/// `held` names what the caller waits for when that is power: `battery` or `low`.
fn deferred(held: Option<&str>) -> Response<BoxedBody> {
    let mut response = json_response(json!({"error": "a3i-governor: background request deferred", "held": held}));
    *response.status_mut() = StatusCode::TOO_MANY_REQUESTS;
    response.headers_mut().insert("retry-after", HeaderValue::from_static("15"));
    response
}

/// Kept from ingress through the response body. Drop also runs when an upstream connection
/// fails or a client goes away while waiting in the queue.
struct Observation {
    gov: Arc<Governor>,
    id: u64,
    found: Option<(Value, Value)>,
    texts: bool,
    first: bool,
    tool: bool,
}

impl Observation {
    fn start(gov: Arc<Governor>, path: &str, headers: &HeaderMap, body: &Value, started: Instant, background: bool) -> Self {
        let mut requests = gov.requests.lock().unwrap_or_else(PoisonError::into_inner);
        requests.next += 1;
        let id = requests.next;
        let session = requests.session(headers, body);
        let mut row = json!({"request": id, "path": path, "model": body["model"].as_str(), "session": session,
                             "phase": "receiving", "started": now() - started.elapsed().as_secs_f64(), "first_ms": null});
        if let Some(last) = body["messages"].as_array().and_then(|messages| messages.last()) {
            let tool_result = last["role"] == "tool" || (last["role"] == "user" && last["content"].as_array()
                .is_some_and(|blocks| blocks.iter().any(|b| b["type"] == "tool_result")));
            row["tool_result"] = json!(tool_result);
        }
        requests.active.insert(id, Flight { started, row });
        drop(requests);
        Gpu::watch(&gov);
        gov.ctl_reassess();
        let texts = gov.cfg.texts && !background;
        if texts {
            gov.live_begin(id, path, prompt_text(body));
        }
        Self { gov, id, texts, found: None, first: false, tool: false }
    }

    fn delta(&mut self, kind: &str) {
        let tool = kind == "tool";
        self.gov.update(self.id, |f| {
            let ms = millis(f.started);
            if !self.first {
                f.row["first_ms"] = json!(ms);
                f.row["first_kind"] = json!(kind);
                f.row["phase"] = json!("generating");
            }
            if tool {
                f.row["first_tool_ms"] = json!(ms);
            }
        });
        self.first = true;
        self.tool |= tool;
    }

    fn finish(&mut self) {
        let gov = &self.gov;
        if self.texts {
            let mut live = gov.live.lock().unwrap_or_else(PoisonError::into_inner);
            if live.id == self.id {
                live.done = true;
            }
        }
        // The final datagram precedes the final HTTP body, but the HTTP fd may wake first.
        gov.drain_events();
        if let Some(gpu) = &gov.gpu {
            gpu.sample();
        }
        let mut requests = gov.requests.lock().unwrap_or_else(PoisonError::into_inner);
        let Some(Flight { started, mut row }) = requests.active.remove(&self.id) else { return };
        let Some((timings, model)) = self.found.take() else { return };
        if let Some(gpu) = gov.gpu.as_ref().and_then(|gpu| gpu.phases(&timings)) {
            row["gpu"] = gpu;
        }
        if row["model"].is_null() {
            row["model"] = model;
        }
        requests.last += 1;
        row["id"] = json!(requests.last);
        row["final"] = Value::Bool(true);
        row["t"] = json!(now());
        row["wall_ms"] = json!(millis(started));
        // Same measure as the dashboard. Disabled reuse never measured a match;
        // a one-token reread on a full match can be necessary for logits.
        if row["reason"] != "disabled"
            && let Some(matched) = row["matched"].as_u64()
            && let Some(reused) = timings["cache_n"].as_u64().or_else(|| row["reused"].as_u64())
        {
            row["reread"] = json!(matched.saturating_sub(reused));
        }
        row["timings"] = timings;
        row.as_object_mut().unwrap().remove("phase");
        for (field, action) in [("ram_saved", "save"), ("ram_restored", "restore"), ("ram_evicted", "evict")] {
            if let Some(count) = row[field].as_u64().filter(|&n| n > 0) {
                requests.event(json!({"model": row["model"], "tier": "ram", "action": action, "count": count}));
            }
        }
        requests.kept.push_back(row);
        if requests.kept.len() > REQUESTS_KEPT {
            requests.kept.pop_front();
        }
    }
}

impl Drop for Observation {
    fn drop(&mut self) {
        self.finish();
        // Even if there were no timings (upstream error or cancellation), the active set changed.
        self.gov.ctl_reassess();
    }
}

/// A completion route of llama-server's: its answer carries `timings`, in the body or, streamed,
/// in the last event.
fn completion_path(path: &str) -> bool {
    ["/completion", "/completions", "/messages", "/infill"].iter().any(|end| path.ends_with(end))
}

/// An answer passed back unchanged and read on the way: of each line, which is a server-sent event
/// or a whole answer that is not streamed, the one with `timings` is kept, and when the body is
/// done (dropped) it goes into `Governor::requests`.
struct Watched {
    inner: BoxedBody,
    observation: Option<Observation>,
    // Manual loads and other model operations have no timings, but their bodies still count.
    _permit: Permit,
    /// The bytes since the last newline.
    line: Vec<u8>,
    /// A line longer than WATCH_LINE_MAX is being passed over to its end.
    skipping: bool,
}

impl Watched {
    fn new(observation: Option<Observation>, inner: BoxedBody, permit: Permit) -> Self {
        Self { inner, observation, _permit: permit, line: Vec::new(), skipping: false }
    }

    fn feed(&mut self, mut data: &[u8]) {
        while let Some(end) = data.iter().position(|&b| b == b'\n') {
            if self.skipping {
                self.skipping = false;
            } else if self.line.is_empty() {
                self.read_line(&data[..end]);
            } else {
                let mut line = std::mem::take(&mut self.line);
                line.extend_from_slice(&data[..end]);
                self.read_line(&line);
                line.clear();
                self.line = line;
            }
            data = &data[end + 1..];
        }
        if self.skipping {
            return;
        }
        if self.line.len() + data.len() > WATCH_LINE_MAX {
            self.line = Vec::new();
            self.skipping = true;
        } else {
            self.line.extend_from_slice(data);
        }
    }

    /// A ping, progress event or role alone isn't an answer. Nonstreaming replies have no
    /// observable time to first delta. A tool name can arrive long after reasoning.
    fn read_line(&mut self, line: &[u8]) {
        let Some(obs) = &mut self.observation else { return };
        let data = line.strip_prefix(b"data:");
        let json = data.map_or(line, |s| s.trim_ascii_start());
        let contains = |key: &[u8]| json.windows(key.len()).any(|w| w == key);
        if !json.starts_with(b"{") || (!obs.texts && (obs.first || data.is_none())
            && !contains(b"\"timings\"") && (obs.tool || data.is_none() || !(contains(b"tool_") || contains(b"partial_json")))) {
            return;
        }
        let Ok(mut event) = serde_json::from_slice::<Value>(json) else { return };
        let (reasoning, answer) = if obs.texts || (data.is_some() && !obs.first) {
            answer_text(&event)
        } else {
            Default::default()
        };
        if data.is_some() && !obs.tool {
            let delta = &event["choices"][0]["delta"];
            let tool = delta["tool_calls"].as_array().is_some_and(|calls| calls.iter().any(|c| {
                let f = &c["function"];
                [&f["name"], &f["arguments"]].iter().any(|s| s.as_str().is_some_and(|s| !s.trim().is_empty()))
            })) || event["content_block"]["type"] == "tool_use"
                || event["delta"]["partial_json"].as_str().is_some_and(|s| !s.trim().is_empty());
            if tool {
                obs.delta("tool");
            } else if !obs.first && !reasoning.trim().is_empty() {
                obs.delta("reasoning");
            } else if !obs.first && !answer.trim().is_empty() {
                obs.delta("text");
            }
        }
        if obs.texts {
            obs.gov.live_said(obs.id, &reasoning, true);
            obs.gov.live_said(obs.id, &answer, false);
        }
        if event.get("timings").is_some_and(Value::is_object) {
            obs.found = Some((event["timings"].take(), event["model"].take()));
        }
    }
}

impl Body for Watched {
    type Data = Bytes;
    type Error = hyper::Error;

    fn poll_frame(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<Option<Result<Frame<Bytes>, hyper::Error>>> {
        let this = &mut *self;
        let polled = Pin::new(&mut this.inner).poll_frame(cx);
        if this.observation.is_some() && let Poll::Ready(Some(Ok(frame))) = &polled
            && let Some(data) = frame.data_ref()
        {
            this.feed(data);
        }
        polled
    }

    fn is_end_stream(&self) -> bool {
        self.inner.is_end_stream()
    }

    fn size_hint(&self) -> SizeHint {
        self.inner.size_hint()
    }
}

impl Drop for Watched {
    fn drop(&mut self) {
        if !self.skipping && !self.line.is_empty() {
            let line = std::mem::take(&mut self.line);
            self.read_line(&line);
        }
    }
}

impl Governor {
    fn log(&self, message: impl std::fmt::Display) {
        eprintln!("[{:9.3}] {message}", self.started.elapsed().as_secs_f64());
    }

    /// Reads what the machine runs on, for background work. Returns the mode and why.
    fn power(&self) -> (PowerMode, Option<&'static str>) {
        let supplies = Supplies::read(&self.cfg);
        let mut power = self.power.lock().unwrap_or_else(PoisonError::into_inner);
        let before = power.mode;
        let (mode, why) = power.update(&supplies, Instant::now());
        if mode != before {
            self.log(format_args!("background work: {}", match mode {
                PowerMode::Mains => "on mains, no limit".to_string(),
                PowerMode::Battery => format!("{}, loaded models only, {} s", why.unwrap_or_default(), POWER_ALLOWANCE.as_secs()),
                PowerMode::Low => format!("waits ({})", why.unwrap_or_default()),
            }));
        }
        (mode, why)
    }

    /// One control block for every model. Idle always wins; otherwise only a unanimous
    /// active set gets the calibrated budget, including on a metadata request or resume.
    fn ctl_set(&self) -> u32 {
        let cfg = &self.cfg;
        let (budget_us, gap_us) = if self.user_idle.load(Ordering::Relaxed) {
            (cfg.idle_budget_us, 0)
        } else if let Some(rule) = &self.calibration
            && rule.matches(&self.requests.lock().unwrap_or_else(PoisonError::into_inner))
        {
            (CALIBRATED_BUDGET_US, cfg.gap_us)
        } else {
            (cfg.budget_us, cfg.gap_us)
        };
        if let Err(e) = ctl_write(&cfg.ctl, &pattern(budget_us, gap_us)) {
            self.log(format_args!("cannot write {}: {e}", cfg.ctl.display()));
        }
        budget_us
    }

    fn ctl_reassess(&self) {
        if self.calibration.is_some() && !self.stopped.load(Ordering::Relaxed) {
            self.ctl_set();
        }
    }

    /// A completion starts: it takes `Live`'s place, and its id is where its answer goes.
    fn live_begin(&self, id: u64, path: &str, prompt: String) {
        let mut live = self.live.lock().unwrap_or_else(PoisonError::into_inner);
        *live = Live { id, path: path.to_string(), t: now(), prompt, ..Live::default() };
    }

    /// A piece of the answer of completion `id`, dropped if another has started since. Reasoning
    /// and the answer proper are told apart with a `[thinking]` and an `[answer]` line where one
    /// follows the other.
    fn live_said(&self, id: u64, piece: &str, thinking: bool) {
        if piece.is_empty() {
            return;
        }
        let mut live = self.live.lock().unwrap_or_else(PoisonError::into_inner);
        if live.id != id {
            return;
        }
        if thinking && !live.thinking {
            let mark = if live.answer.is_empty() { "[thinking]\n" } else { "\n[thinking]\n" };
            live.answer.push_str(mark);
        } else if !thinking && live.thinking {
            live.answer.push_str("\n[answer]\n");
        }
        live.thinking = thinking;
        live.answer.push_str(piece);
    }

    fn update(&self, id: u64, f: impl FnOnce(&mut Flight)) {
        let mut requests = self.requests.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(flight) = requests.active.get_mut(&id) {
            f(flight);
        }
    }

    fn phase(&self, id: Option<u64>, phase: &str) {
        if let Some(id) = id {
            self.update(id, |f| f.row["phase"] = json!(phase));
        }
    }

    fn disk_event(&self, mut event: Value) {
        event["tier"] = json!("disk");
        self.requests.lock().unwrap_or_else(PoisonError::into_inner).event(event);
    }

    fn tag(&self, id: Option<u64>, headers: &mut HeaderMap) {
        headers.remove(TRACE_HEADER);
        if self.events.is_some() && let Some(id) = id {
            headers.insert(TRACE_HEADER, HeaderValue::from(self.instance + id));
        }
    }

    fn drain_events(&self) {
        let Some(socket) = &self.events else { return };
        let mut buf = [0; 8192];
        while let Ok(n) = socket.get_ref().recv(&mut buf) {
            if let Ok(event) = serde_json::from_slice::<Value>(&buf[..n])
                && let Some(id) = event["request"].as_u64().and_then(|n| n.checked_sub(self.instance))
            {
                self.requests.lock().unwrap_or_else(PoisonError::into_inner).observe(id, event);
            }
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

/// Saved slots, one file for each model: `<model>-<hash of its name>.<key>.slot`, where the key
/// is a hash of everything the saved state depends on (`slot_key`). llama-server writes and reads
/// the files (`--slot-save-path`); the governor names them, puts them in place, and drops them.
struct SlotCache {
    dir: PathBuf,
    /// GiB; 0: off, nothing is saved or restored, and the files stay until cleared.
    limit_gb: AtomicU64,
    /// Held from the look at the router's models to the last save or restore that look calls
    /// for, so two requests do not switch models under each other. It holds the loaded instances
    /// whose slot has been looked at since they were loaded, as model and port.
    checked: tokio::sync::Mutex<HashSet<(String, String)>>,
    /// Map sanitized stems back to router model names, even for files from a previous run.
    names: Mutex<HashMap<String, String>>,
}

/// One model of the router's `GET /models`.
struct Model {
    id: String,
    aliases: Vec<String>,
    status: String,
    args: Vec<String>,
}

impl Model {
    /// A loaded instance's port, which changes with every load.
    fn port(&self) -> String {
        self.args.iter().skip_while(|a| *a != "--port").nth(1).cloned().unwrap_or_default()
    }

    fn running(&self) -> bool {
        matches!(self.status.as_str(), "loaded" | "loading" | "sleeping")
    }
}

const FNV_START: u64 = 0xcbf2_9ce4_8422_2325;

/// FNV-1a: the same on every build, so a rebuilt governor finds the files of the one before.
fn fnv(hash: u64, bytes: &[u8]) -> u64 {
    bytes.iter().fold(hash, |h, &b| (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3))
}

fn fnv_stamp(hash: u64, path: &Path) -> u64 {
    let hash = fnv(hash, path.as_os_str().as_encoded_bytes());
    match std::fs::metadata(path) {
        Ok(m) => [m.size(), m.ino(), m.mtime() as u64, m.mtime_nsec() as u64]
            .iter()
            .fold(hash, |h, n| fnv(h, &n.to_ne_bytes())),
        Err(_) => fnv(hash, b"missing"),
    }
}

/// What a saved slot holds is only good for the same weights, runtime, context and cache: the
/// arguments the router starts the model's server with, but for its address, and the files they
/// name by size, inode and modification time. That is the model and its projector, every shard
/// of a split model, and every file beside the server binary, its libraries. llama.cpp's own
/// restore checks only the token count and the architecture's name.
fn slot_key(args: &[String]) -> u64 {
    let mut hash = FNV_START;
    let mut args = args.iter().enumerate();
    while let Some((i, arg)) = args.next() {
        if matches!(arg.as_str(), "--port" | "--host" | "--log-colors") {
            args.next();
            continue;
        }
        hash = fnv(hash, arg.as_bytes());
        hash = fnv(hash, &[0]);
        let path = Path::new(arg);
        if !path.is_absolute() || !path.is_file() {
            continue;
        }
        if i == 0 {
            let mut files: Vec<PathBuf> = path
                .parent()
                .and_then(|dir| std::fs::read_dir(dir).ok())
                .into_iter()
                .flatten()
                .filter_map(|e| e.ok().map(|e| e.path()))
                .filter(|p| p.is_file())
                .collect();
            files.sort();
            hash = files.iter().fold(hash, |h, p| fnv_stamp(h, p));
        } else {
            hash = shards(path).iter().fold(hash, |h, p| fnv_stamp(h, p));
        }
    }
    hash
}

/// A split GGUF's shards, `<name>-00001-of-00003.gguf` and on: the router names the first only.
fn shards(path: &Path) -> Vec<PathBuf> {
    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or_default();
    // "-%05d-of-%05d.gguf"
    let Some(split) = name.len().checked_sub(20).filter(|&i| name.is_char_boundary(i)) else {
        return vec![path.to_path_buf()];
    };
    let (stem, tail) = name.split_at(split);
    let count = tail
        .strip_prefix("-00001-of-")
        .and_then(|t| t.strip_suffix(".gguf"))
        .filter(|n| n.len() == 5)
        .and_then(|n| n.parse::<u32>().ok());
    match count {
        Some(n) => (1..=n).map(|k| path.with_file_name(format!("{stem}-{k:05}-of-{n:05}.gguf"))).collect(),
        None => vec![path.to_path_buf()],
    }
}

/// The start of a model's file names. The hash keeps apart names that differ only in the
/// characters a file name here does not take.
fn slot_stem(id: &str) -> String {
    let safe: String = id
        .chars()
        .take(96)
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
        .collect();
    format!("{safe}-{:08x}", fnv(FNV_START, id.as_bytes()) as u32)
}

/// Puts a slot llama-server has written in place once it is on disk, so a crash leaves either the
/// old file or the new one. Then drops the model's files of other keys, and the least recently
/// used of all until the cache is within its limit, the new one too if it alone is over. Returns
/// the names it dropped.
fn slot_commit(dir: &Path, part: &str, output: File, file: &str, stem: &str, limit: u64) -> io::Result<Vec<String>> {
    output.sync_all()?;
    let saved = output.metadata()?;
    let current = dir.join(part).symlink_metadata()?;
    if (saved.dev(), saved.ino()) != (current.dev(), current.ino()) {
        return Err(io::Error::other("temporary slot replaced while saving"));
    }
    std::fs::rename(dir.join(part), dir.join(file))?;
    File::open(dir)?.sync_all()?;
    let own = format!("{stem}.");
    let mut dropped = Vec::new();
    for entry in std::fs::read_dir(dir)? {
        let entry = entry?;
        let Ok(name) = entry.file_name().into_string() else { continue };
        if name.ends_with(".slot") && name != file && name.starts_with(&own) {
            std::fs::remove_file(entry.path())?;
            dropped.push(name);
        }
    }
    dropped.extend(slot_evict(dir, limit)?);
    Ok(dropped)
}

/// Drops the least recently used files until the cache takes `limit` bytes or less.
fn slot_evict(dir: &Path, limit: u64) -> io::Result<Vec<String>> {
    let mut kept = Vec::new();
    for entry in std::fs::read_dir(dir)? {
        let entry = entry?;
        let Ok(name) = entry.file_name().into_string() else { continue };
        if name.ends_with(".slot") {
            let meta = entry.metadata()?;
            kept.push((meta.modified()?, meta.len(), name));
        }
    }
    kept.sort();
    let mut dropped = Vec::new();
    let mut total: u64 = kept.iter().map(|k| k.1).sum();
    for (_, len, name) in kept {
        if total <= limit {
            break;
        }
        std::fs::remove_file(dir.join(&name))?;
        total -= len;
        dropped.push(name);
    }
    Ok(dropped)
}

/// Removes the files ending in one of `suffixes`; returns how many.
fn slot_remove(dir: &Path, suffixes: &[&str]) -> io::Result<u64> {
    let mut removed = 0;
    for entry in std::fs::read_dir(dir)? {
        let entry = entry?;
        if entry.file_name().to_str().is_some_and(|n| suffixes.iter().any(|s| n.ends_with(s))) {
            std::fs::remove_file(entry.path())?;
            removed += 1;
        }
    }
    Ok(removed)
}

fn encode(component: &str) -> String {
    component
        .bytes()
        .map(|b| match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => (b as char).to_string(),
            _ => format!("%{b:02X}"),
        })
        .collect()
}

fn decode(component: &str) -> String {
    let bytes = component.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        let hex = component.get(i + 1..i + 3).filter(|h| h.bytes().all(|b| b.is_ascii_hexdigit()));
        match (bytes[i], hex) {
            (b'%', Some(h)) => {
                out.push(u8::from_str_radix(h, 16).unwrap());
                i += 3;
            }
            (b'+', _) => {
                out.push(b' ');
                i += 1;
            }
            (b, _) => {
                out.push(b);
                i += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn query_param(uri: &Uri, key: &str) -> Option<String> {
    uri.query()?.split('&').find_map(|pair| {
        let (k, v) = pair.split_once('=')?;
        (k == key).then(|| decode(v))
    })
}

fn mib(bytes: u64) -> f64 {
    bytes as f64 / 1_048_576.0
}

/// The message of llama-server's error answer, or the whole answer.
fn error_message(answer: &Value) -> String {
    answer["error"]["message"].as_str().map_or_else(|| answer.to_string(), str::to_string)
}

impl SlotCache {
    fn on(&self) -> bool {
        self.limit_gb.load(Ordering::Relaxed) > 0
    }

    fn limit(&self) -> u64 {
        self.limit_gb.load(Ordering::Relaxed) << 30
    }

    fn file(model: &Model) -> (String, String, String) {
        let stem = slot_stem(&model.id);
        let key = slot_key(&model.args);
        (format!("{stem}.{key:016x}.slot"), format!("{stem}.{key:016x}.part"), stem)
    }

    fn owner(&self, file: &str) -> String {
        let stem = file.split('.').next().unwrap_or(file);
        self.names.lock().unwrap_or_else(PoisonError::into_inner).get(stem).cloned().unwrap_or_else(|| stem.to_string())
    }

    /// A cleanup can remove the parent as well as the slots. Never follow a replacement
    /// link or chmod somebody else's directory. Only an enabled writer creates anything.
    fn directory(&self, create: bool) -> io::Result<()> {
        let mut path = PathBuf::new();
        for part in self.dir.components() {
            path.push(part);
            let meta = match path.symlink_metadata() {
                Err(e) if create && e.kind() == io::ErrorKind::NotFound => {
                    DirBuilder::new().mode(0o700).create(&path)?;
                    continue;
                }
                result => result?,
            };
            if !meta.is_dir() || (path == self.dir && (meta.mode() & 0o077 != 0 || meta.uid() != rustix::process::geteuid().as_raw())) {
                return Err(io::Error::new(io::ErrorKind::PermissionDenied, "need a private slot directory owned by this user, not a link"));
            }
        }
        Ok(())
    }

    fn prepare(&self, gov: &Governor) -> io::Result<()> {
        self.directory(true)?;
        // Exclusive create: don't replace a user's note or follow a link. A failed
        // notice is not grounds for discarding a conversation.
        let notice = OpenOptions::new().write(true).create_new(true).mode(0o600)
            .open(self.dir.join("README.txt")).and_then(|f| f.write_all_at(SLOT_NOTICE, 0));
        if let Err(e) = notice && e.kind() != io::ErrorKind::AlreadyExists {
            gov.log(format_args!("slot cache: cannot write notice: {e}"));
        }
        Ok(())
    }

    fn inventory(&self) -> io::Result<(Vec<Value>, usize, u64)> {
        self.directory(false)?;
        let mut by_model = BTreeMap::new();
        let (mut files, mut bytes) = (0, 0);
        for entry in std::fs::read_dir(&self.dir)? {
            let entry = entry?;
            if let Ok(file) = entry.file_name().into_string() && file.ends_with(".slot") {
                let meta = match entry.metadata() {
                    Err(e) if e.kind() == io::ErrorKind::NotFound => continue,
                    result => result?,
                };
                if meta.is_file() {
                    *by_model.entry(self.owner(&file)).or_insert(0u64) += meta.len();
                    files += 1;
                    bytes += meta.len();
                }
            }
        }
        Ok((by_model.into_iter().map(|(model, bytes)| json!({"model":model,"bytes":bytes})).collect(), files, bytes))
    }

    fn dropped(&self, gov: &Governor, file: &str) {
        gov.log(format_args!("slot cache: dropped {file}"));
        gov.disk_event(json!({"model":self.owner(file), "action":"evict"}));
    }

    async fn models(&self, gov: &Governor) -> Result<Vec<Model>, String> {
        // A worker already stopping is not the one the next request will reach.
        let (_, answer) = upstream_json(gov, Method::GET, "/models?a3i_cache=1", None, None).await?;
        let models = answer["data"].as_array().ok_or_else(|| format!("{}/models: no model list", gov.cfg.upstream))?;
        let models: Vec<Model> = models
            .iter()
            .filter_map(|m| {
                let strings = |v: &Value| -> Vec<String> {
                    v.as_array().map(|a| a.iter().filter_map(|s| s.as_str().map(str::to_string)).collect()).unwrap_or_default()
                };
                Some(Model {
                    id: m["id"].as_str()?.to_string(),
                    aliases: strings(&m["aliases"]),
                    status: m["status"]["value"].as_str().unwrap_or_default().to_string(),
                    args: strings(&m["status"]["args"]),
                })
            })
            .collect();
        *self.names.lock().unwrap_or_else(PoisonError::into_inner) =
            models.iter().map(|m| (slot_stem(&m.id), m.id.clone())).collect();
        Ok(models)
    }

    /// What has to happen before a request that names `name` goes to the router. A request for a
    /// model that is not running makes the router unload the loaded one: save that first, then
    /// restore the requested model's slot, which loads it. A model that was loaded some other
    /// way gets its slot restored on its first request, if the slot is still empty.
    async fn before(&self, gov: &Governor, method: &Method, path: &str, name: &str, id: Option<u64>) -> &'static str {
        let waiting = Instant::now();
        let mut checked = self.checked.lock().await;
        if let Some(id) = id {
            gov.update(id, |f| f.row["cache_wait_ms"] = json!(millis(waiting)));
        }
        if !self.on() {
            return "disabled";
        }
        let models = match self.models(gov).await {
            Ok(models) => models,
            Err(e) => {
                gov.log(format_args!("slot cache: {e}"));
                return "unavailable";
            }
        };
        let Some(target) = models.iter().find(|m| m.id == name || m.aliases.iter().any(|a| a == name)) else {
            return "skipped";
        };
        if *method == Method::POST && path == "/models/unload" {
            if target.status == "loaded" {
                let _ = self.save(gov, target, id).await;
            }
            return "skipped";
        }
        if target.running() {
            if target.status != "loaded" || checked.contains(&(target.id.clone(), target.port())) {
                return "skipped";
            }
            checked.retain(|(id, _)| *id != target.id);
            checked.insert((target.id.clone(), target.port()));
            return match self.slot_fresh(gov, &target.id).await {
                Ok(true) => self.restore(gov, target, id).await,
                Ok(false) => "skipped",
                Err(e) => {
                    gov.log(format_args!("slot cache: {e}"));
                    "unavailable"
                }
            };
        }
        for model in models.iter().filter(|m| m.status == "loaded") {
            let _ = self.save(gov, model, id).await;
        }
        // The widget's load returns before the model is there; its first request restores.
        if path == "/models/load" {
            return "skipped";
        }
        let outcome = self.restore(gov, target, id).await;
        if outcome == "restored" {
            match self.models(gov).await {
                Ok(models) => {
                    if let Some(loaded) = models.iter().find(|m| m.id == target.id) {
                        checked.retain(|(id, _)| *id != loaded.id);
                        checked.insert((loaded.id.clone(), loaded.port()));
                    }
                }
                Err(e) => gov.log(format_args!("slot cache: {e}")),
            }
        }
        outcome
    }

    /// The loaded model's slot has had no task since the model was loaded.
    async fn slot_fresh(&self, gov: &Governor, id: &str) -> Result<bool, String> {
        let path = format!("/slots?model={}&autoload=false", encode(id));
        let (status, slots) = upstream_json(gov, Method::GET, &path, None, None).await?;
        if !status.is_success() {
            return Err(format!("{id}: slots: {status}: {}", error_message(&slots)));
        }
        slots.as_array().and_then(|s| s.first()).map(|slot| slot.get("id_task").is_none())
            .ok_or_else(|| format!("{id}: no slot"))
    }

    /// Saves a loaded model's slot. The server writes it under a temporary name and waits for a
    /// task on the slot to end first; an empty slot leaves the model's last file as it was.
    async fn save(&self, gov: &Governor, model: &Model, request: Option<u64>) -> Result<bool, ()> {
        gov.phase(request, "saving");
        let id = &model.id;
        let started = Instant::now();
        let result = self.write_slot(gov, model, started).await;
        let ms = millis(started);
        if let Some(request) = request {
            gov.update(request, |f| f.row["save_ms"] = json!(ms));
        }
        result.map_err(|e| {
            gov.log(format_args!("slot cache: {id}: not saved: {e}"));
            gov.disk_event(json!({"model":id, "action":"save_failed", "request":request, "ms":ms}));
        })
    }

    async fn write_slot(&self, gov: &Governor, model: &Model, started: Instant) -> Result<bool, BoxError> {
        self.prepare(gov)?;
        let (file, part, stem) = Self::file(model);
        let id = &model.id;
        // The server opens this name with "wb". Reserve it privately, never through
        // an existing link, and sync the very same inode before committing it.
        let path = self.dir.join(&part);
        // An interrupted request can leave a partial file even without a restart.
        // Saves hold `checked` for their entire duration.
        if path.symlink_metadata().is_ok_and(|m| m.is_file()) {
            std::fs::remove_file(&path)?;
        }
        let output = OpenOptions::new().write(true).create_new(true).mode(0o600).open(&path)?;
        let body = json!({"model": id, "filename": part});
        let response = upstream_json(gov, Method::POST, "/slots/0?action=save&autoload=false", Some(&body), None).await;
        let saved = match response {
            Ok((status, answer)) if status.is_success() => answer,
            other => {
                let _ = std::fs::remove_file(path);
                let (status, answer) = other?;
                return Err(format!("{status}: {}", error_message(&answer)).into());
            }
        };
        let Some(tokens) = saved["n_saved"].as_u64() else {
            let _ = std::fs::remove_file(path);
            return Err("server did not report a saved token count".into());
        };
        if tokens == 0 {
            std::fs::remove_file(path)?;
            gov.log(format_args!("slot cache: {id}: slot empty, nothing saved"));
            return Ok(false);
        }
        let written = Instant::now();
        let (dir, limit) = (self.dir.clone(), self.limit());
        let commit = {
            let file = file.clone();
            tokio::task::spawn_blocking(move || slot_commit(&dir, &part, output, &file, &stem, limit)).await?
        };
        let dropped = commit.inspect_err(|_| { let _ = std::fs::remove_file(path); })?;
        gov.disk_event(json!({"model": id, "action":"save", "bytes":saved["n_written"], "tokens":tokens, "ms":millis(started)}));
        gov.log(format_args!(
            "slot cache: {id}: saved {tokens} tokens, {:.1} MiB, in {:.2} s, {:.2} s of it to disk",
            mib(saved["n_written"].as_u64().unwrap_or(0)), started.elapsed().as_secs_f64(), written.elapsed().as_secs_f64(),
        ));
        for name in &dropped {
            self.dropped(gov, name);
        }
        Ok(!dropped.contains(&file))
    }

    /// Restores a model's slot from its file, which loads the model if it is not. A file the
    /// server refuses goes; the request then runs as it would have without one.
    async fn restore(&self, gov: &Governor, model: &Model, request: Option<u64>) -> &'static str {
        use rustix::fs::{Mode, OFlags, open};
        let (file, _, _) = Self::file(model);
        let id = &model.id;
        let source = self.directory(false).and_then(|()| {
            let fd = open(self.dir.join(&file), OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::NONBLOCK | OFlags::CLOEXEC, Mode::empty())?;
            let source = File::from(fd);
            let meta = source.metadata()?;
            if !meta.is_file() || meta.nlink() != 1 {
                return Err(io::Error::other("expected a regular slot with one link"));
            }
            Ok(source)
        });
        let source = match source {
            Ok(source) => source,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return "missing",
            Err(e) => {
                gov.log(format_args!("slot cache: {file}: {e}"));
                return "unavailable";
            }
        };
        gov.phase(request, "restoring");
        let started = Instant::now();
        let body = json!({"model": id, "filename": file});
        match upstream_json(gov, Method::POST, "/slots/0?action=restore", Some(&body), request).await {
            Ok((status, answer)) if status.is_success() => {
                let ms = &answer["timings"]["restore_ms"];
                if let Some(request) = request {
                    gov.update(request, |f| f.row["restore_ms"] = ms.clone());
                }
                gov.disk_event(json!({"model":id, "action":"restore", "request":request, "bytes":answer["n_read"],
                                      "tokens":answer["n_restored"], "ms":ms}));
                if let Err(e) = source.set_modified(SystemTime::now()) {
                    gov.log(format_args!("slot cache: {file}: {e}"));
                }
                gov.log(format_args!(
                    "slot cache: {id}: restored {} tokens, {:.1} MiB, in {:.2} s with the load",
                    answer["n_restored"].as_u64().unwrap_or(0),
                    mib(answer["n_read"].as_u64().unwrap_or(0)),
                    started.elapsed().as_secs_f64(),
                ));
                "restored"
            }
            Ok((status, answer)) => {
                gov.log(format_args!("slot cache: {id}: not restored: {status}: {}", error_message(&answer)));
                if status == StatusCode::BAD_REQUEST {
                    gov.disk_event(json!({"model":id, "action":"reject", "request":request}));
                    let _ = std::fs::remove_file(self.dir.join(&file));
                    "rejected"
                } else {
                    gov.disk_event(json!({"model":id, "action":"restore_failed", "request":request}));
                    "failed"
                }
            }
            Err(e) => {
                gov.log(format_args!("slot cache: {id}: not restored: {e}"));
                gov.disk_event(json!({"model":id, "action":"restore_failed", "request":request}));
                "failed"
            }
        }
    }

    /// A deferred task, an empty slot and a file evicted on commit are not saved state.
    async fn save_loaded(&self, gov: &Governor) -> Value {
        let _checked = self.checked.lock().await;
        let (mut saved, mut failed) = (0, 0);
        if self.on() {
            match self.models(gov).await {
                Ok(models) => {
                    for model in models.iter().filter(|m| m.status == "loaded") {
                        match self.save(gov, model, None).await {
                            Ok(true) => saved += 1,
                            Ok(false) => {}
                            Err(()) => failed += 1,
                        }
                    }
                }
                Err(e) => {
                    gov.log(format_args!("slot cache: {e}"));
                    gov.disk_event(json!({"action":"save_failed"}));
                    failed += 1;
                }
            }
        }
        json!({"saved":saved, "failed":failed})
    }

    async fn clear(&self, gov: &Governor) -> io::Result<u64> {
        let _checked = self.checked.lock().await;
        let removed = match self.directory(false).and_then(|()| slot_remove(&self.dir, &[".slot", ".part"])) {
            Err(e) if e.kind() == io::ErrorKind::NotFound => 0,
            result => result?,
        };
        gov.log(format_args!("slot cache: cleared, {removed} files"));
        gov.disk_event(json!({"action":"clear", "count":removed}));
        Ok(removed)
    }

    /// Sets the limit; a lower one drops the least recently used files at once. Returns how many.
    async fn set_limit(&self, gov: &Governor, gb: u64) -> io::Result<usize> {
        let _checked = self.checked.lock().await;
        let dropped = if gb > 0 {
            self.prepare(gov)?;
            slot_evict(&self.dir, gb << 30)?
        } else {
            Vec::new()
        };
        self.limit_gb.store(gb, Ordering::Relaxed);
        gov.log(format_args!("slot cache: {}", self.setting()));
        for name in &dropped {
            self.dropped(gov, name);
        }
        Ok(dropped.len())
    }

    /// The limit, for the log.
    fn setting(&self) -> String {
        let held = match self.inventory() {
            Ok((_, files, bytes)) => format!("{files} files of {:.1} MiB in {}", mib(bytes), self.dir.display()),
            Err(e) => format!("{}: {e}", self.dir.display()),
        };
        match self.limit_gb.load(Ordering::Relaxed) {
            0 => format!("off, {held}"),
            gb => format!("up to {gb} GiB, {held}"),
        }
    }
}

/// A request of the governor's own to llama-server, and its answer as JSON with its status.
async fn upstream_json(gov: &Governor, method: Method, path: &str, body: Option<&Value>, id: Option<u64>) -> Result<(StatusCode, Value), String> {
    let uri = format!("{}{path}", gov.cfg.upstream);
    let mut request = Request::builder()
        .method(method)
        .uri(&uri)
        .header(CONTENT_TYPE, "application/json")
        .body(full(body.map_or_else(Bytes::new, |b| Bytes::from(b.to_string()))))
        .map_err(|e| format!("{uri}: {e}"))?;
    gov.tag(id, request.headers_mut());
    let answer = gov.client.request(request).await.map_err(|e| format!("{uri}: {e}"))?;
    let status = answer.status();
    let bytes = answer.into_body().collect().await.map_err(|e| format!("{uri}: {e}"))?.to_bytes();
    let value = serde_json::from_slice(&bytes).map_err(|e| format!("{uri}: {status}: {e}"))?;
    Ok((status, value))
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
        let budget_us = gov.ctl_set();
        if idle {
            gov.log(format_args!("no input: {}", gov.idle_setting()));
        } else {
            gov.log(format_args!("input: budget {budget_us} us"));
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

fn full(bytes: impl Into<Bytes>) -> BoxedBody {
    Full::new(bytes.into()).map_err(|never| match never {}).boxed()
}

fn plain(status: StatusCode, message: String) -> Response<BoxedBody> {
    let mut response = Response::new(full(message));
    *response.status_mut() = status;
    response.headers_mut().insert(CONTENT_TYPE, "text/plain".parse().unwrap());
    response
}

/// Only publish the worker's count and state. A stopped worker's last heartbeat expires.
fn memory_queue(ctl: &Path) -> Option<(u64, String)> {
    let path = ctl.with_file_name("a3i-memory.json");
    let metadata = path.symlink_metadata().ok()?;
    let mut buf = [0; 4096];
    if !metadata.is_file() || metadata.len() > buf.len() as u64
        || metadata.modified().ok()?.elapsed().ok()? > Duration::from_secs(120)
    {
        return None;
    }
    let n = File::open(path).ok()?.read_at(&mut buf, 0).ok()?;
    let queue: Value = serde_json::from_slice(&buf[..n]).ok()?;
    let pending = queue["pending"].as_u64()?;
    let state = queue["state"].as_str()?;
    if !matches!(state, "waiting" | "running" | "held" | "paused" | "idle") {
        return None;
    }
    Some((pending, state.to_string()))
}

/// Lets the jobs that wait for power load their model and use the battery, until none is left.
fn memory_run(gov: &Governor) -> Response<BoxedBody> {
    if gov.power().0 != PowerMode::Battery {
        return plain(StatusCode::CONFLICT, "a3i-governor: nothing waits for power that could run now\n".into());
    }
    gov.power.lock().unwrap_or_else(PoisonError::into_inner).run_now = Some(Instant::now());
    gov.log("background work: run now");
    json_response(json!({"run_now": true}))
}

/// The desktop state, the budgets the governor was given, and what the control block holds now.
/// Reads the block only: a status poll does not write the pattern.
fn status(gov: &Governor) -> Response<BoxedBody> {
    let cfg = &gov.cfg;
    let mut head = [0u8; CTL_SIZE as usize];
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
    let slot_cache = gov.slots.as_ref().map_or(Value::Null, |cache| {
        let mut status = match cache.inventory() {
            Ok((entries, files, bytes)) => json!({"directory":"present","files":files,"bytes":bytes,"entries":entries}),
            Err(e) if e.kind() == io::ErrorKind::NotFound => json!({"directory":"missing","files":0,"bytes":0,"entries":[]}),
            Err(_) => json!({"directory":"unavailable","files":null,"bytes":null,"entries":[]}),
        };
        status["dir"] = json!(cache.dir);
        status["limit_gb"] = json!(cache.limit_gb.load(Ordering::Relaxed));
        status
    });
    let hist: Vec<u64> = (0..CTL_HIST).map(|i| u64_at(CTL_HEAD + 8 * i)).collect();
    let calibration = gov.calibration.as_ref().and_then(|rule| {
        let model = rule.model()?;
        Some(format!(",\"calibration\":{{\"model\":\"{model}\",\"budget_us\":{CALIBRATED_BUDGET_US},\"profile_sha256\":\"{}\"}}",
                     rule.profile_sha256))
    }).unwrap_or_default();
    let (mode, why) = gov.power();
    let queue = memory_queue(&cfg.ctl).map(|(pending, state)| {
        if pending == 0 {
            gov.power.lock().unwrap_or_else(PoisonError::into_inner).run_now = None;
        }
        format!(",\"memory_queue\":{{\"pending\":{pending},\"state\":\"{state}\"}}")
    }).unwrap_or_default();
    let power = {
        let power = gov.power.lock().unwrap_or_else(PoisonError::into_inner);
        json!({"mode": match mode { PowerMode::Mains => "mains", PowerMode::Battery => "battery", PowerMode::Low => "low" },
               "why": why, "unplugged": power.unplugged, "run_now": power.run_now.is_some(),
               "allowance_s": POWER_ALLOWANCE.saturating_sub(power.spent).as_secs()})
    };
    let body = format!(
        "{{\"background_supported\":true{queue},\"power\":{power},\"desktop\":\"{desktop}\",\"budget_us\":{},\"gap_us\":{},\"idle_s\":{},\"idle_budget_us\":{},\
         \"pace\":{{\"budget_us\":{},\"gap_us\":{},\"flags\":{},\"submits\":{},\"busy_us\":{},\"idle_us\":{},\"max_us\":{},\
         \"hist\":{}}},\"slot_cache\":{slot_cache}{calibration}}}\n",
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
        json!(hist),
    );
    let mut response = plain(StatusCode::OK, body);
    response.headers_mut().insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
    response
}

/// The completions after `?since=<id>` (all that are kept without it), and the newest id, which
/// the next poll gives as `since`.
fn requests(gov: &Governor, uri: &Uri) -> Response<BoxedBody> {
    let since = query_param(uri, "since").and_then(|s| s.parse::<u64>().ok()).unwrap_or(0);
    let requests = gov.requests.lock().unwrap_or_else(PoisonError::into_inner);
    let after: Vec<&Value> = requests.kept.iter().filter(|r| r["id"].as_u64().is_some_and(|id| id > since)).collect();
    let active: Vec<Value> = requests.active.values().map(|flight| {
        let mut row = flight.row.clone();
        row["final"] = Value::Bool(false);
        row["wall_ms"] = json!(millis(flight.started));
        row
    }).collect();
    json_response(json!({"instance":gov.instance, "last": requests.last, "requests": after,
                         "active":active, "memory":requests.memory, "events":requests.events}))
}

/// The completion in flight or the last one: with `?id=` its id, the answer from byte `offset`
/// on; for another id, or none, its prompt too and the answer from the start.
fn live(gov: &Governor, uri: &Uri) -> Response<BoxedBody> {
    if !gov.cfg.texts {
        return plain(StatusCode::NOT_FOUND, "a3i-governor: no texts are kept (--no-texts)\n".into());
    }
    let seen = query_param(uri, "id").and_then(|s| s.parse::<u64>().ok());
    let offset = query_param(uri, "offset").and_then(|s| s.parse::<usize>().ok()).unwrap_or(0);
    let live = gov.live.lock().unwrap_or_else(PoisonError::into_inner);
    let mut out = json!({"id": live.id, "path": live.path, "t": live.t, "done": live.done, "offset": live.answer.len()});
    let from = if seen == Some(live.id) && live.answer.is_char_boundary(offset) {
        offset
    } else {
        let mut end = live.prompt.len().min(LIVE_PROMPT_MAX);
        while !live.prompt.is_char_boundary(end) {
            end -= 1;
        }
        out["prompt"] = json!(&live.prompt[..end]);
        out["prompt_chars"] = json!(live.prompt.chars().count());
        0
    };
    out["said"] = json!(&live.answer[from..]);
    json_response(out)
}

fn gpu(gov: &Governor) -> Response<BoxedBody> {
    let Some(gpu) = &gov.gpu else {
        return plain(StatusCode::NOT_FOUND, "a3i-governor: the asahi driver of this kernel has no gpu_stats\n".into());
    };
    match gpu.summary() {
        Ok(summary) => json_response(summary),
        Err(e) => plain(StatusCode::INTERNAL_SERVER_ERROR, format!("a3i-governor: {}: {e}\n", gpu.path.display())),
    }
}

fn page(html: &'static str) -> Response<BoxedBody> {
    let mut response = Response::new(full(html));
    response.headers_mut().insert(CONTENT_TYPE, HeaderValue::from_static("text/html; charset=utf-8"));
    response
}

fn json_response(value: Value) -> Response<BoxedBody> {
    let mut response = plain(StatusCode::OK, format!("{value}\n"));
    response.headers_mut().insert(CONTENT_TYPE, HeaderValue::from_static("application/json"));
    response
}

/// What `/a3i/slots` is asked to do.
enum SlotsAction {
    Save,
    Clear,
    Limit(Request<Incoming>),
}

async fn slots(gov: &Governor, action: SlotsAction) -> Response<BoxedBody> {
    let Some(cache) = &gov.slots else {
        return plain(StatusCode::NOT_FOUND, "a3i-governor: no slot cache (--slot-dir)\n".into());
    };
    let result = match action {
        SlotsAction::Save => return json_response(cache.save_loaded(gov).await),
        SlotsAction::Clear => cache.clear(gov).await.map(|removed| json!({"removed": removed})),
        SlotsAction::Limit(request) => {
            let gb = match request.into_body().collect().await {
                Ok(body) => serde_json::from_slice::<Value>(&body.to_bytes()).ok().and_then(|v| v["gb"].as_u64()),
                Err(_) => None,
            };
            let Some(gb) = gb.filter(|&gb| gb <= SLOTS_MAX_GB) else {
                return plain(StatusCode::BAD_REQUEST, format!("a3i-governor: want {{\"gb\": 0 to {SLOTS_MAX_GB}}}\n"));
            };
            cache.set_limit(gov, gb).await.map(|dropped| json!({"limit_gb": gb, "dropped": dropped}))
        }
    };
    match result {
        Ok(answer) => json_response(answer),
        Err(e) => plain(StatusCode::INTERNAL_SERVER_ERROR, format!("a3i-governor: {}: {e}\n", cache.dir.display())),
    }
}

async fn forward(gov: Arc<Governor>, request: Request<Incoming>) -> Result<Response<BoxedBody>, Infallible> {
    match (request.method(), request.uri().path()) {
        (&Method::GET, STATUS_PATH) => return Ok(status(&gov)),
        (&Method::GET, CHAT_PATH) => return Ok(page(CHAT_PAGE)),
        (&Method::GET, DASHBOARD_PATH) => return Ok(page(DASHBOARD_PAGE)),
        (&Method::GET, REQUESTS_PATH) => return Ok(requests(&gov, request.uri())),
        (&Method::GET, LIVE_PATH) => return Ok(live(&gov, request.uri())),
        (&Method::GET, GPU_PATH) => return Ok(gpu(&gov)),
        (&Method::POST, SLOTS_SAVE_PATH) => return Ok(slots(&gov, SlotsAction::Save).await),
        (&Method::POST, SLOTS_LIMIT_PATH) => return Ok(slots(&gov, SlotsAction::Limit(request)).await),
        (&Method::POST, MEMORY_RUN_PATH) => return Ok(memory_run(&gov)),
        (&Method::DELETE, SLOTS_PATH) => return Ok(slots(&gov, SlotsAction::Clear).await),
        _ => {}
    }
    let started = Instant::now();
    let (mut parts, body) = request.into_parts();
    let mut body = body.boxed();

    // A new worker can replace or reset the block. With a rule, wait for the completion's
    // model before writing (Observation::start); all other requests reapply the current choice.
    let watch = parts.method == Method::POST && completion_path(parts.uri.path());
    if !watch || gov.calibration.is_none() {
        gov.ctl_set();
    }

    // The router takes the model from a POST's JSON body and from a GET's query. With
    // `autoload=false` it loads nothing (the panel widget polls `/slots` so), so nothing is saved for
    // it either, and nothing restored: a restore would load the model.
    let autoload = query_param(&parts.uri, "autoload").is_none_or(|a| a == "true" || a == "1");
    let enabled = gov.slots.as_ref().filter(|cache| cache.on());
    let cache = enabled.filter(|_| autoload);
    let background = watch && parts.headers.remove("x-a3i-priority")
        .is_some_and(|value| value.as_bytes().eq_ignore_ascii_case(b"background"));
    let query_model = (parts.method == Method::GET && autoload).then(|| query_param(&parts.uri, "model")).flatten();
    // Count even slow uploads and failed requests. Metadata polls never reserve the worker.
    let mut permit = if parts.method == Method::POST || query_model.is_some() {
        let Some(permit) = Permit::enter(&gov, background) else { return Ok(deferred(None)) };
        Some(permit)
    } else {
        None
    };
    // The original bytes go upstream. Only the optional text view retains the prompt.
    let mut sent = None;
    let model_change = matches!(parts.uri.path(), "/models/load" | "/models/unload");
    if parts.method == Method::POST && (cache.is_some() || watch || model_change) {
        let bytes = match body.collect().await {
            Ok(collected) => collected.to_bytes(),
            Err(e) => return Ok(plain(StatusCode::BAD_REQUEST, format!("a3i-governor: request body: {e}\n"))),
        };
        sent = serde_json::from_slice::<Value>(&bytes).ok();
        body = full(bytes);
    }
    let payload = sent.as_ref().unwrap_or(&Value::Null);
    if let Some(permit) = &mut permit && permit.background && let Err(held) = permit.admit(payload).await {
        return Ok(deferred(held));
    }
    let watch = watch.then(|| Observation::start(gov.clone(), parts.uri.path(), &parts.headers,
                                                 payload, started, background));
    let id = watch.as_ref().map(|obs| obs.id);
    parts.headers.remove("x-a3i-session");
    let mut disk_restore = if enabled.is_some() { "skipped" } else { "disabled" };
    if let Some(cache) = cache && let Some(name) = query_model.as_deref().or_else(|| payload["model"].as_str()) {
        disk_restore = cache.before(&gov, &parts.method, parts.uri.path(), name, id).await;
        // A restore can load a worker before the actual request is dispatched.
        gov.ctl_reassess();
    }
    if let Some(id) = id {
        gov.update(id, |f| f.row["disk_restore"] = json!(disk_restore));
    }
    if model_change && let Some(model) = sent.as_ref().and_then(|s| s["model"].as_str()) {
        gov.requests.lock().unwrap_or_else(PoisonError::into_inner).memory.retain(|m| m["model"] != model);
    }
    drop(sent);
    gov.phase(id, "dispatching");
    gov.tag(id, &mut parts.headers);
    let target = parts.uri.path_and_query().map_or("/", |t| t.as_str());
    let Ok(uri) = format!("{}{target}", gov.cfg.upstream).parse::<Uri>() else {
        return Ok(plain(StatusCode::BAD_REQUEST, "a3i-governor: bad request target\n".into()));
    };
    parts.uri = uri;
    parts.version = Version::HTTP_11;
    strip_hop_headers(&mut parts.headers);
    parts.headers.remove(HOST);

    match gov.client.request(Request::from_parts(parts, body)).await {
        Ok(mut response) => {
            strip_hop_headers(response.headers_mut());
            match permit {
                Some(permit) => Ok(response.map(|body| Watched::new(watch, body.boxed(), permit).boxed())),
                None => Ok(response.map(BodyExt::boxed)),
            }
        }
        Err(e) => {
            if let Some(obs) = &watch && obs.texts {
                let id = obs.id;
                gov.live_said(id, &format!("(no answer: {e})"), false);
            }
            Ok(plain(StatusCode::BAD_GATEWAY, format!("a3i-governor: {}: {e}\n", gov.cfg.upstream)))
        }
    }
}

/// The installed units share a private runtime directory. Never unlink a regular file
/// or another governor's live endpoint. A stopped process can leave a stale socket.
fn event_socket() -> io::Result<Option<AsyncFd<UnixDatagram>>> {
    let Some(path) = std::env::var_os("A3I_EVENTS") else { return Ok(None) };
    if std::fs::symlink_metadata(&path).is_ok_and(|m| m.file_type().is_socket())
        && UnixDatagram::unbound()?.connect(&path).is_err_and(|e| e.kind() == io::ErrorKind::ConnectionRefused)
    {
        std::fs::remove_file(&path)?;
    }
    let socket = UnixDatagram::bind(&path)?;
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o600))?;
    socket.set_nonblocking(true)?;
    // SAFETY: AsyncFd owns the socket and its descriptor stays open until it is dropped.
    Ok(Some(unsafe { AsyncFd::register_with_interest(socket, Interest::READABLE) }?))
}

async fn observe_server(gov: Arc<Governor>) -> io::Result<()> {
    if let Some(socket) = &gov.events {
        loop {
            let mut ready = socket.readable().await?;
            ready.clear_ready();
            gov.drain_events();
        }
    }
    Ok(())
}

async fn run(cfg: Config) -> Result<(), BoxError> {
    // What was in the block before; put back on the way out.
    let found = ctl_read(&cfg.ctl).map_err(|e| format!("{}: {e}", cfg.ctl.display()))?;
    let listener = TcpListener::bind(cfg.listen).await.map_err(|e| format!("{}: {e}", cfg.listen))?;
    let mut connector = HttpConnector::new();
    connector.set_nodelay(true);
    let slots = cfg.slots.as_ref().map(|(dir, gb)| SlotCache {
        dir: dir.clone(),
        limit_gb: AtomicU64::new(*gb),
        checked: tokio::sync::Mutex::new(HashSet::new()),
        names: Mutex::new(HashMap::new()),
    });
    let gov = Arc::new(Governor {
        calibration: std::env::var("A3I_CALIBRATION").ok().and_then(|sha| Calibration::new(&cfg.ctl, sha)),
        stopped: AtomicBool::new(false),
        client: Client::builder(TokioExecutor::new()).build(connector),
        started: Instant::now(),
        user_idle: AtomicBool::new(false),
        idle_watching: AtomicBool::new(false),
        slots,
        admission: Mutex::new(Admission::new()),
        power: Mutex::new(Power::default()),
        requests: Mutex::new(Requests::default()),
        instance: (now() * 1e6) as u64,
        events: event_socket()?,
        live: Mutex::new(Live::default()),
        gpu: Gpu::find(),
        cfg,
    });
    let paced = pattern(gov.cfg.budget_us, gov.cfg.gap_us);
    ctl_write(&gov.cfg.ctl, &paced).map_err(|e| format!("{}: {e}", gov.cfg.ctl.display()))?;
    gov.log(format_args!("listening on {}, upstream {}, control {}", gov.cfg.listen, gov.cfg.upstream, gov.cfg.ctl.display()));
    if let Some(cache) = &gov.slots {
        // Failure of an optional cache must not take the proxy down.
        let mut dropped = Vec::new();
        if cache.on() {
            match cache.prepare(&gov).and_then(|()| slot_remove(&cache.dir, &[".part"]))
                .and_then(|_| slot_evict(&cache.dir, cache.limit()))
            {
                Ok(files) => dropped = files,
                Err(e) => {
                    gov.log(format_args!("slot cache: {}: {e}", cache.dir.display()));
                    gov.disk_event(json!({"action":"unavailable"}));
                }
            }
        }
        gov.log(format_args!("slot cache: {}", cache.setting()));
        let gov = gov.clone();
        tokio::spawn(async move {
            if let Some(cache) = &gov.slots {
                let _ = cache.models(&gov).await;
                for file in dropped {
                    cache.dropped(&gov, &file);
                }
            }
        });
    }
    if gov.events.is_some() {
        let gov = gov.clone();
        tokio::spawn(async move {
            if let Err(e) = observe_server(gov.clone()).await {
                gov.log(format_args!("server observations stopped: {e}"));
            }
        });
    }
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
                    let budget_us = gov.ctl_set();
                    gov.log(format_args!("compositor lost, budget {budget_us} us: {e}"));
                });
            }
            Err(e) => gov.log(format_args!("no idle detection, default budget {} us: {e}", gov.cfg.budget_us)),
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
    if let Some(cache) = &gov.slots
        && tokio::time::timeout(STOP_SAVE, cache.save_loaded(&gov)).await.is_err()
    {
        gov.log(format_args!("slot cache: not saved within {} s of the stop", STOP_SAVE.as_secs()));
    }
    gov.stopped.store(true, Ordering::Relaxed);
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

#[cfg(test)]
mod tests {
    use super::*;

    async fn read_status(gov: &Governor) -> Value {
        let body = status(gov).into_body().collect().await.unwrap().to_bytes();
        serde_json::from_slice(&body).unwrap()
    }

    // No listener, upstream traffic, Wayland, or user runtime directory.
    fn test_governor(ctl: PathBuf, calibration: Option<Calibration>, texts: bool) -> Arc<Governor> {
        Arc::new(Governor {
            calibration,
            stopped: AtomicBool::new(false),
            cfg: Config {
                ctl, listen: "127.0.0.1:0".parse().unwrap(), upstream: String::new(),
                budget_us: 8000, gap_us: 10, idle_ms: 1000, idle_budget_us: 16000, slots: None, texts,
                power_supplies: PathBuf::new(), power_profile: PathBuf::new(),
            },
            client: Client::builder(TokioExecutor::new()).build(HttpConnector::new()),
            started: Instant::now(),
            user_idle: AtomicBool::new(false),
            idle_watching: AtomicBool::new(false),
            slots: None,
            admission: Mutex::new(Admission::new()),
            power: Mutex::new(Power::default()),
            requests: Mutex::new(Requests::default()),
            instance: 0,
            events: None,
            live: Mutex::new(Live::default()),
            gpu: None,
        })
    }

    #[test]
    fn background_requires_a_stable_snapshot() {
        let mut models = json!({"data":[
            {"id":"a", "aliases":["alias"], "status":{"value":"loaded"}},
            {"id":"b", "status":{"value":"unloaded"}}
        ]});
        assert_eq!(model_target(&models, "a"), Some(Target::Resident));
        assert_eq!(model_target(&models, "alias"), Some(Target::Resident));
        assert_eq!(model_target(&models, "b"), Some(Target::Replace));
        assert_eq!(model_target(&models, "missing"), None);
        models["data"][0]["status"]["value"] = json!("sleeping");
        assert_eq!(model_target(&models, "a"), Some(Target::Load));
        models["data"][0]["status"]["value"] = json!("unloaded");
        assert_eq!(model_target(&models, "b"), Some(Target::Load));
        for status in [json!("loading"), json!("unknown"), Value::Null] {
            models["data"][0]["status"]["value"] = status;
            assert_eq!(model_target(&models, "b"), None);
        }
    }

    #[test]
    fn power_modes_do_not_flap_and_the_allowance_lasts_a_spell() {
        let start = Instant::now();
        let at = |s| start + Duration::from_secs(s);
        let on = |mains, charge| Supplies { mains, battery: true, charge, saver: false };
        let mut power = Power::default();
        assert_eq!(power.update(&on(true, Some(52)), start).0, PowerMode::Mains);
        assert!(power.allows(Target::Replace));

        assert_eq!(power.update(&on(false, Some(52)), at(1)), (PowerMode::Battery, Some("unplugged")));
        assert!(power.allows(Target::Resident) && !power.allows(Target::Load) && !power.allows(Target::Replace));
        power.spent = POWER_ALLOWANCE;
        assert!(!power.allows(Target::Resident));
        // A loose plug neither counts as mains nor renews the allowance.
        for s in [10, 100, 129] {
            assert_eq!(power.update(&on(true, Some(52)), at(s)).0, PowerMode::Battery);
        }
        power.update(&on(false, Some(52)), at(129));
        assert_eq!(power.update(&on(true, Some(52)), at(140)).0, PowerMode::Battery);
        assert_eq!(power.update(&on(true, Some(52)), at(259)).0, PowerMode::Battery);
        assert_eq!(power.update(&on(true, Some(52)), at(260)).0, PowerMode::Mains);
        assert_eq!(power.spent, Duration::ZERO);

        // Run now loads a model on battery, not with little charge, and ends with the spell.
        power.update(&on(false, Some(30)), at(300));
        power.run_now = Some(at(300));
        assert!(power.allows(Target::Replace));
        for (charge, low) in [(20, false), (19, true), (20, true), (24, true), (25, false)] {
            assert_eq!(power.update(&on(true, Some(charge)), at(301)).0 == PowerMode::Low, low, "{charge}");
        }
        assert!(power.run_now.is_none());
        assert_eq!(power.update(&on(true, Some(19)), at(900)), (PowerMode::Low, Some("charge")));
        assert!(!power.allows(Target::Resident));

        let mut power = Power::default();
        let saver = |mains| Supplies { saver: true, ..on(mains, Some(80)) };
        assert_eq!(power.update(&saver(true), start), (PowerMode::Battery, Some("saver")));
        assert_eq!(power.update(&saver(false), start), (PowerMode::Low, Some("saver")));
        assert_eq!(Power::default().update(&on(true, None), start).0, PowerMode::Battery);
        let none = Supplies { mains: false, battery: false, charge: None, saver: true };
        assert_eq!(Power::default().update(&none, start).0, PowerMode::Mains);
    }

    #[tokio::test(flavor = "current_thread")]
    async fn background_yields_through_cancel_and_rejects_stale_lookup() {
        let gov = test_governor(PathBuf::new(), None, true);
        let pending = Permit::enter(&gov, true).unwrap();
        assert!(Permit::enter(&gov, true).is_none());
        let manual = Permit::enter(&gov, false).unwrap();
        let stream = Watched::new(None, full("still loading"), manual);
        let failed = Permit::enter(&gov, false).unwrap();
        drop(failed);
        drop(stream);
        {
            let state = gov.admission.lock().unwrap();
            assert!(!state.allows(pending.generation, false, state.last_end));
        }
        drop(pending);
        let permit = Permit::enter(&gov, false).unwrap();
        let obs = Observation::start(gov.clone(), "/completion", &HeaderMap::new(),
                                     &json!({"prompt":"public"}), Instant::now(), false);
        let stream = Watched::new(Some(obs), full("in progress"), permit);
        assert!(Permit::enter(&gov, true).is_none());
        drop(stream);
        let permit = Permit::enter(&gov, true).unwrap();
        {
            let state = gov.admission.lock().unwrap();
            let end = state.last_end;
            assert!(state.allows(permit.generation, false, end));
            assert!(!state.allows(permit.generation, true, end + Duration::from_secs(299)));
            assert!(state.allows(permit.generation, true, end + Duration::from_secs(300)));
        }
        let obs = Observation::start(gov.clone(), "/completion", &HeaderMap::new(),
                                     &json!({"prompt":"private"}), Instant::now(), true);
        let stream = Watched::new(Some(obs), full("data: {\"content\":\"private\"}\n"), permit);
        assert!(Permit::enter(&gov, true).is_none());
        stream.collect().await.unwrap();
        let live = gov.live.lock().unwrap();
        assert_eq!(live.prompt, "public");
        assert!(live.answer.is_empty());
    }

    #[tokio::test(flavor = "current_thread")]
    async fn background_status_only_publishes_fresh_queue_counts() {
        let dir = std::env::current_exe().unwrap().with_extension(format!("queue-{}", std::process::id()));
        DirBuilder::new().mode(0o700).create(&dir).unwrap();
        let gov = test_governor(dir.join("pace"), None, false);
        let path = dir.join("a3i-memory.json");
        let status = read_status(&gov).await;
        assert_eq!(status["background_supported"], true);
        assert!(status.get("memory_queue").is_none());
        for invalid in [r#"{"pending":-1,"state":"waiting"}"#, r#"{"pending":1,"state":"private"}"#, "{"] {
            std::fs::write(&path, invalid).unwrap();
            assert!(read_status(&gov).await.get("memory_queue").is_none());
        }
        std::fs::write(&path, r#"{"pending":1,"state":"held","path":"private"}"#).unwrap();
        assert_eq!(read_status(&gov).await["memory_queue"], json!({"pending":1,"state":"held"}));
        File::open(&path).unwrap().set_modified(UNIX_EPOCH).unwrap();
        assert!(read_status(&gov).await.get("memory_queue").is_none());
        std::fs::remove_dir_all(dir).unwrap();
    }

    #[tokio::test(flavor = "current_thread")]
    async fn budget_follows_receipt_and_all_active_completions() {
        let dir = std::env::current_exe().unwrap().with_extension(format!("budget-{}", std::process::id()));
        DirBuilder::new().mode(0o700).create(&dir).unwrap();
        let ctl = dir.join("pace");
        let preset = dir.join("a3i-models.ini");
        let model = "Inkling-2-Mini-GGUF";
        let sha = "a".repeat(64);
        let line = format!("; a3i-calibration {sha} budget_us=3000 {model}");
        assert!(Calibration::new(&ctl, sha.to_uppercase()).is_none());
        assert!(Calibration::new(&ctl, "a".repeat(63)).is_none());
        let calibration = Calibration::new(&ctl, sha.clone());
        let gov = test_governor(ctl, calibration, false);
        let watch = |body: Value| Observation::start(gov.clone(), "/completion", &HeaderMap::new(), &body, Instant::now(), false);
        let expect = |budget, gap| assert_eq!(ctl_read(&gov.cfg.ctl).unwrap(), pattern(budget, gap));

        let first = watch(json!({"model": model}));
        expect(8000, 10);
        for bad in [line.clone(), format!("\n{line}\n"), format!("{line} \n"),
                    format!("{line}\n").replace("3000", "4000"), format!("{line}\n").replace(model, "alias")] {
            std::fs::write(&preset, bad).unwrap();
            gov.ctl_set();
            expect(8000, 10);
        }
        std::fs::write(&preset, format!("{line}\n[{model}]\n")).unwrap();
        let second = watch(json!({"model": model}));
        expect(3000, 10);
        drop(first);
        expect(3000, 10);
        let status = read_status(&gov).await;
        assert_eq!(status["calibration"], json!({"model":model, "budget_us":3000, "profile_sha256":sha}));
        assert_eq!(status["budget_us"], 8000);
        assert_eq!(status["pace"]["budget_us"], 3000);

        for body in [json!({}), json!({"model":"Qwen4-35B-A3B-GGUF"}), json!({"model":model.to_lowercase()})] {
            let other = watch(body);
            expect(8000, 10);
            drop(other); // Cancelled without timings.
            expect(3000, 10);
        }
        gov.user_idle.store(true, Ordering::Relaxed);
        gov.ctl_set();
        drop(watch(json!({"model": model})));
        expect(16000, 0);
        gov.user_idle.store(false, Ordering::Relaxed);
        gov.ctl_set();
        expect(3000, 10);
        std::fs::remove_file(&gov.cfg.ctl).unwrap();
        gov.ctl_set(); // A forwarded metadata request after a worker reset.
        expect(3000, 10);
        drop(second);
        expect(8000, 10);

        std::fs::write(&preset, format!("{line}\n").replace(&sha, &"b".repeat(64))).unwrap();
        let stale = watch(json!({"model": model}));
        expect(8000, 10);
        assert!(read_status(&gov).await.get("calibration").is_none());
        drop(stale);
        std::fs::remove_dir_all(dir).unwrap();
    }
}
