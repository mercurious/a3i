"""Inputs shared with offline calibration. Importing these starts no lab instruments.

The parity files are the installer pins, not evidence that a file is installed.
The original Air's second model was not pinned. Its identity stays incomplete.
"""
PREEMPTION = "asahi.debug_flags=281474976710656"
PREEMPT_BIT = 1 << 48


def preempts(cmdline):
    """Whether a kernel command line turns compute preemption on: bit 48 of its last
    asahi.debug_flags, whatever other bits share the number (systemd/a3i-preempt)."""
    flags = [arg.partition("=")[2] for arg in cmdline.split() if arg.startswith("asahi.debug_flags=")]
    try:
        return bool(flags) and bool(int(flags[-1], 0) & PREEMPT_BIT)
    except ValueError:
        return False


CORPUS = "macos/corpus.txt"
PARITY_FILES = {
    "small": [("gemma-4-E4B_q4_0-it.gguf", 5154941280,
               "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee")],
    "mid": [("Inkling-2-Mini-GGUF/Inkling-2-Mini-UD-Q4_K_XL.gguf", 17629760736,
             "e64276656f072e9b2197a61723667cbdb71da66a716ffd966e572c21088f3cd3")],
    "qwen4": [("Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf", 24719106144,
               "df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6"),
              ("Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf", 11520258240,
               "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4")],
}
# Outside the parity table, for bench.py tune and metal.py run (DOSSIER.md §4.54).
EXTRA = {"qwen38": [("Qwen3.8-27B-GGUF/Qwen3.8-27B-UD-Q4_K_XL.gguf", 17659407264,
                     "2a5f3565f39cf885103da591182c1266da64745737b42b452fd3e675369f1211")]}
AIR_QWEN = "Qwen_Qwen3.5-4B-Q4_K_M.gguf"
ACTIVE_BUDGET_US = 8000

# Fixed inputs for the original Air adapter only. New plans require the
# observation on the machine being described.
AIR_GATE = dict(hz=60, loops_2ms=994994, corpus_dir="build-src",
                request_lengths={"small": "small", "qwen": "mid"})

# Gate 2 and parity request lengths: the Air's qwen took the mid request.
PROMPT_CHARS = {"small": 24000, "mid": 12000}
DECODE_TOKENS = {"small": 512, "mid": 192}


def heap_request(visible_bytes):
    """HK_SYSMEM requested by the Air adapter. Not a measured Vulkan limit.
    The installer additionally rounds down to MiB and only sets it below 28 GiB."""
    return visible_bytes * 3 // 4
