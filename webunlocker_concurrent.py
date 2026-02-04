import csv
import math
import random
import threading
import time
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

# ================== 配置区域 ==================
# 需要随机请求的 URL 列表（无需命令行传入）
URLS = [
    "https://claude.ai/",
    "https://pace.coe.int/en/aplist/committees/9/commission-des-questions-politiques-et-de-la-democratie",
    "https://www.hltv.org/stats/matches/performance/mapstatsid/189697/spirit-vs-faze",
    "https://openloot.com/",
    "https://vstat.info/pmc.ncbi.nlm.nih.gov",
]

# 并发数量（默认值，可通过命令行参数覆盖，支持一次传多个并发依次执行）
CONCURRENCY_LIST = [10]

# 每个并发配置下的请求总数（可通过命令行参数覆盖）
TOTAL_REQUESTS = 100

# 结果输出目录
OUTPUT_DIR = Path("webunlocker_results")

# Web Unlocker 接口配置
BASE_HOST = "webunlocker.thordata.com"
AUTHORIZATION = "Bearer e75dec18487d038d55b8f6995e3c5f4b"

# Browser 解锁器配置
BROWSER_WS_ENDPOINT = "wss://td-customer-hXmAeb84tq6Np:iYJhWFrXHFsQ@ws-browser.thordata.com"
GOTO_TIMEOUT_MS = 60000
# =============================================


def do_request(url: str) -> Dict[str, Any]:
    start = time.perf_counter()
    started_at = datetime.now().isoformat()
    http_status: Any = "n/a"
    payload_status: Any = "n/a"
    payload_error_code: Any = ""
    error_notes = ""
    success = False
    html_content = ""
    response_time = 0.0

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(BROWSER_WS_ENDPOINT)
            page = browser.new_page()
            try:
                response = page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=GOTO_TIMEOUT_MS,
                )
                html_content = page.content()
                http_status = response.status if response else "n/a"
                response_time = time.perf_counter() - start
            finally:
                page.close()
                browser.close()
    except PlaywrightTimeoutError as exc:
        response_time = time.perf_counter() - start
        error_notes = f"Timeout: {exc}"
        payload_error_code = "timeout"
        return {
            "请求时间": started_at,
            "请求URL": url,
            "响应时间(s)": round(response_time, 4),
            "接口状态码": http_status,
            "响应内容状态码": payload_status,
            "是否成功": False,
            "接口错误码": "timeout",
            "响应内容错误码": payload_error_code,
            "错误备注": error_notes,
            "响应文件大小(KB)": 0.0,
        }
    except Exception as exc:
        response_time = time.perf_counter() - start
        error_notes = f"Interface error: {exc}"
        payload_error_code = ""
        return {
            "请求时间": started_at,
            "请求URL": url,
            "响应时间(s)": round(response_time, 4),
            "接口状态码": http_status,
            "响应内容状态码": payload_status,
            "是否成功": False,
            "接口错误码": "interface_error",
            "响应内容错误码": payload_error_code,
            "错误备注": error_notes,
            "响应文件大小(KB)": 0.0,
        }

    response_size_kb = (
        len(html_content.encode("utf-8")) / 1024 if html_content else 0.0
    )

    if html_content and response_size_kb >= 2.0:
        success = True
        payload_status = 200
    else:
        if not html_content:
            payload_error_code = "empty_content"
            error_notes = "Payload error: html is empty"
        elif response_size_kb < 2.0:
            payload_error_code = "response_too_small"
            error_notes = "Payload error: response size < 2KB"

    interface_error_code = "" if http_status == 200 else http_status
    return {
        "请求时间": started_at,
        "请求URL": url,
        "响应时间(s)": round(response_time, 4),
        "接口状态码": http_status,
        "响应内容状态码": payload_status,
        "是否成功": success,
        "接口错误码": "" if success else interface_error_code,
        "响应内容错误码": "" if success else payload_error_code,
        "错误备注": error_notes,
        "响应文件大小(KB)": round(response_size_kb, 4),
    }


def percentile(values: List[float], pct: int) -> float:
    if not values:
        return 0.0
    sorted_values = sorted(values)
    idx = math.ceil(len(sorted_values) * pct / 100) - 1
    idx = max(0, min(idx, len(sorted_values) - 1))
    return round(sorted_values[idx], 4)


