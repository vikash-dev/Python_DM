import os
import sys
import time
import uuid
import json
import datetime
import threading
from urllib.parse import urlparse
import requests

class TokenBucketLimiter:
    """Thread-safe rate limiter implementing the token bucket algorithm."""
    def __init__(self, rate_limit_kb=0):
        self.lock = threading.Lock()
        self.set_limit(rate_limit_kb)

    def set_limit(self, rate_limit_kb):
        with self.lock:
            self.rate_limit = rate_limit_kb * 1024 if rate_limit_kb > 0 else 0
            self.capacity = max(self.rate_limit, 64 * 1024)  # Minimum capacity of 64KB
            self.tokens = self.capacity
            self.last_refill = time.time()

    def consume(self, amount):
        if self.rate_limit <= 0:
            return
        
        while amount > 0:
            with self.lock:
                now = time.time()
                elapsed = now - self.last_refill
                self.last_refill = now
                
                # Refill tokens
                self.tokens = min(self.capacity, self.tokens + elapsed * self.rate_limit)
                
                if self.tokens >= amount:
                    self.tokens -= amount
                    amount = 0
                    sleep_time = 0
                else:
                    amount -= self.tokens
                    self.tokens = 0
                    sleep_time = amount / self.rate_limit

            if sleep_time > 0:
                time.sleep(sleep_time)


class DownloadJob:
    """Represents a download task and its lifecycle metadata."""
    def __init__(self, job_id, url, filename, save_dir, connections=4, total_size=0, status="queued", added_at=None, chunks=None):
        self.id = job_id or str(uuid.uuid4())
        self.url = url
        self.filename = filename
        self.save_dir = save_dir
        self.connections = connections
        self.total_size = total_size
        self.status = status  # queued, downloading, paused, completed, failed
        self.added_at = added_at or datetime.datetime.now().isoformat()
        self.completed_at = None
        self.error_message = ""
        self.chunks = chunks or []
        
        # Runtime transient parameters (not persisted directly)
        self.current_speed = 0  # bytes/second
        self.eta = -1  # seconds (-1 represents unknown)
        self.last_downloaded_bytes = 0
        self.last_speed_check_time = time.time()

        # Temp directory for downloading segments
        self.temp_folder = os.path.join(self.save_dir, ".pydm_temp", self.id)

    def get_progress(self):
        """Returns download progress as a percentage float between 0 and 100."""
        if self.total_size <= 0:
            return 0.0
        downloaded = sum(chunk.get("downloaded", 0) for chunk in self.chunks)
        return min(100.0, (downloaded / self.total_size) * 100.0)

    def get_downloaded_bytes(self):
        return sum(chunk.get("downloaded", 0) for chunk in self.chunks)

    def to_dict(self):
        return {
            "id": self.id,
            "url": self.url,
            "filename": self.filename,
            "save_dir": self.save_dir,
            "connections": self.connections,
            "total_size": self.total_size,
            "status": self.status,
            "added_at": self.added_at,
            "completed_at": self.completed_at,
            "error_message": self.error_message,
            "chunks": self.chunks
        }

    @classmethod
    def from_dict(cls, d):
        job = cls(
            job_id=d["id"],
            url=d["url"],
            filename=d["filename"],
            save_dir=d["save_dir"],
            connections=d.get("connections", 4),
            total_size=d.get("total_size", 0),
            status=d.get("status", "queued"),
            added_at=d.get("added_at"),
            chunks=d.get("chunks", [])
        )
        job.completed_at = d.get("completed_at")
        job.error_message = d.get("error_message", "")
        return job


