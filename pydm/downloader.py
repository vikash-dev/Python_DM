import os
import sys
import argparse
import threading
from urllib.parse import urlparse
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import requests

class PyDMGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("PyDM - Python Download Manager")
        self.root.geometry("650x450")
        self.root.minsize(550, 350)
        
        # Application States
        self.download_dir = os.path.expanduser("~/Downloads")
        if not os.path.exists(self.download_dir):
            self.download_dir = os.getcwd()
            
        self.active_threads = []
        self.progress_bars = []
        self.is_downloading = False

        self.setup_ui()

    def setup_ui(self):
        # --- Top Section: URL & Controls ---
        top_frame = ttk.LabelFrame(self.root, text=" Download Configuration ", padding=10)
        top_frame.pack(fill="x", padx=15, pady=(10, 0), side="top")

        # URL Input
        ttk.Label(top_frame, text="URL Address:").grid(row=0, column=0, sticky="w", pady=5)
        self.url_entry = ttk.Entry(top_frame, width=50)
        self.url_entry.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
        
        # Bind URL focus out / paste to auto-extract filename
        self.url_entry.bind("<FocusOut>", self.auto_extract_filename)
        self.url_entry.bind("<KeyRelease>", self.auto_extract_filename)

        # Download Directory Mapping
        ttk.Label(top_frame, text="Save Folder:").grid(row=1, column=0, sticky="w", pady=5)
        self.dir_label = ttk.Label(top_frame, text=self.download_dir, foreground="blue", wraplength=350)
        self.dir_label.grid(row=1, column=1, padx=5, pady=5, sticky="w")
        
        self.settings_btn = ttk.Button(top_frame, text="Change Folder", command=self.browse_folder)
        self.settings_btn.grid(row=1, column=2, padx=5, pady=5, sticky="e")

        # Rename File Field
        ttk.Label(top_frame, text="Rename File:").grid(row=2, column=0, sticky="w", pady=5)
        self.name_entry = ttk.Entry(top_frame, width=35)
        self.name_entry.grid(row=2, column=1, padx=5, pady=5, sticky="w")

        top_frame.columnconfigure(1, weight=1)

        # --- Middle Section: Action Buttons ---
        btn_frame = ttk.Frame(self.root, padding=5)
        btn_frame.pack(fill="x", padx=15, pady=5)

        self.download_btn = ttk.Button(btn_frame, text="🚀 Start Download", command=self.start_download)
        self.download_btn.pack(side="left", padx=5)

        # --- Bottom Section: Split Progress Bars ---
        self.progress_frame = ttk.LabelFrame(self.root, text=" Thread Split Progress Tracker ", padding=10)
        self.progress_frame.pack(fill="both", expand=True, padx=15, pady=10)

    def browse_folder(self):
        selected_dir = filedialog.askdirectory(initialdir=self.download_dir, title="Select Download Directory")
        if selected_dir:
            self.download_dir = selected_dir
            self.dir_label.config(text=selected_dir)

    def auto_extract_filename(self, event=None):
        if self.is_downloading:
            return
        url = self.url_entry.get().strip()
        if url:
            path = urlparse(url).path
            filename = os.path.basename(path)
            if filename and not self.name_entry.get():
                self.name_entry.delete(0, tk.END)
                self.name_entry.insert(0, filename)

    def clear_progress_bars(self):
        for widget in self.progress_frame.winfo_children():
            widget.destroy()
        self.progress_bars.clear()

    def start_download(self):
        url = self.url_entry.get().strip()
        filename = self.name_entry.get().strip()

        if not url:
            messagebox.showerror("Error", "Please enter a valid URL address.")
            return

        if not filename:
            path = urlparse(url).path
            filename = os.path.basename(path) if os.path.basename(path) else "downloaded_file.bin"
            self.name_entry.insert(0, filename)

        self.is_downloading = True
        self.download_btn.config(state="disabled")
        self.settings_btn.config(state="disabled")
        self.clear_progress_bars()

        # Run network setup in a separate thread to keep UI completely responsive
        threading.Thread(target=self.network_setup, args=(url, filename), daemon=True).start()

    def network_setup(self, url, filename):
        try:
            head_response = requests.head(url, allow_redirects=True, timeout=10)
            head_response.raise_for_status()
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Connection Error", f"Failed to connect:\n{e}"))
            self.root.after(0, self.reset_ui)
            return

        total_size = int(head_response.headers.get("content-length", 0))
        accept_ranges = head_response.headers.get("Accept-Ranges", "")
        
        # Determine number of chunks (Default split into 4 threads)
        num_chunks = 4 if (total_size > 0 and accept_ranges == "bytes") else 1
        
        # Safely render progress bars back in main UI thread
        self.root.after(0, self.create_thread_bars, num_chunks, total_size)
        
        # Fire off downloads
        self.execute_parallel_download(url, filename, total_size, num_chunks)

    def create_thread_bars(self, num_chunks, total_size):
        for i in range(num_chunks):
            row_frame = ttk.Frame(self.progress_frame, padding=2)
            row_frame.pack(fill="x", pady=2)
            
            lbl_text = f"Thread #{i+1}:" if num_chunks > 1 else "Single Stream Mode:"
            ttk.Label(row_frame, text=lbl_text, width=15).pack(side="left")
            
            chunk_total = total_size // num_chunks if total_size > 0 else 100
            p_bar = ttk.Progressbar(row_frame, orient="horizontal", length=300, mode="determinate", max=chunk_total)
            p_bar.pack(side="left", fill="x", expand=True, padx=5)
            
            self.progress_bars.append(p_bar)

    def execute_parallel_download(self, url, filename, total_size, num_chunks):
        chunk_size = total_size // num_chunks if total_size > 0 else 0
        temp_files = {}
        threads = []

        for i in range(num_chunks):
            if num_chunks == 1:
                t = threading.Thread(target=self.download_chunk_worker, args=(url, 0, "", i, temp_files))
            else:
                start_byte = i * chunk_size
                end_byte = total_size - 1 if i == num_chunks - 1 else (start_byte + chunk_size - 1)
                t = threading.Thread(target=self.download_chunk_worker, args=(url, start_byte, end_byte, i, temp_files))
            
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        # Assembly logic
        full_output_path = os.path.join(self.download_dir, filename)
        try:
            with open(full_output_path, "wb") as final_file:
                for i in range(num_chunks):
                    temp_filename = temp_files.get(i)
                    if temp_filename and os.path.exists(temp_filename):
                        with open(temp_filename, "rb") as tf:
                            final_file.write(tf.read())
                        os.remove(temp_filename)
            self.root.after(0, lambda: messagebox.showinfo("Success", f"File saved successfully to:\n{full_output_path}"))
        except IOError as e:
            self.root.after(0, lambda: messagebox.showerror("Assembly Error", f"Could not build file: {e}"))
        
        self.root.after(0, self.reset_ui)

    def download_chunk_worker(self, url, start_byte, end_byte, chunk_id, temp_files):
        headers = {}
        if end_byte != "":
            headers["Range"] = f"bytes={start_byte}-{end_byte}"
            
        try:
            response = requests.get(url, headers=headers, stream=True, timeout=15)
            response.raise_for_status()
        except Exception:
            return

        temp_filename = f"part_{chunk_id}.tmp"
        temp_files[chunk_id] = temp_filename
        
        with open(temp_filename, "wb") as f:
            for block in response.iter_content(chunk_size=8192):
                if block:
                    f.write(block)
                    # Update the specific progress bar instance assigned to this thread ID
                    if chunk_id < len(self.progress_bars):
                        self.root.after(0, lambda b=chunk_id, sz=len(block): self.progress_bars[b].step(sz))

    def reset_ui(self):
        self.is_downloading = False
        self.download_btn.config(state="normal")
        self.settings_btn.config(state="normal")


def main():
    parser = argparse.ArgumentParser(description="PyDM - Parallel download engine.")
    parser.add_argument("url", nargs="?", help="The direct download link/URL", default=None)
    parser.add_argument("-o", "--output", help="Output filename", default=None)
    parser.add_argument("-c", "--connections", help="Number of parallel threads", type=int, default=4)
    args = parser.parse_args()

    # If a URL parameter is sent directly via CLI, run headless core
    if args.url:
        from .downloader import parallel_downloader
        parallel_downloader(args.url, args.output, args.connections)
    else:
        # Otherwise, boot window interface natively
        root = tk.Tk()
        app = PyDMGUI(root)
        root.mainloop()

if __name__ == "__main__":
    main()