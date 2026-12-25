import os
import subprocess
from loguru import logger
import threading

_exe_path = os.path.join(os.path.dirname(__file__), 'quant_engine_cpp', 'quant_math.exe')
_process = None
_lock = threading.Lock()

import os
import subprocess
import math
from loguru import logger
import threading

_exe_path = os.path.join(os.path.dirname(__file__), 'quant_engine_cpp', 'quant_math.exe')
_process = None
_lock = threading.Lock()

def _python_quant_signal(prices: list[float], window_size: int = 20) -> dict:
    """Fallback pure-Python implementation of the Quant Math Engine."""
    length = len(prices)
    if length < window_size:
        return {"signal": "HOLD", "confidence": 0.0, "z_score": 0.0, "kelly_fraction": 0.0}

    window = prices[length - window_size:]
    mean = sum(window) / window_size
    sum_sq = sum(p * p for p in window)
    variance = (sum_sq / window_size) - (mean * mean)
    stddev = math.sqrt(variance) if variance > 1e-8 else 1e-8

    current_price = prices[-1]
    z_score = (current_price - mean) / stddev
    bb_width = (4 * stddev) / mean

    momentum = 0.0
    if length >= 4:
        momentum = (current_price - prices[length - 4]) / prices[length - 4]

    sig = "HOLD"
    confidence = 0.0

    if z_score <= -2.5 and momentum > -0.01:
        sig = "BUY"
        confidence = min(0.95, abs(z_score) / 4.0)
    elif z_score >= 2.5 and momentum < 0.01:
        sig = "SELL"
        confidence = min(0.95, z_score / 4.0)
    elif z_score <= -1.5 and bb_width < 0.02:
        sig = "BUY"
        confidence = 0.65
    elif z_score >= 1.5 and bb_width < 0.02:
        sig = "SELL"
        confidence = 0.65

    kelly_fraction = 0.0
    if sig != "HOLD" and confidence > 0.5:
        W = confidence
        kelly = W - ((1.0 - W) / 1.0)
        half_kelly = kelly / 2.0
        if half_kelly < 0.01:
            half_kelly = 0.01
        elif half_kelly > 0.08:
            half_kelly = 0.08
        if bb_width > 0.03:
            half_kelly *= 0.5
        kelly_fraction = half_kelly

    return {
        "signal": sig,
        "confidence": confidence,
        "z_score": z_score,
        "kelly_fraction": kelly_fraction
    }

if os.path.exists(_exe_path):
    try:
        _process = subprocess.Popen(
            [_exe_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        logger.info("✅ C++ Quant Strategy Microservice spawned successfully.")
    except Exception as e:
        logger.warning(f"⚠️ C++ Quant Math binary could not be spawned ({e}); utilizing Python fallback engine.")
else:
    logger.info("ℹ️ C++ binary not found; utilizing Python fallback engine.")

def get_quant_signal(prices: list[float], window_size: int = 20) -> dict:
    """
    Calls the C++ Strategy microservice, falling back to pure-Python computation.
    Returns:
        dict: {"signal": "BUY"|"SELL"|"HOLD", "confidence": float, "z_score": float, "kelly_fraction": float}
    """
    global _process
    length = len(prices)
    if length < window_size:
        return {"signal": "HOLD", "confidence": 0.0, "z_score": 0.0, "kelly_fraction": 0.0}
        
    if _process:
        with _lock:
            try:
                # Send prices array to C++ engine
                payload = " ".join(map(str, prices)) + "\n"
                _process.stdin.write(payload)
                _process.stdin.flush()
                
                # Receive computed structured response (SIGNAL CONFIDENCE Z_SCORE)
                response = _process.stdout.readline()
                if response:
                    parts = response.strip().split()
                    if len(parts) >= 4:
                        return {
                            "signal": parts[0],
                            "confidence": float(parts[1]),
                            "z_score": float(parts[2]),
                            "kelly_fraction": float(parts[3])
                        }
            except (BrokenPipeError, OSError) as e:
                logger.error(f"Microservice IPC died. Falling back to Python engine: {e}")
                _process = None
            except Exception as e:
                logger.exception(f"Microservice IPC error: {e}")
                
    return _python_quant_signal(prices, window_size)