class DownloadWorker(threading.Thread):
    """Worker thread that downloads a single segment of a file using HTTP Range headers."""
    def __init__(self, job, chunk_id, limiter, stop_event, progress_callback=None):
        super().__init__()
        self.job = job
        self.chunk_id = chunk_id
        self.limiter = limiter
        self.stop_event = stop_event
        self.progress_callback = progress_callback
        self.daemon = True
        self.success = False
        self.error = None

    def run(self):
        try:
            chunk = self.job.chunks[self.chunk_id]
            os.makedirs(self.job.temp_folder, exist_ok=True)
            temp_filepath = os.path.join(self.job.temp_folder, f"part_{self.chunk_id}.tmp")
            
            # Check existing temp file to resume
            downloaded_bytes = 0
            if os.path.exists(temp_filepath):
                downloaded_bytes = os.path.getsize(temp_filepath)
                # Sync state database
                chunk["downloaded"] = downloaded_bytes
            
            start_byte = chunk["start"] + downloaded_bytes
            end_byte = chunk["end"]
            
            # If chunk is already fully downloaded, finish successfully
            expected_chunk_size = end_byte - chunk["start"] + 1 if end_byte != "" else -1
            if expected_chunk_size > 0 and downloaded_bytes >= expected_chunk_size:
                self.success = True
                return

            headers = {}
            if end_byte != "":
                headers["Range"] = f"bytes={start_byte}-{end_byte}"
            elif start_byte > 0:
                headers["Range"] = f"bytes={start_byte}-"

            response = requests.get(self.job.url, headers=headers, stream=True, timeout=15)
            # If server doesn't support range and we asked for a subrange, start fresh
            if response.status_code == 200 and start_byte > 0 and end_byte != "":
                # Server ignored Range header, must download from scratch
                start_byte = chunk["start"]
                downloaded_bytes = 0
                chunk["downloaded"] = 0
                write_mode = "wb"
            else:
                write_mode = "ab" if downloaded_bytes > 0 else "wb"
                response.raise_for_status()

            with open(temp_filepath, write_mode) as f:
                for block in response.iter_content(chunk_size=8192):
                    if self.stop_event.is_set():
                        break
                    
                    if block:
                        f.write(block)
                        downloaded_bytes += len(block)
                        chunk["downloaded"] = downloaded_bytes
                        
                        # Throttle speed using token bucket
                        self.limiter.consume(len(block))
                        
                        if self.progress_callback:
                            self.progress_callback(self.job.id, self.chunk_id, len(block))

            if not self.stop_event.is_set():
                self.success = True
        except Exception as e:
            self.error = str(e)
            self.success = False


