import argparse
import random
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

DEFAULT_BASE_URL = "http://127.0.0.1:8003"

# Phases: (duration_sec, rps, slow_ratio, error_503_ratio)
WORKLOAD_PHASES = (
    (20, 4.0, 0.02, 0.02),   # Phase 1: Healthy baseline
    (45, 10.0, 0.45, 0.15),  # Phase 2: Spike + high p95 latency (>250ms) + 503 errors
    (30, 6.5, 0.05, 0.05),   # Phase 3: Recovery
    (25, 4.5, 0.02, 0.02),   # Phase 4: Cooldown
)


def send_order_request(base_url: str, order_id: int) -> int:
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(f"{base_url}/api/orders/{order_id}", timeout=3.0) as resp:
            return resp.status
    except HTTPError as err:
        with err:
            return err.code


def run_workload(base_url: str, total_seconds: int, seed: int = 2026) -> Counter:
    rng = random.Random(seed)
    deadline = time.monotonic() + total_seconds
    status_counts: Counter = Counter()

    with ThreadPoolExecutor(max_workers=8) as executor:
        while time.monotonic() < deadline:
            for phase_sec, rps, slow_share, err_share in WORKLOAD_PHASES:
                phase_stop = min(time.monotonic() + phase_sec, deadline)
                futures = []
                next_tick = time.monotonic()
                fast_share = max(0.0, 1.0 - slow_share - err_share)

                while next_tick < phase_stop:
                    sleep_time = next_tick - time.monotonic()
                    if sleep_time > 0:
                        time.sleep(sleep_time)
                    oid = rng.choices((1, 2, 3), weights=(fast_share, slow_share, err_share))[0]
                    futures.append(executor.submit(send_order_request, base_url, oid))
                    next_tick += 1.0 / rps

                status_counts.update(f.result() for f in futures)
                if time.monotonic() >= deadline:
                    break

    print(
        f"Completed {sum(status_counts.values())} requests -> "
        f"{dict(sorted(status_counts.items()))}"
    )
    return status_counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate multi-phase RED workload against Flask Orders API"
    )
    parser.add_argument("--url", default=DEFAULT_BASE_URL, help="Base URL of Flask API")
    parser.add_argument("--seconds", type=int, default=120, help="Total run duration (1..3600)")
    parsed = parser.parse_args()
    if not (1 <= parsed.seconds <= 3600):
        parser.error("--seconds must be between 1 and 3600")
    run_workload(parsed.url.rstrip("/"), parsed.seconds)
