import os
import sys
import time
import threading
from tqdm import tqdm
from pydm.core import DownloadManager

def run_cli_download(url, output_filename=None, connections=4, speed_limit_kb=None):
    manager = DownloadManager()
    
    # Update speed limit if provided on CLI
    if speed_limit_kb is not None:
        manager.update_settings(speed_limit_kb=speed_limit_kb)

    # Search for an existing, incomplete download for this URL
    job = None
    for j in manager.jobs.values():
        if j.url == url and j.status != "completed":
            job = j
            break

    if job:
        print(f"[*] Resuming interrupted download: {job.filename}")
        if output_filename:
            job.filename = output_filename
        if connections:
            job.connections = connections
        job.status = "queued"
        manager.save_state()
    else:
        # Create a new job
        job = manager.add_job(url, filename=output_filename, connections=connections)
        print(f"[*] Added new download: {job.filename}")

    # Set up completion listener
    completion_event = threading.Event()
    download_success = [False]
    error_msg = [None]

    def on_complete(job_id, success, err):
        download_success[0] = success
        error_msg[0] = err
        completion_event.set()

    # Start the download thread pool
    manager.start_job(job.id, completion_callback=on_complete)

    print("[*] Contacting host and resolving file metadata...")
    # Wait for the job size and chunks to get initialized
    while job.status == "queued" and not completion_event.is_set():
        time.sleep(0.1)

    if job.status == "failed" or (completion_event.is_set() and not download_success[0]):
        print(f"[!] Connection failed: {error_msg[0] or job.error_message or 'Unknown network error'}")
        manager.stop_monitor()
        return

    # Check size
    total_size = job.total_size
    downloaded_start = job.get_downloaded_bytes()
    
    # Initialize the progress bar
    desc = job.filename if len(job.filename) <= 25 else job.filename[:22] + "..."
    pbar = tqdm(
        total=total_size if total_size > 0 else None,
        initial=downloaded_start,
        unit="B",
        unit_scale=True,
        unit_divisor=1024,
        desc=desc,
        miniters=1,
        ascii=False
    )

    last_downloaded = downloaded_start
    try:
        while not completion_event.is_set() and job.status == "downloading":
            time.sleep(0.1)
            current_dl = job.get_downloaded_bytes()
            delta = current_dl - last_downloaded
            if delta > 0:
                pbar.update(delta)
                last_downloaded = current_dl

        pbar.close()
        
        # Stop monitor loop to exit cleanly
        manager.stop_monitor()

        if download_success[0]:
            final_path = os.path.join(job.save_dir, job.filename)
            print(f"\n[+] Success: Download completed!")
            print(f"[+] Output File: {final_path}")
        else:
            print(f"\n[!] Download failed: {error_msg[0] or job.error_message or 'Unknown error'}")

    except KeyboardInterrupt:
        pbar.close()
        print("\n[*] Ctrl+C detected! Pausing download process...")
        manager.pause_job(job.id)
        manager.stop_monitor()
        print(f"[+] Download progress saved. To resume later, run the same command again.")
        sys.exit(0)
