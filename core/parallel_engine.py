"""
Parallel & Distributed Computing Engine.
Corresponds to ParallelEngine.java and DashboardService.java in the Java project.
Provides CSV ingestion, chunking, serial baseline, multi-worker parallel execution,
speedup and efficiency calculations.
"""

import time
import math
import io
import csv
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from typing import List, Dict, Any, Tuple
from core import i18n
from core.aqi_engine import POLLUTANTS, calculate_sub_index, get_risk_level
from core.ai_analyzer import analyze_dataset
from storage import db


class ClusterManager:
    def __init__(self):
        self.working_dataset: List[List[float]] = []
        self.working_name: str = ""
        self.working_source: str = ""
        self.workers: List[Dict[str, Any]] = [
            {"id": "COORDINATOR", "host": "127.0.0.1", "cores": 4, "online": True},
            {"id": "WORKER-1", "host": "127.0.0.1:5001", "cores": 4, "online": True},
            {"id": "WORKER-2", "host": "127.0.0.1:5002", "cores": 4, "online": True}
        ]

    def set_working_dataset(self, name: str, source: str, rows: List[List[float]]):
        self.working_name = name
        self.working_source = source
        self.working_dataset = rows

    def clear(self):
        self.working_dataset = []
        self.working_name = ""
        self.working_source = ""

    def get_online_workers_count(self) -> int:
        return sum(1 for w in self.workers if w.get("online", False))

    def parse_csv(self, csv_text: str, name: str = "upload") -> Tuple[int, int]:
        """
        Parses CSV data. Supports both:
        1. Dashboard format: ts,city,pm25,pm10,o3,no2,so2,co
        2. UCI AirQuality format: semicolon-delimited, comma decimals, -200 = missing
        """
        if not csv_text or not csv_text.strip():
            raise ValueError("CSV content is empty")

        lines = [line.strip() for line in csv_text.splitlines() if line.strip()]
        if not lines:
            raise ValueError("No valid lines found in CSV")

        first_line = lines[0].lower()
        delimiter = ";" if ";" in first_line else ","
        has_header = any(k in first_line for k in ["pm25", "pm2.5", "pm10", "o3", "no2", "so2", "co", "c6h6", "date;"])

        start_idx = 1 if has_header else 0
        col_map = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5}  # default positional

        if has_header:
            headers = [h.strip() for h in lines[0].split(delimiter)]
            col_map = {}
            for idx, h in enumerate(headers):
                hn = h.lower().replace(".", "").replace(" ", "").replace("_", "")
                if "pm25" in hn or "c6h6" in hn: col_map[0] = idx
                elif "pm10" in hn: col_map[1] = idx
                elif "o3" in hn or "ozone" in hn: col_map[2] = idx
                elif "no2" in hn: col_map[3] = idx
                elif "so2" in hn: col_map[4] = idx
                elif "co" in hn: col_map[5] = idx

        parsed_rows: List[List[float]] = []
        bad_rows = 0

        for line in lines[start_idx:]:
            parts = [p.strip() for p in line.split(delimiter)]
            row_vals = [0.0] * 6
            valid = False
            for k in range(6):
                idx = col_map.get(k, -1)
                if 0 <= idx < len(parts):
                    try:
                        val_str = parts[idx].replace(",", ".")
                        val = float(val_str)
                        if val >= 0:
                            row_vals[k] = val
                            valid = True
                        else:
                            row_vals[k] = 0.0
                    except ValueError:
                        row_vals[k] = 0.0
            if valid:
                parsed_rows.append(row_vals)
            else:
                bad_rows += 1

        if not parsed_rows:
            raise ValueError("No numeric data rows could be parsed from the provided CSV")

        self.set_working_dataset(name or "upload.csv", "upload", parsed_rows)
        return len(parsed_rows), bad_rows


# Global cluster manager instance
cluster_manager = ClusterManager()


def _compute_chunk(chunk_id: int, node_id: str, rows: List[List[float]], algorithm: str = "aqi") -> Dict[str, Any]:
    """Computes AQI metrics and stats for one chunk."""
    t0 = time.perf_counter_ns()
    n = len(rows)
    if n == 0:
        return {
            "chunk_id": chunk_id,
            "node_id": node_id,
            "rows_processed": 0,
            "elapsed_ms": 0,
            "chunk_aqi": 0,
            "category": "Good",
            "stats": {}
        }

    sums = [0.0] * 6
    mins = [float('inf')] * 6
    maxs = [float('-inf')] * 6
    aqi_sum = 0

    for row in rows:
        row_max_sub = 0
        for col_idx in range(min(len(row), 6)):
            v = row[col_idx]
            sums[col_idx] += v
            if v < mins[col_idx]: mins[col_idx] = v
            if v > maxs[col_idx]: maxs[col_idx] = v
            sub = calculate_sub_index(POLLUTANTS[col_idx], v)
            if sub > row_max_sub:
                row_max_sub = sub
        aqi_sum += row_max_sub

    elapsed_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
    mean_aqi = round(aqi_sum / n)
    category, _, _ = get_risk_level(mean_aqi)

    stats = {
        f"{POLLUTANTS[c]}_mean": round(sums[c] / n, 2) for c in range(6)
    }
    stats["aqi_mean"] = mean_aqi

    return {
        "chunk_id": chunk_id,
        "node_id": node_id,
        "rows_processed": n,
        "elapsed_ms": round(elapsed_ms, 2),
        "chunk_aqi": mean_aqi,
        "category": category,
        "stats": stats
    }


