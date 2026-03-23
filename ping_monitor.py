import argparse
import subprocess
import time
import collections
import re
import sys
import threading
import math

def clear_screen():
    # ANSI escape sequences to clear screen and move cursor to top-left
    sys.stdout.write('\033[2J\033[H')
    sys.stdout.flush()

def scale_value(val, min_val, max_val, height):
    if min_val == max_val:
        return height // 2
    return int((val - min_val) / (max_val - min_val) * (height - 1))

def get_loss_char(loss_pct):
    if loss_pct <= 0:
        return "0"
    elif loss_pct >= 100:
        return "X"
    else:
        val = int(loss_pct / 10)
        return str(val) if val > 0 else "1"

def draw_graph(history, height=10):
    if not history:
        return ["[ No valid data points yet ]"]

    max_cols = 60
    
    chunk_size = len(history) / max_cols
    if chunk_size < 1:
        chunk_size = 1
        num_cols = len(history)
    else:
        num_cols = max_cols
        
    bins = []
    data_list = list(history)
    for i in range(num_cols):
        start = int(i * chunk_size)
        end = int((i + 1) * chunk_size)
        chunk = data_list[start:end]
        if not chunk:
            continue
            
        valid_avgs = [x['avg'] for x in chunk if x['avg'] is not None]
        avg = sum(valid_avgs) / len(valid_avgs) if valid_avgs else None
        loss_pct = sum(x['loss_pct'] for x in chunk) / len(chunk)
        
        bins.append({
            'avg': avg,
            'loss_pct': loss_pct
        })

    valid_avgs = [b['avg'] for b in bins if b['avg'] is not None]
    
    if not valid_avgs:
        return ["[ All packets lost in current window ]"]

    min_val = min(valid_avgs)
    max_val = max(valid_avgs)
    
    if max_val - min_val < 5:
        max_val += 2.5
        min_val = max(0, min_val - 2.5)

    chart = []
    padding_len = max(0, max_cols - len(bins))
    
    for row in range(height - 1, -1, -1):
        current_y_val = min_val + (max_val - min_val) * (row / (height - 1))
        line = f"{current_y_val:6.1f} ms | "
        
        # Add left padding blanks
        line += " " * padding_len
        
        for b in bins:
            loss_char = get_loss_char(b['loss_pct'])
            if b['avg'] is None:
                if row == height - 1:
                    line += loss_char
                else:
                    line += " "
            else:
                scaled = scale_value(b['avg'], min_val, max_val, height)
                if scaled == row:
                    line += loss_char
                elif scaled > row:
                    line += "│"
                else:
                    line += " "
        chart.append(line)
        
    # X-axis
    chart.append(" " * 9 + "└" + "─" * max_cols)
    return chart

def main():
    parser = argparse.ArgumentParser(description="Ping a server continuously and display an ASCII graph of latency.")
    parser.add_argument("host", nargs="?", default="google.com", help="The host to ping (default: google.com)")
    parser.add_argument("-w", "--window", type=int, default=20, help="Sliding window size in seconds (default: 20)")
    parser.add_argument("-i", "--interval", type=float, default=1.0, help="Ping interval in seconds (default: 1.0)")
    
    args = parser.parse_args()

    update_interval = max(1.0, args.interval)
    max_history = max(1, int(args.window / update_interval))
    history = collections.deque(maxlen=max_history)

    data_lock = threading.Lock()
    current_batch = []
    
    def ping_worker():
        while True:
            ping_start = time.time()
            ping_time = None
            try:
                proc = subprocess.run(
                    ["ping", "-c", "1", "-t", "1", args.host],
                    capture_output=True, text=True, timeout=2.0
                )
                if proc.returncode == 0:
                    match = re.search(r"time=([\d\.]+)\s*ms", proc.stdout)
                    if match:
                        ping_time = float(match.group(1))
            except Exception:
                pass
            
            with data_lock:
                current_batch.append(ping_time)
                
            elapsed = time.time() - ping_start
            sleep_duration = max(0, args.interval - elapsed)
            time.sleep(sleep_duration)

    t = threading.Thread(target=ping_worker, daemon=True)
    t.start()

    try:
        while True:
            time.sleep(update_interval)
            
            with data_lock:
                batch = list(current_batch)
                current_batch.clear()
                
            if not batch:
                continue
                
            valid = [p for p in batch if p is not None]
            avg = sum(valid) / len(valid) if valid else None
            loss_pct = (len(batch) - len(valid)) / len(batch) * 100.0
            
            history.append({'avg': avg, 'loss_pct': loss_pct, 'total': len(batch)})
            
            clear_screen()
            print(f"📡 Pinging {args.host} (Window: {args.window}s, Avg Frequency: every {update_interval}s)\n")
            
            total_pings = sum(b['total'] for b in history)
            valid_pings_count = sum(b['total'] * (1 - b['loss_pct']/100.0) for b in history)
            
            valid_b_avg = [b for b in history if b['avg'] is not None]
            if valid_b_avg:
                overall_avg = sum(b['avg'] * (b['total'] * (1 - b['loss_pct']/100.0)) for b in valid_b_avg) / valid_pings_count if valid_pings_count else 0
                overall_loss = (total_pings - valid_pings_count) / total_pings * 100 if total_pings else 0
                max_lat = max(b['avg'] for b in valid_b_avg)
                min_lat = min(b['avg'] for b in valid_b_avg)
                
                print(f"📊 Stats: Avg Latency = {overall_avg:.2f} ms | Packet Loss = {overall_loss:.1f}% | Pings = {total_pings}")
                print(f"   Max Latency = {max_lat:.2f} ms | Min Latency = {min_lat:.2f} ms\n")
            else:
                print("📊 Stats: Waiting for valid responses...\n")
                
            chart_lines = draw_graph(history, height=12)
            print("\n".join(chart_lines))

    except KeyboardInterrupt:
        clear_screen()
        print("Monitoring stopped.")
        sys.exit(0)

if __name__ == "__main__":
    main()