class DownloadManager:
    """Manages the download queue, active threads, speed limit, and state file."""
    def __init__(self):
        self.state_file = os.path.expanduser("~/.pydm_state.json")
        self.jobs = {}
        self.active_workers = {}  # job_id -> list of threads
        self.stop_events = {}     # job_id -> threading.Event
        self.limiter = TokenBucketLimiter(0)
        self.lock = threading.RLock()
        
        # Load settings and download list
        self.settings = {
            "default_save_dir": os.path.expanduser("~/Downloads"),
            "default_connections": 8,
            "speed_limit_kb": 0,
            "overwrite_behavior": "rename"  # rename, overwrite, prompt
        }
        
        # Create default save dir if it does not exist
        if not os.path.exists(self.settings["default_save_dir"]):
            self.settings["default_save_dir"] = os.getcwd()

        self.load_state()
        
        # Start speed monitor thread
        self.monitor_active = True
        self.monitor_thread = threading.Thread(target=self._speed_monitor_loop, daemon=True)
        self.monitor_thread.start()

    def load_state(self):
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, "r") as f:
                    data = json.load(f)
                
                # Load settings
                self.settings.update(data.get("settings", {}))
                self.limiter.set_limit(self.settings.get("speed_limit_kb", 0))

                # Load jobs
                jobs_dict = data.get("downloads", {})
                for j_id, j_data in jobs_dict.items():
                    job = DownloadJob.from_dict(j_data)
                    # If it was interrupted mid-download, mark as paused
                    if job.status in ["downloading", "queued"]:
                        job.status = "paused"
                    self.jobs[j_id] = job
            except Exception as e:
                print(f"Error loading state file: {e}", file=sys.stderr)

    def save_state(self):
        with self.lock:
            try:
                data = {
                    "settings": self.settings,
                    "downloads": {j_id: job.to_dict() for j_id, job in self.jobs.items()}
                }
                # Write to a temp file first, then rename, to avoid corruption
                temp_state = self.state_file + ".tmp"
                with open(temp_state, "w") as f:
                    json.dump(data, f, indent=4)
                if os.path.exists(self.state_file):
                    os.remove(self.state_file)
                os.rename(temp_state, self.state_file)
            except Exception as e:
                print(f"Error saving state file: {e}", file=sys.stderr)

    def add_job(self, url, filename=None, save_dir=None, connections=None):
        if not save_dir:
            save_dir = self.settings["default_save_dir"]
        if not connections:
            connections = self.settings["default_connections"]

        # Parse filename from URL if not provided
        if not filename:
            path = urlparse(url).path
            filename = os.path.basename(path)
            if not filename:
                filename = "download_file_" + str(int(time.time()))

        job_id = str(uuid.uuid4())
        job = DownloadJob(
            job_id=job_id,
            url=url,
            filename=filename,
            save_dir=save_dir,
            connections=connections,
            status="queued"
        )
        
        self.jobs[job_id] = job
        self.save_state()
        return job

    def start_job(self, job_id, progress_callback=None, completion_callback=None):
        with self.lock:
            if job_id not in self.jobs:
                return False
            
            job = self.jobs[job_id]
            if job.status == "downloading":
                return True

            job.status = "downloading"
            job.error_message = ""
            self.stop_events[job_id] = threading.Event()
            self.save_state()

        # Run connection and worker execution in background thread
        threading.Thread(
            target=self._run_job_process,
            args=(job_id, progress_callback, completion_callback),
            daemon=True
        ).start()
        return True

    def pause_job(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                return
            job = self.jobs[job_id]
            if job.status != "downloading":
                return

            job.status = "paused"
            if job_id in self.stop_events:
                self.stop_events[job_id].set()

        # Wait briefly for workers to stop and update state
        time.sleep(0.2)
        self.save_state()

    def delete_job(self, job_id, delete_files=False):
        self.pause_job(job_id)
        
        with self.lock:
            if job_id not in self.jobs:
                return
            job = self.jobs[job_id]
            
            # Clean up temp folder
            if os.path.exists(job.temp_folder):
                try:
                    for f in os.listdir(job.temp_folder):
                        os.remove(os.path.join(job.temp_folder, f))
                    os.rmdir(job.temp_folder)
                except Exception:
                    pass

            # Optionally clean up assembled file
            if delete_files:
                final_path = os.path.join(job.save_dir, job.filename)
                if os.path.exists(final_path):
                    try:
                        os.remove(final_path)
                    except Exception:
                        pass
            
            del self.jobs[job_id]
            
            if job_id in self.stop_events:
                del self.stop_events[job_id]
            if job_id in self.active_workers:
                del self.active_workers[job_id]

        self.save_state()

    def update_settings(self, default_save_dir=None, default_connections=None, speed_limit_kb=None, overwrite_behavior=None):
        if default_save_dir:
            self.settings["default_save_dir"] = default_save_dir
        if default_connections is not None:
            self.settings["default_connections"] = int(default_connections)
        if speed_limit_kb is not None:
            self.settings["speed_limit_kb"] = int(speed_limit_kb)
            self.limiter.set_limit(int(speed_limit_kb))
        if overwrite_behavior:
            self.settings["overwrite_behavior"] = overwrite_behavior
        self.save_state()

    def _run_job_process(self, job_id, progress_callback, completion_callback):
        job = self.jobs[job_id]
        stop_event = self.stop_events[job_id]

        try:
            # Step 1: Query HEAD to check size and ranges support
            if job.total_size <= 0 or not job.chunks:
                try:
                    head = requests.head(job.url, allow_redirects=True, timeout=10)
                    head.raise_for_status()
                except Exception as e:
                    # Retry with GET in case HEAD is not supported by server
                    head = requests.get(job.url, allow_redirects=True, stream=True, timeout=10)
                    head.raise_for_status()

                # Get size
                job.total_size = int(head.headers.get("content-length", 0))
                accept_ranges = head.headers.get("Accept-Ranges", "").lower() == "bytes"
                
                # Check for redirection filename if we don't have a clean one
                # e.g. Content-Disposition header
                cd_header = head.headers.get("Content-Disposition", "")
                if "filename=" in cd_header:
                    import re
                    match = re.search(r'filename="?([^";]+)"?', cd_header)
                    if match:
                        job.filename = match.group(1)

                # Split range ranges
                chunks = []
                if job.total_size > 0 and accept_ranges:
                    num_chunks = job.connections
                    chunk_size = job.total_size // num_chunks
                    for i in range(num_chunks):
                        start = i * chunk_size
                        end = job.total_size - 1 if i == num_chunks - 1 else (start + chunk_size - 1)
                        chunks.append({"chunk_id": i, "start": start, "end": end, "downloaded": 0})
                else:
                    # Single stream download
                    chunks.append({"chunk_id": 0, "start": 0, "end": "", "downloaded": 0})
                
                job.chunks = chunks
                self.save_state()

            # Pre-create output folder
            os.makedirs(job.save_dir, exist_ok=True)

            # Step 2: Spawn workers
            workers = []
            for chunk in job.chunks:
                w = DownloadWorker(job, chunk["chunk_id"], self.limiter, stop_event, progress_callback)
                workers.append(w)
                self.active_workers.setdefault(job_id, []).append(w)
                w.start()

            # Wait for all workers
            for w in workers:
                w.join()

            if stop_event.is_set():
                # We were paused
                return

            # Check if all workers succeeded
            failed_workers = [w for w in workers if not w.success]
            if failed_workers:
                err_msg = failed_workers[0].error or "Chunk download failed"
                raise RuntimeError(err_msg)

            # Step 3: Assemble chunks
            self._assemble_file(job)
            
            with self.lock:
                job.status = "completed"
                job.completed_at = datetime.datetime.now().isoformat()
                job.current_speed = 0
                job.eta = 0
            
            self.save_state()
            if completion_callback:
                completion_callback(job_id, True, None)

        except Exception as e:
            with self.lock:
                job.status = "failed"
                job.error_message = str(e)
                job.current_speed = 0
                job.eta = -1
            self.save_state()
            if completion_callback:
                completion_callback(job_id, False, str(e))

    def _assemble_file(self, job):
        # Resolve overwrite filename conflict
        final_filename = job.filename
        final_path = os.path.join(job.save_dir, final_filename)
        
        behavior = self.settings.get("overwrite_behavior", "rename")
        if os.path.exists(final_path):
            if behavior == "rename":
                base, ext = os.path.splitext(job.filename)
                counter = 1
                while True:
                    candidate = f"{base} ({counter}){ext}"
                    if not os.path.exists(os.path.join(job.save_dir, candidate)):
                        final_filename = candidate
                        final_path = os.path.join(job.save_dir, candidate)
                        break
                    counter += 1
            elif behavior == "overwrite":
                try:
                    os.remove(final_path)
                except Exception as e:
                    raise IOError(f"Could not overwrite existing file: {e}")
            # behavior == "prompt": CLI/GUI should handle it, but fallback is renaming

        # Update job filename to the resolved one
        job.filename = final_filename

        # Concatenate temp parts
        try:
            with open(final_path, "wb") as outfile:
                for i in range(len(job.chunks)):
                    part_path = os.path.join(job.temp_folder, f"part_{i}.tmp")
                    if not os.path.exists(part_path):
                        raise FileNotFoundError(f"Missing segment part {i}")
                    with open(part_path, "rb") as infile:
                        # Stream in 1MB buffers
                        while True:
                            buffer = infile.read(1024 * 1024)
                            if not buffer:
                                break
                            outfile.write(buffer)
            
            # Assembly succeeded. Clean up temp files
            for i in range(len(job.chunks)):
                try:
                    os.remove(os.path.join(job.temp_folder, f"part_{i}.tmp"))
                except Exception:
                    pass
            try:
                os.rmdir(job.temp_folder)
            except Exception:
                pass

        except Exception as e:
            # Clean up partial output file if assembly crashed
            if os.path.exists(final_path):
                try:
                    os.remove(final_path)
                except Exception:
                    pass
            raise IOError(f"File assembly failed: {e}")

    def _speed_monitor_loop(self):
        """Runs in background, calculating download speeds and ETAs for all jobs."""
        while self.monitor_active:
            try:
                time.sleep(1.0)
                now = time.time()
                for job_id, job in list(self.jobs.items()):
                    if job.status == "downloading":
                        current_bytes = job.get_downloaded_bytes()
                        time_diff = now - job.last_speed_check_time
                        
                        if time_diff > 0:
                            bytes_diff = current_bytes - job.last_downloaded_bytes
                            # Compute instant speed with a small running average (70% old, 30% new)
                            instant_speed = bytes_diff / time_diff
                            if job.current_speed == 0:
                                job.current_speed = instant_speed
                            else:
                                job.current_speed = (job.current_speed * 0.7) + (instant_speed * 0.3)
                            
                            job.last_downloaded_bytes = current_bytes
                            job.last_speed_check_time = now

                            # Compute ETA
                            remaining_bytes = job.total_size - current_bytes
                            if remaining_bytes <= 0:
                                job.eta = 0
                            elif job.current_speed > 0:
                                job.eta = int(remaining_bytes / job.current_speed)
                            else:
                                job.eta = -1
            except Exception as e:
                # Avoid crashing the loop
                pass

    def stop_monitor(self):
        self.monitor_active = False