def save_csv(path: Path, rows: List[Dict[str, Any]], headers: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def run(concurrency: int, total_requests: int, urls: List[str]) -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []
    lock = threading.Lock()

    def worker_task() -> None:
        url = random.choice(urls)
        result = do_request(url)
        with lock:
            results.append(result)

    exec_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(worker_task) for _ in range(total_requests)]
        for future in as_completed(futures):
            future.result()
    exec_end = time.perf_counter()
    exec_duration = exec_end - exec_start

    # 写入详细请求结果
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    detail_path = OUTPUT_DIR / f"request_details_c{concurrency}_{timestamp}.csv"
    save_csv(
        detail_path,
        results,
        headers=[
            "请求时间",
            "请求URL",
            "响应时间(s)",
            "接口状态码",
            "响应内容状态码",
            "是否成功",
            "接口错误码",
            "响应内容错误码",
            "错误备注",
            "响应文件大小(KB)",
        ],
    )

    # 统计成功请求
    success_rows = [row for row in results if row.get("是否成功")]
    success_times = [row["响应时间(s)"] for row in success_rows]
    success_sizes = [row["响应文件大小(KB)"] for row in success_rows]

    total = len(results)
    success_count = len(success_rows)
    error_count = total - success_count
    success_rate = (success_count / total) if total else 0.0
    error_rate = 1 - success_rate if total else 0.0
    qps = (total / exec_duration) if exec_duration > 0 else 0.0

    stats_row = {
        "并发数": concurrency,
        "QPS": round(qps, 4),
        "请求总数": total,
        "成功请求数": success_count,
        "错误请求数": error_count,
        "成功率": round(success_rate, 4),
        "错误率": round(error_rate, 4),
        "成功平均响应时间(s)": round(sum(success_times) / success_count, 4) if success_times else 0.0,
        "成功平均响应大小(KB)": round(sum(success_sizes) / success_count, 4) if success_sizes else 0.0,
        "P50响应时间(s)": percentile(success_times, 50),
        "P75响应时间(s)": percentile(success_times, 75),
        "P90响应时间(s)": percentile(success_times, 90),
        "P95响应时间(s)": percentile(success_times, 95),
        "P99响应时间(s)": percentile(success_times, 99),
        "并发完成时间(s)": round(exec_duration, 4),
    }

    stats_path = OUTPUT_DIR / f"request_stats_c{concurrency}_{timestamp}.csv"
    save_csv(
        stats_path,
        [stats_row],
        headers=[
            "并发数",
            "QPS",
            "请求总数",
            "成功请求数",
            "错误请求数",
            "成功率",
            "错误率",
            "成功平均响应时间(s)",
            "成功平均响应大小(KB)",
            "P50响应时间(s)",
            "P75响应时间(s)",
            "P90响应时间(s)",
            "P95响应时间(s)",
            "P99响应时间(s)",
            "并发完成时间(s)",
        ],
    )

    print(f"并发 {concurrency} 完成: 详细请求结果 -> {detail_path}")
    print(f"并发 {concurrency} 完成: 统计结果 -> {stats_path}")

    return {"detail": detail_path, "stats": stats_path, "stats_row": stats_row}


if __name__ == "__main__":
    parser = ArgumentParser(description="Web Unlocker 并发请求脚本")
    parser.add_argument(
        "--concurrency",
        nargs="+",
        type=int,
        help="一个或多个并发值，依次执行（例如: --concurrency 5 10 20）",
    )
    parser.add_argument(
        "--requests",
        type=int,
        default=TOTAL_REQUESTS,
        help="每个并发设置下的请求总数",
    )
    args = parser.parse_args()

    concurrency_values: List[int] = (
        list(args.concurrency) if args.concurrency else list(CONCURRENCY_LIST)
    )
    summary_timestamp = time.strftime("%Y%m%d_%H%M%S")
    summary_rows: List[Dict[str, Any]] = []

    for c in concurrency_values:
        result = run(c, args.requests, URLS)
        summary_rows.append(result["stats_row"])

    if len(summary_rows) > 1:
        summary_path = OUTPUT_DIR / f"request_stats_summary_{summary_timestamp}.csv"
        save_csv(
            summary_path,
            summary_rows,
            headers=[
                "并发数",
                "QPS",
                "请求总数",
                "成功请求数",
                "错误请求数",
                "成功率",
                "错误率",
                "成功平均响应时间(s)",
                "成功平均响应大小(KB)",
                "P50响应时间(s)",
                "P75响应时间(s)",
                "P90响应时间(s)",
                "P95响应时间(s)",
                "P99响应时间(s)",
                "并发完成时间(s)",
            ],
        )
        print(f"汇总统计结果 -> {summary_path}")