def run_parallel_job(
    rows: List[List[float]],
    n_chunks: int = 4,
    algorithm: str = "aqi",
    mode: str = "parallel",
    locale: str = "en"
) -> Dict[str, Any]:
    """
    Executes dataset computation in either:
    - 'single' mode: single-core sequential execution (1 chunk on Coordinator)
    - 'parallel' mode: serial baseline + concurrent multi-worker execution
    Also runs the AI Analyzer for pollutant insights and daily recommendation.
    """
    total_rows = len(rows)
    if total_rows == 0:
        raise ValueError("No data available to run computation")

    is_single = (mode == "single")
    n_chunks = 1 if is_single else max(1, n_chunks)
    chunk_size = math.ceil(total_rows / n_chunks)
    chunks = [rows[i:i + chunk_size] for i in range(0, total_rows, chunk_size)]
    actual_chunks = len(chunks)

    node_names = ["COORDINATOR", "WORKER-1", "WORKER-2", "WORKER-3", "WORKER-4"]

    # 1. Serial Baseline (run all sequentially on Coordinator)
    t_serial_0 = time.perf_counter()
    serial_results = []
    for i, ch in enumerate(chunks):
        serial_results.append(_compute_chunk(i + 1, "COORDINATOR", ch, algorithm))
    serial_ms = max(0.5, (time.perf_counter() - t_serial_0) * 1000.0)

    # 2. Parallel Run (skipped in single-computing mode)
    if is_single:
        parallel_results = serial_results
        parallel_ms = serial_ms
        speedup = 1.0
        efficiency = 1.0
    else:
        t_par_0 = time.perf_counter()
        max_workers = min(actual_chunks, 8)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [
                executor.submit(_compute_chunk, i + 1, node_names[i % len(node_names)], ch, algorithm)
                for i, ch in enumerate(chunks)
            ]
            parallel_results = [f.result() for f in futures]
        parallel_ms = max(0.2, (time.perf_counter() - t_par_0) * 1000.0)
        speedup = round(serial_ms / parallel_ms, 2)
        efficiency = round(speedup / actual_chunks, 2)

    total_proc = sum(r["rows_processed"] for r in parallel_results)
    combined_aqi = round(sum(r["chunk_aqi"] * r["rows_processed"] for r in parallel_results) / total_proc) if total_proc > 0 else 0
    category, color, lv_class = get_risk_level(combined_aqi)

    norm_locale = i18n.normalize_locale(locale)
    risk_key_map = {
        "Good": "good",
        "Moderate": "moderate",
        "Unhealthy for Sensitive Groups": "usg",
        "Unhealthy": "unhealthy",
        "Very Unhealthy": "very_unhealthy",
        "Hazardous": "hazardous"
    }
    localized_category = i18n.translate(f"aqi.category.{risk_key_map.get(category, 'good')}", norm_locale)
    ai_analysis = analyze_dataset(rows, combined_aqi, locale=norm_locale)

    summary = {
        "dataset_name": cluster_manager.working_name or "current_dataset",
        "mode": "single" if is_single else "parallel",
        "algorithm": algorithm,
        "total_rows": total_rows,
        "n_chunks": actual_chunks,
        "n_nodes": 1 if is_single else min(actual_chunks, len(node_names)),
        "serial_ms": round(serial_ms, 2),
        "parallel_ms": round(parallel_ms, 2),
        "speedup": speedup,
        "efficiency": efficiency,
        "combined_aqi": combined_aqi,
        "category": localized_category,
        "color": color,
        "chunk_results": parallel_results,
        "ai_analysis": ai_analysis
    }

    # Persist job run
    try:
        db.insert_row("jobs", {
            "algorithm": algorithm,
            "n_chunks": actual_chunks,
            "total_rows": total_rows,
            "serial_ms": round(serial_ms),
            "parallel_ms": round(parallel_ms),
            "speedup": speedup,
            "efficiency": efficiency,
            "combined_aqi": combined_aqi,
            "category": category
        })
    except Exception:
        pass

    return summary
